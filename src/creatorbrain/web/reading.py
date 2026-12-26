"""以登录管理员选择的范围调用与 MCP 相同的查询和回读代码。"""
from markdown_it import MarkdownIt

from ..db.index import catalog
from ..lexicon import PLATFORMS
from ..library import read, search


def available_groups():
    with catalog() as (db, _):
        return [r[0] for r in db.execute(
            "SELECT DISTINCT grp FROM docs WHERE state='在用' AND grp IS NOT NULL ORDER BY grp")]


def overview():
    with catalog() as (db, version):
        count = db.execute("SELECT count(*) FROM docs WHERE state='在用' AND grp IS NULL").fetchone()[0]
    return dict(groups=available_groups(), platforms=list(PLATFORMS), version=version, public_count=count)


def render(markdown, sections=()):
    # 关闭原生 HTML、内嵌图片和自动加载的外部资源。出处仅在手动点击时打开。
    md = MarkdownIt("commonmark", {"html": False}).disable("image").enable("table")
    blocks = md.parse(markdown)
    anchors = iter(sections)
    for block in blocks:
        if block.type == "heading_open" and block.tag in ("h1", "h2"):
            section = next(anchors, None)
            if section:
                block.attrSet("id", section.section_id)
        for child in block.children or ():
            if child.type == "link_open":
                href = child.attrGet("href") or ""
                if href.startswith("https://"):
                    child.attrSet("target", "_blank")
                    child.attrSet("rel", "noopener noreferrer")
                else:
                    child.attrs.pop("href", None)
    return md.renderer.render(blocks, md.options, {})


def lookup(query, platform, kind, group):
    result = search(query, [platform] if platform else None, kind=kind, group_id=group)
    if not query.strip():
        result.hits.sort(key=lambda h: (h.kind != "平台规范", h.kind, -int(h.code[1:])))
    return result.model_dump(mode="json")


def article(code, version, group):
    doc = read(code, version=version, group_id=group)
    if code != doc.code:
        raise ValueError("请通过篇号打开文章。")
    return dict(code=code, title=doc.title, kind=doc.kind, platforms=doc.platforms,
                verified=str(doc.verified), version=doc.version, html=render(doc.markdown, doc.sections),
                sections=[s.model_dump() for s in doc.sections],
                sources=[dict(s.model_dump(), location=render(s.location)) for s in doc.sources])
