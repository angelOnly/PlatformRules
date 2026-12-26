"""只读查询接口。所有会访问个人案例的调用在这里核对访问范围。"""
from collections import Counter
from contextvars import ContextVar
from datetime import date, datetime
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from . import platform_rules as base
from .config.settings import BOOK
from .db import index
from .db.index import catalog
from .lexicon import PLATFORMS, STAGE_ALIASES
from .library import platform_names, read, search, stages_for
from .models import Results, Reading, SectionLink

# stdio 只供本机维护。HTTP 每次请求都从令牌确定自己的案例组。
case_groups: ContextVar[frozenset[str] | None] = ContextVar("case_groups", default=frozenset())


def check_group(group_id):
    allowed = case_groups.get()
    if group_id is not None and allowed is not None and group_id not in allowed:
        raise ValueError("当前凭据未授权此案例组。")


Platforms = Annotated[list[str], Field(min_length=1, description="、".join(PLATFORMS) + "，可多选")]
Group = Annotated[str, Field(min_length=1, description="个人案例组的准确代号。省略时不查询个人案例")]
Kind = Literal["平台规范", "生财复盘", "个人案例"]
Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="按生财原帖发布月份 YYYY-MM 查")]
Phase = Annotated[str, Field(description="选题、口播、标题、简介、话题、声明、发布前、发布后复盘、申诉或全部")]


def search_handbook(query: str = "", platforms: Platforms | None = None, stage: Phase | None = None,
                    topics: list[str] | None = None, kind: Kind | None = None,
                    month: Month | None = None, group_id: Group | None = None) -> Results:
    """按问题、词语或篇号检索在用手册。显式平台优先，topics 是手册主题原名。空词可按分类浏览。
    每篇给出最佳定位、摘句及其余命中小节。需要证据时把 section_id 和 version 交给 read_section。"""
    check_group(group_id)
    return search(query, platforms, stage, topics, kind, month, group_id)


def read_section(section_id: str, version: str | None = None, group_id: Group | None = None) -> Reading:
    """按检索返回的 section_id 读原文及证据，传篇号如 E05 则读全篇。复用查询版本和案例组。"""
    check_group(group_id)
    return read(section_id.strip(), group_id=group_id, version=version)


def find_similar_cases(query: str, platforms: Platforms | None = None,
                       stage: Phase | None = None, topics: list[str] | None = None,
                       month: Month | None = None, group_id: Group | None = None) -> Results:
    """只查已入库的复盘及指定组案例，不发起联网搜索。输入问题或现象，如“抖音没流量”。不从相似度推断处罚。"""
    check_group(group_id)
    return search(query, platforms, stage, topics, month=month, group_id=group_id, cases=True)


class Guide(BaseModel):
    code: str
    title: str
    platforms: list[str]
    verified: date
    sections: list[SectionLink]


class CheckList(BaseModel):
    version: str
    as_of: date
    platforms: list[str]
    stage: str
    guides: list[Guide]
    rules: list[base.Entry]
    sources: dict[str, base.Source]
    pending_ids: list[str]
    note: str


# 标题、简介、话题在逐条核对资料中归到发布文案，手册仍按各自的环节查询。
PHASES = {name: key for key, names in STAGE_ALIASES.items() if key != "pre_publish" for name in names}
PHASES.update({"发布前": "pre_publish", "全部": "all", "账号": "account", "画面与声音": "visual"})
CODES = {"小红书": "xhs", "抖音": "douyin", "视频号": "shipinhao",
         "B站": "bilibili", "YouTube": "youtube", "X": "twitter"}


