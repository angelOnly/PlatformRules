"""编目时一次建库，核对版本后再替换，查询端不修改已发布的数据库。"""
from pathlib import Path
import sqlite3
import tempfile

from ..lexicon import grams, norm, pack
from ..platform_rules import load_rules
from .index import fingerprint


def write_index(root, pages, version, path):
    """先完整建库再发布。稿件校验中断时不把半成品交给搜索端。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as out:
        tmp = Path(out.name)
    try:
        db = sqlite3.connect(tmp)
        try:
            db.executescript("""
              CREATE TABLE edition(version TEXT NOT NULL, rules TEXT NOT NULL);
              CREATE TABLE docs(code TEXT PRIMARY KEY, kind TEXT, state TEXT, grp TEXT,
                                info TEXT NOT NULL, sources TEXT NOT NULL);
              CREATE TABLE sections(ref TEXT UNIQUE, code TEXT, heading TEXT, body TEXT, plain TEXT);
              CREATE INDEX by_doc ON sections(code);
              CREATE VIRTUAL TABLE hits USING fts5(words, tokenize='unicode61', content='');
            """)
            # 规则与章节同版发布。避免常驻进程在原稿更新后继续引用旧规则。
            rules = load_rules(root.parent / "rules")
            db.execute("INSERT INTO edition VALUES (?,?)", (version, rules.model_dump_json()))
            for page in pages:
                info = page["document"]
                code = info["code"]
                db.execute("INSERT INTO docs VALUES (?,?,?,?,?,?)",
                           (code, info["kind"], info["status"], page.get("案例组"),
                            pack(info), pack(page["sources"])))
                for i, part in enumerate(page["sections"]):
                    cur = db.execute("INSERT INTO sections VALUES (?,?,?,?,?)",
                                     (part["ref"], code, part["heading"], part["markdown"], part["text"]))
                    # 题名、篇号、主题只指向开篇，避免在每个小节重复命中。
                    fields = [part["heading"], part["text"]]
                    if i == 0:
                        fields.extend([code, *info["topics"]])
                    words = " ".join(grams(norm(field)) for field in fields)
                    db.execute("INSERT INTO hits(rowid,words) VALUES (?,?)", (cur.lastrowid, words))
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("新索引完整性检查失败")
        finally:
            db.close()
        if fingerprint(root) != version:
            raise ValueError("生成过程中手册发生了变化，请在保存结束后重新执行。")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
