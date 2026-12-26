"""将当前手册和官方原文位置生成适合人阅读的 Markdown。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from creatorbrain.config.settings import ROOT
from creatorbrain.platform_rules import NAMES, STAGES, today, load_rules

def render():
    day = today()
    book = load_rules(ROOT / "rules")
    lines = ["# 六个平台视频运营规范", "",
             f"生成日 {day}　·　{len(book.sources)} 个来源", "",
             "正文为中文归纳，调整建议属于编辑判断。每项都可点击对应出处。时间未公示的动态页面只记核验日。"
             "同一份中文内容在不同平台的适用范围不同，国内共用项仅用于抖音、视频号、小红书及哔哩哔哩。", "",
             "**怎么查**　先按平台查，再搜索标题、口播、声明或编号。规则查询结果只能用来辅助审阅，不能据此推断账号已被处罚。", "",
             "**如何判断**　先对照原句及上下文。引用后反驳、教学举例、假设和作者自己的断言要分开。"
             "把有依据的违规风险、分发限制、创收条件、待核实的事实和优化建议分开。"
             "禁止项也需要证明触发条件。对照不到原件时写明未检查。", "",
             "**发布声明**　先确认配音、画面、素材权利、商业关系及受众，按实际界面处理。"
             "同一段内容同时触发多个条件时，保留待确认项。不要用个人观点代替 AI 披露。", ""]
    for group, label in [*NAMES.items(), ("later","待生效条款"), ("examples","创作者经验")]:
        rows = [r for r in book.entries.values() if (
            "examples" if r.kind == "经验" else "later" if book.status(r, day) == "尚未生效" else r.scope) == group]
        if not rows:
            continue
        lines += [f"## {label}（{len(rows)}）",""]
        if group == "examples":
            lines += ["以下均为作者自述，不用于判罚、推断阈值或代替平台公告。",""]
        for r in rows:
            s = book.sources[r.source]
            loc = f" · {NAMES[r.scope]}" if group in ("later","examples") else ""
            lines += [f"### {r.id}　{r.title}{loc}", "",
                      f"**{r.kind}**　{' / '.join(STAGES[x] for x in r.stages)}", "",
                      r.check, "", "**核对与调整**　"+r.advice,""]
            dates = ([f"发布或更新 {s.published}"] if s.published else []) + (
                [f"生效 {s.effective}"] if s.effective else []) + [f"核验 {s.verified}"]
            lines += [f"[{s.title}]({s.url}) · {r.section} · {s.type} · {' · '.join(dates)}",""]
    path = ROOT / "build" / "逐条规则.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines),encoding="utf-8")
    print(path)

if __name__ == "__main__":
    render()
