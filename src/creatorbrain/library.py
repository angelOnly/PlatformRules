"""按章节检索本地手册。编目器负责校验和建库，不在 MCP 中重复解析 Markdown。"""
from __future__ import annotations

import json
import re
import unicodedata

from .config.settings import BOOK
from .db.index import catalog
from .lexicon import KINDS, LEXICON, PLATFORMS, STAGE_ALIASES, grams, norm, plain
from .models import Hit, Results, Reading, SectionLink

ALIASES = {alias: name for name, terms in PLATFORMS.items() for alias in terms}
PLATFORM_NAMES = re.compile("|".join(
    r"(?<![a-z0-9])" + t + r"(?![a-z0-9])" if t.isascii() else t
    for t in sorted(ALIASES, key=len, reverse=True)))
WORDS = re.compile(r"[a-z0-9\u3400-\u9fff]+")
STAGES = {name for values in STAGE_ALIASES.values() for name in values}


def platform_names(values):
    if values == []:
        raise ValueError("请填写平台名，查全部平台可省略 platforms。")
    result = []
    for raw in values or ():
        name = ALIASES.get(norm(raw))
        if not name:
            raise ValueError(f"未识别平台 {raw}，可用 " + "、".join(PLATFORMS))
        if name not in result:
            result.append(name)
    return result


def stages_for(stage):
    if stage is None or stage in {"all", "全部"}:
        return []
    if stage == "发布前":
        stage = "pre_publish"
    if stage in STAGE_ALIASES:
        return STAGE_ALIASES[stage]
    if stage in STAGES:
        return [stage]
    raise ValueError("环节应为选题、口播、标题、简介、话题、声明、发布后复盘或申诉。")


def plan(query, platforms):
    q = re.sub(r"b\s+站", "b站", unicodedata.normalize("NFKC", query).lower())
    inferred = list(dict.fromkeys(ALIASES[m.group()] for m in PLATFORM_NAMES.finditer(q)))
    names = platform_names(platforms) or inferred
    rest = PLATFORM_NAMES.sub(" ", q).strip()
    if len(inferred) > 1 and rest in LEXICON["connectors"]:
        rest = ""
    # 保留原始词，再补同义问题。只用平台作查询时可以浏览该平台。
    compact = norm(rest)
    direct = list(dict.fromkeys(WORDS.findall(rest)))
    if query.strip() and not (direct or inferred):
        raise ValueError("请输入有效的词语、篇号或平台。")
    extras = []
    if len(direct) > 1:
        direct = [t for t in direct if len(t) > 1 and t != "ai" and not t.isdigit()
                  and t not in LEXICON["fillers"]] + WORDS.findall(compact)
    # “5 秒完播率”和“AI 配音”是整体，单独检索数字或 AI 会带回几乎全库。
    direct.extend(re.findall(LEXICON["measures"], compact))
    if re.search(LEXICON["few_views"], compact):
        compact += "没流量"
    for triggers, synonyms in LEXICON["intents"]:
        found = [w for w in triggers if w in compact]
        if found:
            extras.extend([w for w in found if w not in LEXICON["generic"]] + synonyms)
    direct.extend(t for t in re.findall(r"[a-z][a-z0-9]*", rest) if len(t) > 2)
    direct = list(dict.fromkeys(direct))
    related = [w for w in dict.fromkeys(extras) if w not in direct]
    return names, direct, related


def _candidates(db, group_id, kinds, terms):
    params = [group_id, *kinds]
    where = ["d.state='在用'", "(d.grp IS NULL OR d.grp=?)",
             "d.kind IN (" + ",".join("?" for _ in kinds) + ")"]
    phrases = [grams(t) for t in terms]
    if phrases and all(phrases):
        # 先通过全文索引找候选，再核实连续原词，防止跨字段短语拼接。
        where.append("s.rowid IN (SELECT rowid FROM hits WHERE hits MATCH ?)")
        params.append(" OR ".join('"' + p + '"' for p in phrases))
    elif not terms:
        where.append("s.rowid=(SELECT min(rowid) FROM sections WHERE code=d.code)")
    return db.execute("""SELECT d.info,s.ref,s.heading,s.plain,s.body
                          FROM sections s JOIN docs d ON d.code=s.code WHERE """
                      + " AND ".join(where) + " ORDER BY s.rowid", params)


def platform_label(line):
    if line.startswith("|"):
        cell = line.split("|", 2)[1].strip()
    elif line.startswith("**"):
        cell = line[2:].partition("**")[0]
    else:
        return None
    return cell if cell in PLATFORMS else None


def scoped_body(info, row, names):
    """平台对照表只拿所选平台的行参与匹配，回读时仍给出完整上下文。"""
    body = row["body"]
    if not names or info["kind"] != "平台规范":
        return body
    only = info["dedicated"].get(row["ref"])
    if only and only not in names:
        return None
    keep = []
    for line in body.splitlines():
        label = platform_label(line)
        if not label or label in names:
            keep.append(line)
    return "\n".join(keep)


def best_line(body, words, names):
    best, score = "", -1
    for line in body.splitlines():
        if not line.strip():
            continue
        row = line.startswith("|")
        # 表格行和明确标出平台的段落保留在一起，避免摘句看不出适用对象。
        label = platform_label(line)
        pieces = [line] if row or label else re.split(r"(?<=[。！？])", line)
        for piece in pieces:
            text = plain(piece).removeprefix("- ")
            if not text:
                continue
            clean = norm(text)
            hits = sum(1 for w in words if w in clean)
            named = label in names
            value = hits * 2 + int(named)
            if value > score:
                best, score = text, value
    return best


