"""NAS 的授权库独立于知识快照。所有密钥与登录会话只存摘要。"""
from contextlib import contextmanager
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import time


SESSION_SECONDS = 12 * 3600
SETUP_SECONDS = 30 * 60


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


class Access:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "access.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS admin (
                    id INTEGER PRIMARY KEY CHECK (id=1), salt BLOB, password BLOB,
                    setup BLOB, setup_until INTEGER, imported INTEGER NOT NULL DEFAULT 0
                );
                INSERT OR IGNORE INTO admin(id) VALUES(1);
                CREATE TABLE IF NOT EXISTS sessions (
                    digest BLOB PRIMARY KEY, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, digest BLOB UNIQUE NOT NULL,
                    suffix TEXT NOT NULL, groups_json TEXT NOT NULL, last_used INTEGER,
                    state TEXT NOT NULL CHECK(state IN ('active','disabled','revoked'))
                );
            """)
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("授权库完整性检查失败")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def ready(self):
        with self.connect() as db:
            return db.execute("SELECT password IS NOT NULL FROM admin WHERE id=1").fetchone()[0] == 1

    def setup_code(self):
        # 仅本机或容器控制台可生成，启动日志中不打印口令。
        code = secrets.token_urlsafe(24)
        with self.connect() as db:
            changed = db.execute("UPDATE admin SET setup=?, setup_until=? WHERE password IS NULL",
                                 (digest(code), int(time.time()) + SETUP_SECONDS))
            if not changed.rowcount:
                raise ValueError("管理员已初始化，请直接登录。")
        return code

    def setup(self, code: str, password: str):
        if not password.strip():
            raise ValueError("请输入管理员密码。")
        salt = secrets.token_bytes(16)
        with self.connect() as db:
            # 验证与消费口令在同一次条件更新中完成，防止重复初始化。
            updated = db.execute("""
                UPDATE admin SET salt=?, password=?, setup=NULL, setup_until=NULL
                WHERE password IS NULL AND setup=? AND setup_until>?
            """, (salt, password_hash(password, salt), digest(code), int(time.time())))
            if not updated.rowcount:
                raise ValueError("初始化口令无效、已使用或已过期，请重新确认。")
            return self._session(db)

    def login(self, password: str):
        with self.connect() as db:
            row = db.execute("SELECT salt, password FROM admin").fetchone()
            if not row["password"] or not hmac.compare_digest(
                    password_hash(password, row["salt"]), row["password"]):
                raise ValueError("登录失败，请检查密码。")
            return self._session(db)

    @staticmethod
    def _session(db):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("INSERT INTO sessions VALUES (?,?)", (digest(token), now + SESSION_SECONDS))
        return token

    def signed_in(self, token: str):
        if not token:
            return False
        with self.connect() as db:
            row = db.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",
                             (digest(token), int(time.time()))).fetchone()
            return row is not None

    def logout(self, token: str):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))

    @staticmethod
    def _insert(db, name, groups, token):
        cursor = db.execute("""
            INSERT INTO clients(name,digest,suffix,groups_json,state) VALUES (?,?,?,?,'active')
        """, (name, digest(token), token[-4:] if len(token) > 8 else "••••", json.dumps(sorted(groups))))
        return cursor.lastrowid

    def import_once(self, clients):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT imported FROM admin").fetchone()[0]:
                raise ValueError("已导入过旧配置，不会重复导入。")
            for i, client in enumerate(clients, 1):
                self._insert(db, f"原配置客户端 {i}", client.groups, client.token)
            db.execute("UPDATE admin SET imported=1")

    def list_keys(self):
        with self.connect() as db:
            rows = db.execute("SELECT id,name,suffix,state,groups_json,last_used FROM clients ORDER BY id DESC")
            return [dict(id=r["id"], name=r["name"], suffix=r["suffix"], state=r["state"],
                         groups=json.loads(r["groups_json"]), last_used=r["last_used"]) for r in rows]

    def create(self, name, groups):
        token = "cb_" + secrets.token_urlsafe(32)
        with self.connect() as db:
            key_id = self._insert(db, name, groups, token)
        return {"id": key_id, "token": token}

    def change(self, key_id, *, name=None, groups=None, state=None):
        with self.connect() as db:
            if state is None:
                updated = db.execute("""
                    UPDATE clients SET name=?, groups_json=? WHERE id=? AND state!='revoked'
                """, (name, json.dumps(sorted(groups)), key_id))
            else:
                updated = db.execute("UPDATE clients SET state=? WHERE id=? AND state!='revoked'",
                                     (state, key_id))
            if not updated.rowcount:
                raise ValueError("这把密钥不存在或已经撤销，请刷新列表。")

    def authenticate(self, token: str) -> frozenset[str] | None:
        # 每个 MCP 请求实时查库。空集合表示只读公共资料，None 表示拒绝访问。
        with self.connect() as db:
            row = db.execute("""
                UPDATE clients SET last_used=? WHERE digest=? AND state='active' RETURNING groups_json
            """, (int(time.time()), digest(token))).fetchone()
            return frozenset(json.loads(row["groups_json"])) if row else None
