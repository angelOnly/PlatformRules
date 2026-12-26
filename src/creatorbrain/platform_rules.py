"""已有逐条核对资料。与可按章节检索的运营手册分开，作为发布检查的补充依据。"""
from datetime import date, datetime, timedelta, timezone
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

Stage = Literal["topic", "script", "copy", "visual", "account", "declaration",
                "pre_publish", "appeal", "experience", "all"]
Category = Literal["technology", "ai", "news", "marketing", "finance", "health", "minors", "game"]
CN = {"douyin", "shipinhao", "xhs", "bilibili"}
NAMES = {"cn": "国内四平台共用", "douyin": "抖音", "shipinhao": "微信视频号",
         "xhs": "小红书", "bilibili": "哔哩哔哩", "youtube": "YouTube", "twitter": "X"}
STAGES = {"topic": "选题", "script": "口播", "copy": "发布文案", "visual": "画面与声音",
          "account": "账号操作", "declaration": "声明", "appeal": "申诉", "experience": "创作者经验"}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Record):
    title: str
    type: Literal["平台原文", "官方接口", "监管文件", "监管通报", "公告转载", "媒体报道", "创作者经验"]
    url: str
    verified: date
    published: str | None = None
    effective: date | None = None


class Entry(Record):
    id: str
    scope: str
    stages: list[Stage]
    kind: Literal["必须", "禁止", "限制推荐", "创收条件", "风险提示", "处置说明", "治理案例",
                  "倡导", "例外说明", "接口能力", "经验"]
    categories: list[Category]
    title: str
    check: str
    advice: str
    source: str
    section: str
    excerpt: str | None = None


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class RuleBook(Record):
    sources: dict[str, Source]
    entries: dict[str, Entry]

    def status(self, row, day):
        src = self.sources[row.source]
        if src.effective and day < src.effective:
            return "尚未生效"
        return "个案参考" if row.kind == "经验" else "本版收录"

    def rule_set(self, platforms, stage, day, inactive):
        """按平台和环节核对所有适用条目。关键词不参与筛选。"""
        scopes = set(platforms)
        if scopes & CN:
            scopes.add("cn")
        active, pending = [], []
        for row in self.entries.values():
            if row.scope not in scopes or row.kind == "经验":
                continue
            if stage == "review":
                if "appeal" not in row.stages and row.kind not in {"限制推荐", "处置说明", "创收条件"}:
                    continue
            elif stage == "pre_publish":
                if not set(row.stages) - {"appeal"}:
                    continue
            elif stage != "all" and stage not in row.stages:
                continue
            if self.status(row, day) == "尚未生效" or self.sources[row.source].url in inactive:
                pending.append(row.id)
            else:
                active.append(row)
        return active, pending


def load_rules(folder):
    sources = {k: Source.model_validate(v) for k, v in load_json(folder / "sources.json").items()}
    entries = {}
    for scope in NAMES:
        for item in load_json(folder / f"{scope}.json"):
            row = Entry.model_validate(item)
            if row.id in entries or row.scope != scope or row.source not in sources:
                raise ValueError(f"{row.id} 编号重复、平台有误或缺少依据，请检查 {scope}.json")
            if not row.stages or not set(row.stages) <= STAGES.keys():
                raise ValueError(f"{row.id} 缺少有效的适用阶段")
            if (row.kind == "经验") != (row.stages == ["experience"]) or (
                row.kind == "经验") != (sources[row.source].type == "创作者经验"):
                raise ValueError(f"{row.id} 经验与正式规则必须分开")
            entries[row.id] = row
    return RuleBook(sources=sources, entries=entries)


def today():
    return datetime.now(timezone(timedelta(hours=8))).date()