def checklist(platforms, stage, root=BOOK, day=None):
    names = platform_names(platforms)
    phase = PHASES.get(stage, stage)
    if not names or phase not in set(STAGE_ALIASES) | {"all", "visual", "account"}:
        raise ValueError("平台或环节不正确。全范围使用 all，发布前使用 pre_publish，案例用 find_similar_cases。")
    # 规范文章按手册的实际环节筛选。只有逐项资料另设了账号和声画环节。
    checklist_only = phase in {"visual", "account"}
    chapter_stages = [] if checklist_only else stages_for(stage)
    day = day or base.today()
    with catalog(root) as (db, stamp):
        rulebook = base.RuleBook.model_validate_json(db.execute("SELECT rules FROM edition").fetchone()[0])
        guides, current, inactive = [], set(), set()
        for row in db.execute("SELECT * FROM docs WHERE kind='平台规范' ORDER BY code"):
            meta = json.loads(row["info"])
            urls = {url for s in json.loads(row["sources"]) for url in re.findall(r"\]\((https://[^)]+)\)", s["location"])}
            if row["state"] != "在用":
                inactive.update(urls)
                continue
            current.update(urls)
            if checklist_only or not set(meta["platforms"]).intersection(names):
                continue
            if chapter_stages and not set(chapter_stages).intersection(meta["stages"]):
                continue
            links = [SectionLink(section_id=s["ref"], heading=s["heading"]) for s in db.execute(
                "SELECT ref,heading FROM sections WHERE code=? ORDER BY rowid", (row["code"],))
                if s["ref"] not in meta["dedicated"] or meta["dedicated"][s["ref"]] in names]
            guides.append(Guide(code=row["code"], title=meta["title"], verified=meta["verified"],
                                platforms=meta["platforms"], sections=links))
    missing = [name for name in names if name not in CODES]
    cards, pending = rulebook.rule_set([CODES[n] for n in names if n in CODES], phase, day, inactive - current)
    scope = ("账号和声画独立查询只列逐项资料。" if checklist_only else
             "复盘列出处置、限制推荐、创收条件和申诉项。" if phase == "review" else
             "guides 列出适用的在用专题，按 section_id 回读条件和例外。")
    if missing:
        scope = "、".join(missing) + " 暂无逐条规则，仅可查看已收录专题。空结果不代表审核通过。" + scope
    return CheckList(version=stamp, as_of=day, platforms=names, stage=stage, guides=guides,
                     rules=cards, sources={r.source: rulebook.sources[r.source] for r in cards},
                     pending_ids=pending,
                     note=scope + "rules 为逐项依据，"
                          "cn 仅对所选国内平台生效。pending_ids 不用于判断。只审文案时不推断声画、"
                          "搬运或商业关系，不因缺素材证明或未选可选原创权益报警。"
                          "分开说明平台明文、个案提醒和表达优化。清单只覆盖已收录内容。")


def get_platform_rules(platforms: Platforms, stage: str = "all") -> CheckList:
    """按平台列出当前环节的全部在用规范专题和逐项核对依据，不按关键词或案例筛掉其他风险。
    stage 可用选题、口播、标题、简介、话题、声明、发布前、发布后复盘、申诉、全部，
    或 topic/script/copy/declaration/pre_publish/review/appeal/visual/account/all。"""
    return checklist(platforms, stage)


class Overview(BaseModel):
    version: str
    document_count: int
    kinds: dict[str, int]
    platforms: dict[str, int]
    stages: dict[str, int]
    topics: dict[str, int]
    rule_platforms: list[str]


class Edition(BaseModel):
    version: str
    git_revision: str | None
    indexed_at: datetime
    document_count: int
    mode: Literal["local", "snapshot"]


VISIBLE = "FROM docs WHERE state='在用' AND (grp IS NULL OR grp=?)"


def get_knowledge_overview(group_id: Group | None = None) -> Overview:
    """列出可查的在用篇数、类型、平台、环节、主题和有逐条规则的平台。跨平台文章按平台各计一次。"""
    check_group(group_id)
    with catalog() as (db, stamp):
        docs = [json.loads(row["info"]) for row in db.execute("SELECT info " + VISIBLE, (group_id,))]
    counts = {key: Counter(label for doc in docs for label in doc[key])
              for key in ("platforms", "stages", "topics")}
    return Overview(version=stamp, document_count=len(docs), kinds=Counter(d["kind"] for d in docs),
                    rule_platforms=list(CODES), **counts)


def get_knowledge_version(group_id: Group | None = None) -> Edition:
    """核对当前知识版本、部署时传入的 Git 提交、索引时间和范围内的在用篇数。"""
    check_group(group_id)
    with catalog() as (db, stamp):
        count = db.execute("SELECT count(*) " + VISIBLE, (group_id,)).fetchone()[0]
        return Edition(version=stamp, git_revision=index.published.revision if index.published else None,
                       indexed_at=index.indexed_at(), document_count=count,
                       mode="snapshot" if index.published else "local")