def relevance(info, heading, body, direct, related, names):
    # 题名与主题只用于开篇。每条跳转必须有本节自己的命中。
    overview = heading == info["title"]
    subtitle, content = norm(heading), norm(body)
    tags = set(map(norm, info["topics"])) if overview else set()
    matched, score = [], 0
    for term in direct + related:
        strength = max(7 if term in subtitle else 0, 4 if term in tags else 0,
                       3 if term in content else 0,
                       12 if overview and term == info["code"].lower() else 0)
        if strength:
            score += strength * (3 if term in direct else 1)
            matched.append(term)
    if not matched and (direct or related):
        return None
    if names and len(info["platforms"]) == 1:
        score += 3
    if names and any(norm(name) in subtitle for name in names):
        score += 2
    return score, matched


def search(query="", platforms=None, stage=None, topics=None, kind=None, month=None,
           group_id=None, cases=False, root=BOOK):
    names, direct, related = plan(query, platforms)
    stages = stages_for(stage)
    kinds = ["生财复盘", "个人案例"] if cases else list(KINDS)
    if kind is not None:
        if kind not in kinds:
            raise ValueError("资料类型不适用，可用 " + "、".join(kinds))
        kinds = [kind]
    if month is not None:
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", month):
            raise ValueError("生财原帖月份请用 YYYY-MM，例如 2026-12。")
    if topics == []:
        raise ValueError("请给出主题或省略 topics。")
    if kind == "个人案例" and not group_id:
        raise ValueError("查个人案例请明确提供 group_id。")
    grouped = {}
    with catalog(root) as (db, stamp):
        for row in _candidates(db, group_id, kinds, direct + related):
            info = json.loads(row["info"])
            if (names and not set(names).intersection(info["platforms"])) or (
                    stages and not set(stages).intersection(info["stages"])) or (
                    topics and not set(topics).intersection(info["topics"])) or (
                    month and month not in info["months"]):
                continue
            body = scoped_body(info, row, names)
            if body is None:
                continue
            text = plain(body) if names and info["kind"] == "平台规范" else row["plain"]
            result = relevance(info, row["heading"], text, direct, related, names)
            if result is not None:
                score, matched = result
                grouped.setdefault(info["code"], []).append((score, row, matched, info, body))
    ranked = []
    for code, sections in grouped.items():
        sections.sort(key=lambda x: -x[0])
        score, row, matched, info, body = sections[0]
        hit = Hit(code=code, title=info["title"], kind=info["kind"], platforms=info["platforms"],
                  verified=info["verified"], section_id=row["ref"], heading=row["heading"],
                  excerpt=best_line(body, matched, names), matched=matched,
                  other_sections=[SectionLink(section_id=r["ref"], heading=r["heading"])
                                  for _, r, _, _, _ in sections[1:]])
        ranked.append((score, hit))
    hits = [h for _, h in sorted(ranked, key=lambda v: (-v[0], v[1].code))]
    note = "按篇去重。命中用于定位，请回读条件和依据。个案不能证明处罚。"
    if not group_id:
        note += "未指定案例组，只查公共资料。"
    if not hits:
        note += "当前范围未命中，不能据此认定平台允许或作品已通过审核。按平台核对请用 get_platform_rules。"
    return Results(version=stamp, platforms=names, count=len(hits), hits=hits, note=note)


def read(section_id, group_id=None, version=None, root=BOOK):
    with catalog(root) as (db, stamp):
        if version and stamp != version:
            raise ValueError("手册已更新，请重新检索后按本版章节读取。")
        code = section_id.partition("-")[0]
        doc = db.execute("""SELECT * FROM docs WHERE code=? AND state='在用'
                            AND (grp IS NULL OR grp=?)""", (code, group_id)).fetchone()
        if not doc:
            raise ValueError("当前范围内无此在用篇目，请检查篇号、状态或案例组后重新检索。")
        info = json.loads(doc["info"])
        rows = db.execute("SELECT ref,heading,body FROM sections WHERE code=? ORDER BY rowid",
                          (code,)).fetchall()
    links = [SectionLink(section_id=x["ref"], heading=x["heading"]) for x in rows]
    if section_id == code:
        heading = info["title"]
        body = "\n\n".join(("# " if i == 0 else "## ") + row["heading"] + "\n\n" + row["body"]
                           for i, row in enumerate(rows))
    else:
        row = next((r for r in rows if r["ref"] == section_id), None)
        if not row:
            raise ValueError("没有这个小节，可能已改名，请根据标题重新检索。")
        heading, body = row["heading"], row["body"]
    # 公开段落可以讨论脱敏事实，内部的个人篇目路径不作为证据返回给其他组。
    if info["kind"] != "个人案例":
        body = re.sub(r"\[([^\]]+)\]\(\.\./个人案例/[^)]+\)", r"\1", body)
    marks = set(re.findall("〔[0-9]+〕", body))
    sources = json.loads(doc["sources"])
    if marks and section_id != code:
        sources = [source for source in sources if source["mark"] in marks]
    note = "本节直接引用的依据。" if marks and section_id != code else "下列为全篇依据，编辑示例不等于官方条款。"
    return Reading(version=stamp, section_id=section_id, title=info["title"], code=code,
                   heading=heading, kind=info["kind"], platforms=info["platforms"],
                   verified=info["verified"], markdown=body, sources=sources,
                   sections=links, status=info["status"], note=note)
