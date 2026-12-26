"""把手册切成可独立定位的章节，供编目和离线阅读共用。"""
import hashlib
import re

from creatorbrain.lexicon import PLATFORMS, plain


def chapters(page):
    body = page["body"].partition("## 依据与日期")[0].strip()
    seen = set()
    for part in re.split(r"(?m)(?=^## )", body):
        heading, _, content = part.strip().partition("\n")
        title = heading.lstrip("# ").strip()
        if title in seen:
            raise ValueError(f"{page['path']}　重复小节名 {title}")
        seen.add(title)
        # 仅依赖篇号和小节名，插入新节不会让旧链接跳到别的段落。
        ref = page["编号"] + "-" + hashlib.sha256(title.encode()).hexdigest()[:10]
        yield dict(ref=ref, heading=title, markdown=content.strip(), text=plain(content))


def document(page):
    # 明确以单个平台名开头的规范小节有独立范围。跨平台对照仍保留全文。
    dedicated = {}
    if page["类型"] == "平台规范":
        for section in page["sections"][1:]:
            heading = section["heading"]
            names = [p for p in PLATFORMS if p in heading]
            if len(names) == 1 and re.match(re.escape(names[0]) + r"[\s，：,]", heading):
                dedicated[section["ref"]] = names[0]
    return dict(code=page["编号"], dedicated=dedicated, title=page["title"], kind=page["类型"],
                platforms=page["平台"], stages=page["环节"], topics=page["主题"],
                status=page["状态"], collected=str(page["收录"]), verified=str(page["复核"]),
                months=page["months"], path=page["类型"] + "/" + page["path"].name)
