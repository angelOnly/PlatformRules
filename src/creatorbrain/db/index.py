"""本地编目缓存与 NAS 固定版本。查询只读打开，发布前先验证完整性。"""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import filecmp
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Lock

from ..config.settings import BOOK, COMPILER, ROOT
from ..lexicon import GUIDE, KINDS
from ..platform_rules import RuleBook

_lock = Lock()


@dataclass(frozen=True)
class Publication:
    path: Path
    version: str
    revision: str | None


# 仅在 HTTP 进程启动时设置一次。旧容器继续使用原有索引。
published: Publication | None = None


def index_path(root: Path) -> Path:
    key = hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()[:20]
    if os.name == "nt":
        parent = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    else:
        parent = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return parent / "PlatformRules" / (key + ".sqlite3")


def fingerprint(root: Path) -> str:
    """按内容计算，Git 跨系统检出、换行符及文件时间不影响知识版本。"""
    digest = hashlib.sha256()
    sources = [root / GUIDE, COMPILER, COMPILER.with_name("creator_index.py"),
               ROOT / "src/creatorbrain/lexicon.py", ROOT / "src/creatorbrain/db/writer.py",
               ROOT / "src/creatorbrain/platform_rules.py"]
    sources.extend(sorted((root.parent / "rules").glob("*.json")))
    for kind in KINDS:
        sources.extend(sorted((root / kind).glob("*.md")))
    for path in sources:
        digest.update(f"{path.parent.name}/{path.name}\0".encode())
        digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return digest.hexdigest()


def open_index(path: Path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def check_index(path: Path) -> str:
    with closing(open_index(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("知识库 SQLite 校验未通过")
        docs, sections, hits = db.execute(
            "SELECT (SELECT count(*) FROM docs WHERE state='在用'),"
            "(SELECT count(*) FROM sections), (SELECT count(*) FROM hits)"
        ).fetchone()
        if not docs or not sections or hits != sections:
            raise ValueError("知识库缺少在用文档或检索索引不完整")
        db.execute("SELECT rowid FROM hits WHERE hits MATCH ?", ('"规则"',)).fetchall()
        edition = db.execute("SELECT version, rules FROM edition").fetchone()
        if edition is None:
            raise ValueError("知识库缺少版本记录")
        RuleBook.model_validate_json(edition["rules"])
        if len(edition["version"]) != 64 or any(c not in "0123456789abcdef" for c in edition["version"]):
            raise ValueError("知识库版本格式不正确")
        return edition["version"]


def publish(snapshot: Path, data: Path, revision: str | None):
    global published
    stamp = check_index(snapshot)
    data.mkdir(parents=True, exist_ok=True)
    target = data / f"{stamp}.sqlite3"
    # 镜像内的副本是本次发布的原件，忽略同名损坏缓存。
    if not target.is_file() or not filecmp.cmp(target, snapshot, shallow=False):
        with tempfile.NamedTemporaryFile(dir=data, delete=False) as handle:
            tmp = Path(handle.name)
        try:
            shutil.copyfile(snapshot, tmp)
            if check_index(tmp) != stamp:
                raise ValueError("复制索引时版本发生变化")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    published = Publication(target, stamp, revision)


def _is_current(path, stamp):
    if not path.is_file():
        return False
    try:
        with closing(open_index(path)) as db:
            return db.execute("SELECT version FROM edition").fetchone()[0] == stamp
    except (sqlite3.DatabaseError, TypeError):
        return False


def _local_index(root):
    # 开发机才按需编目。使用当前解释器，子进程不得读取 MCP 协议管道。
    with _lock:
        path, stamp = index_path(root), fingerprint(root)
        if not _is_current(path, stamp):
            run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(COMPILER),
                                  str(root), "--index-only"], stdin=subprocess.DEVNULL,
                                 capture_output=True, encoding="utf-8")
            if run.returncode:
                detail = (run.stderr or run.stdout).strip().splitlines()
                raise ValueError("索引更新失败，请检查原稿与编目环境后重试。" +
                                 (detail[-1] if detail else str(run.returncode)))
        return path, stamp


@contextmanager
def catalog(root=BOOK):
    path, stamp = (published.path, published.version) if published else _local_index(root)
    with closing(open_index(path)) as db:
        row = db.execute("SELECT version FROM edition").fetchone()
        if row is None or row[0] != stamp:
            raise ValueError("索引版本已变化，请重新检索。")
        yield db, stamp


def indexed_at(root=BOOK):
    path = published.path if published else index_path(root)
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
