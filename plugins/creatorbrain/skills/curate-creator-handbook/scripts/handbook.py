"""检查本地手册原件，按平台和创作环节编目，生成单文件离线阅读版。"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from datetime import date
from html import escape
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import yaml
from markdown_it import MarkdownIt
# 编目和查询使用同一套分词及索引格式。
sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "src"))
from creatorbrain.db.index import fingerprint, index_path, open_index
from creatorbrain.db.writer import write_index
from creatorbrain.lexicon import GUIDE, KINDS, LEXICON, pack
from creator_index import chapters, document

MD = MarkdownIt("commonmark", {"html": False}).enable("table")


def require(ok, file, problem):
    if not ok:
        raise ValueError(f"{file}　{problem}")


def parse(file):
    raw = file.read_text(encoding="utf-8-sig")
    header, body = raw.removeprefix("---\n").split("\n---\n", 1)
    meta = yaml.safe_load(header)
    kind = file.parent.name
    code = str(meta["编号"])
    require(meta["类型"] == kind and re.fullmatch(KINDS[kind] + r"\d+", code)
            and file.name.startswith(code + "-"), file, "篇号、分类与文件名不符")
    for name in ("平台", "环节", "主题"):
        value = meta[name]
        require(isinstance(value, list) and value and all(isinstance(x, str) and x.strip()
                for x in value) and len(set(value)) == len(value), file, f"{name}缺项或重复")
    require(meta["状态"] in ("在用", "待核", "待生效", "历史"), file, "未知状态")
    if kind == "个人案例":
        require(isinstance(meta.get("案例组"), str) and meta["案例组"].strip() == meta["案例组"]
                and meta["案例组"], file, "需要非空的脱敏案例组")
    else:
        require("案例组" not in meta, file, "公共文章不能设置案例组")
    for key in ("收录", "复核"):
        meta[key] = date.fromisoformat(str(meta[key]))
    require(meta["复核"] >= meta["收录"], file, "复核早于收录")
    titles = re.findall(r"^# (.+)$", body, re.M)
    require(len(titles) == 1, file, "每篇应有一个主标题")
    text, sep, sources = body.partition("## 依据与日期")
    require(sep and "发布或更新" in sources and "事件或生效" in sources, file, "缺少来源日期")
    marks = re.findall(r"^\|\s*〔(\d+)〕\s*\|", sources, re.M)
    require(marks and len(set(marks)) == len(marks) and
            set(marks) == set(re.findall(r"〔(\d+)〕", text)), file, "原文代号和依据表不匹配")
    months = set()
    evidence = []
    for line in sources.splitlines():
        if not re.match(r"^\|\s*〔\d+〕", line):
            continue
        cells = [x.strip() for x in line.strip().strip("|").split("|")]
        require(len(cells) == 5 and all(cells), file, "来源行缺字段")
        evidence.append(dict(zip(("mark", "location", "published", "event", "supports"), cells)))
        if kind != "个人案例":
            require("](https://" in cells[1], file, "请补充原文定位")
        # 同一篇可能综合多月的作者经历，月份索引只取生财原帖的发布日期。
        if kind == "生财复盘" and "](https://scys.com/" in cells[1]:
            months.update(re.findall(r"\b\d{4}-(?:0[1-9]|1[0-2])\b", cells[2]))
        for cell in cells[2:4]:
            for d in re.findall(r"\d{4}-\d\d-\d\d", cell):
                date.fromisoformat(d)
    page = dict(meta, title=titles[0], body=body.strip(), path=file, months=sorted(months), sources=evidence)
    page["sections"] = list(chapters(page))
    page["document"] = document(page)
    return page


def links_and_html(file, text, anchors, inactive, sections=()):
    """离线版把相对路径改成同页跳转。外部依据保留为普通链接。"""
    tokens = MD.parse(text)
    refs = iter(row["ref"] for row in sections)
    for block in tokens:
        if block.type == "heading_open" and block.tag in ("h1", "h2"):
            ref = next(refs, None)
            if ref:
                block.attrSet("id", ref)
                block.attrSet("tabindex", "-1")
        for token in block.children or []:
            if token.type != "link_open":
                continue
            href = token.attrGet("href")
            dest = urlsplit(href)
            if dest.scheme:
                require(dest.scheme == "https" and dest.netloc, file, f"检查出处 {href}")
                continue
            local = (file.parent / unquote(dest.path)).resolve()
            require(local in anchors and not dest.fragment, file, f"本地链接无对应篇目 {unquote(href)}")
            token.attrSet("href", "#" + anchors[local])
            if local in inactive:
                token.attrSet("data-state", inactive[local])
    return MD.renderer.render(tokens, MD.options, {})


def collect(root):
    pages = [parse(f) for k in KINDS for f in sorted((root / k).glob("*.md"))]
    require(pages, root, "未找到手册篇目")
    return pages


def compile_book(root, pages=None):
    guide = root / GUIDE
    if pages is None:
        pages = collect(root)
    anchors = {guide: "intro", **{p["path"]: p["编号"] for p in pages}}
    require(len(set(anchors.values())) == len(anchors), root, "篇号重复")
    inactive = {p["path"]: p["状态"] for p in pages if p["状态"] != "在用"}
    intro = links_and_html(guide, guide.read_text(encoding="utf-8-sig"), anchors, inactive)
    navigation = ['<a href="#find" id="find-link">搜索手册 <kbd>/</kbd></a>', '<a href="#intro">导读与更新</a>']
    chapters = ['<article id="intro">' + intro + '</article>']
    ix = ["# 自媒体运营手册", "", "[搜索手册与离线阅读](离线阅读.html) · [导读与更新](导读与更新.md)", "",
          "正文可离线使用。复核日表示最近核对资料的日期，实际事件和生效时间见各篇文末。", ""]
    catalogs = {k: defaultdict(list) for k in ("平台", "环节", "主题", "生财原帖月份")}
    archive = "待核、待生效与历史记录"
    for group in [*KINDS, archive]:
        rows = [p for p in pages if (p["类型"] if p["状态"] == "在用" else archive) == group]
        if not rows:
            continue
        navigation.append("<h3>" + group + "</h3>")
        ix += ["## " + group, "", "| 问题 | 编号 | 平台 | 复核日 | 状态 |",
               "|---|---|---|---|---|"]
        for page in rows:
            code, title, f = page["编号"], page["title"], page["path"]
            relative = f.relative_to(root).as_posix()
            platform = "、".join(page["平台"])
            state = page["状态"]
            ix += [f'| [{title}]({relative}) | {code} | {platform} | {page["复核"]} | {state} |']
            if state == "在用":
                for field, mapping in catalogs.items():
                    for name in (page["months"] if field == "生财原帖月份" else page[field]):
                        mapping[name].append((title, relative, code, group))
            label = "" if state == "在用" else f"【{state}】"
            navigation.append(f'<a href="#{code}">{label}{escape(title)} <b>{code}</b></a>')
            stamp = f'{page["类型"]}　/　{code}　·　{state}　·　收录 {page["收录"]}　·　复核 {page["复核"]}'
            meta = "　·　".join((platform, "、".join(page["环节"]), "、".join(page["主题"])))
            html = links_and_html(f, page["body"], anchors, inactive, page["sections"])
            notice = "" if not label else f'<p class="notice">{label}本篇保留供核对，请勿作为当前操作依据。</p>'
            chapters.append(f'<article id="{code}"><div class="date">{stamp}</div>'
                            f'<div class="tags">{escape(meta)}</div>{notice}{html}'
                            '<footer><a href="#find">返回搜索 ↑</a>　·　<a href="#browse">分类查阅</a></footer></article>')
        ix.append("")
    # 各个索引沿用原稿标题。只看分类就能选文章，不要求读者记住篇号。
    browse = []
    for field, mapping in catalogs.items():
        if not mapping:
            continue
        ix += [f"## 按{field}查阅", ""]
        browse.append(f'<details><summary>按{field}查阅</summary>')
        entries = mapping.items()
        if field == "生财原帖月份":
            entries = sorted(entries, reverse=True)
            ix += ["按原帖发布月份收录。综合多份经验的一篇会在不同月份出现。", ""]
        for name, entries_in_group in entries:
            ix += [f"### {name}", ""]
            browse.append(f'<h3>{escape(name)}</h3><ul>')
            for title, relative, code, group in entries_in_group:
                ix.append(f"- [{title}]({relative})　·　{group} {code}")
                browse.append(f'<li><a href="#{code}">{escape(title)}</a> '
                              f'<small>·　{group} {code}</small></li>')
            ix.append("")
            browse.append('</ul>')
        browse.append('</details>')
    if browse:
        navigation.insert(2, '<a href="#browse">分类查阅</a>')
        chapters.insert(1, '<section id="browse"><h2>分类查阅</h2>'
                        + "".join(browse) + '</section>')
    assets = Path(__file__).resolve().parents[1] / "assets"
    # 单文件离线使用。每个段落的正文只渲染一次，搜索从对应的正文节点读取文字。
    catalog = [dict(p["document"], refs=[s["ref"] for s in p["sections"]])
               for p in pages if p["状态"] == "在用"]
    config = pack(dict(lexicon=LEXICON, pages=catalog)).replace("<", "\\u003c")
    html = (assets/"阅读版.html").read_text(encoding="utf-8")
    html = html.replace("<!--SEARCH-DATA-->", config).replace(
        "/*SEARCH-CODE*/", (assets/"search.js").read_text(encoding="utf-8"))
    html = html.replace("<!--NAV-->", "\n".join(navigation))
    html = html.replace("<!--PAGES-->", "\n".join(chapters))
    all_ids = set(re.findall(r' id="([^"]+)"', html))
    require(set(anchors.values()) <= all_ids, assets, "篇目未完整生成")
    require(all(s["ref"] in all_ids for p in pages for s in p["sections"]), assets, "小节定位不完整")
    print("已核对", len(pages), "篇，在用", len(pages) - len(inactive), "篇，覆盖", len(catalogs["平台"]), "个平台。")
    return {"目录.md": "\n".join(ix), "离线阅读.html": html}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--build", action="store_true", help="重新生成目录、离线阅读版和全文索引")
    modes.add_argument("--index-only", action="store_true", help="只重建本地检索缓存，供 MCP 按需调用")
    modes.add_argument("--snapshot", type=Path, help="为 NAS 镜像生成校验过的独立索引")
    args = parser.parse_args()
    root = args.root.resolve()
    version = fingerprint(root)
    pages = collect(root)
    published = compile_book(root, pages)
    path = args.snapshot.resolve() if args.snapshot else index_path(root)
    if args.build or args.index_only or args.snapshot:
        write_index(root, pages, version, path)
    if args.index_only or args.snapshot:
        return
    for name, value in published.items():
        target = root / name
        if args.build:
            temp = target.with_suffix(target.suffix + ".tmp")
            temp.write_text(value, encoding="utf-8")
            temp.replace(target)
        require(target.is_file() and target.read_text(encoding="utf-8") == value,
                name, "生成物未同步，请加 --build")
    require(index_path(root).is_file(), root, "缺少检索索引，请执行 --build")
    db = open_index(index_path(root))
    try:
        require(db.execute("SELECT version FROM edition").fetchone()[0] == version,
                root, "索引版本不一致，请执行 --build")
        expected = {s["ref"] for p in pages for s in p["sections"]}
        require({r[0] for r in db.execute("SELECT ref FROM sections")} == expected,
                root, "索引小节不匹配，请执行 --build")
        require(db.execute("SELECT count(*) FROM hits").fetchone()[0] == len(expected),
                root, "检索条数不符，请执行 --build")
    finally:
        db.close()
    print("目录、离线阅读版和全文索引均与 Markdown 原件一致。")


if __name__ == "__main__":
    main()
