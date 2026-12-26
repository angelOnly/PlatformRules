"""用实际 stdio 配置验证查询、回读和平台清单。变更原稿的测试只碰临时副本。"""
import asyncio
from datetime import date
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from creatorbrain.platform_rules import load_rules
from creatorbrain.config.settings import BOOK, ROOT
from creatorbrain.lexicon import PLATFORMS
from creatorbrain.db.index import index_path
from creatorbrain.tools import checklist

LOCAL = "本地本人"
CONFIG = dict(command=sys.executable, args=["-B", "-X", "utf8", str(ROOT / "server.py")])


async def verify_tools():
    params = StdioServerParameters(**CONFIG)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == {"search_handbook", "read_section",
                                            "find_similar_cases", "get_platform_rules",
                                            "get_knowledge_overview", "get_knowledge_version"}
        assert all(t.annotations.readOnlyHint for t in tools)
        schemas = {t.name: Draft202012Validator(t.outputSchema) for t in tools}

        async def call(name, **kwargs):
            response = await client.call_tool(name, kwargs)
            assert not response.isError, response.content
            value = response.structuredContent
            schemas[name].validate(value)
            assert json.loads(response.content[0].text) == value
            return value

        version = await call("get_knowledge_version")
        overview = await call("get_knowledge_overview")
        assert version["mode"] == "local" and overview["version"] == version["version"]
        assert version["document_count"] == overview["document_count"] and "个人案例" not in overview["kinds"]
        assert set(overview["platforms"]) == set(PLATFORMS)
        assert len(overview["rule_platforms"]) == 6
        public = await call("search_handbook", query="抖音没流量")
        assert public["hits"][0]["code"] == "E05"
        assert all(h["kind"] != "个人案例" for h in public["hits"])
        cases = await call("find_similar_cases", query="抖音没有流量，是为啥？发了5小时了", group_id=LOCAL)
        assert cases["hits"][0]["code"] == "C02"
        assert all(h["kind"] in {"个人案例", "生财复盘"} for h in cases["hits"])
        assert "C02" not in {h["code"] for h in (await call(
            "search_handbook", query="C02", group_id="其他组"))["hits"]}
        section = cases["hits"][0]["section_id"]
        for args in ({"section_id": "C02"}, {"section_id": section, "group_id": "其他组"}):
            assert (await client.call_tool("read_section", args)).isError
        record = await call("read_section", section_id=section, group_id=LOCAL, version=cases["version"])
        assert record["code"] == "C02" and record["sources"] and record["markdown"]
        print("已验证公共资料、个人组隔离和相似案例回读")

        samples = [("小红书没放链接也被判推广", "P01"), ("AI 配音怎么声明", "P03"),
                   ("B站参数对比", "E09"), ("视频号没人转发", "E07"),
                   ("油管没有广告", "E04"), ("X 半自动发帖", "P01"),
                   ("发布前要检查哪些", "P05"), ("5 秒完播率", "C02")]
        start = perf_counter()
        for question, expected in samples:
            row = await call("search_handbook", query=question, group_id=LOCAL)
            codes = [h["code"] for h in row["hits"]]
            assert len(set(codes)) == row["count"] and codes[0] == expected, (question, codes)
            first = row["hits"][0]
            doc = await call("read_section", section_id=first["section_id"],
                             group_id=LOCAL, version=row["version"])
            assert doc["heading"] == first["heading"] and doc["sources"]
            if question.startswith("小红书"):
                assert "没有链接" in doc["heading"] and "../个人案例/" not in doc["markdown"]
        print(f"{len(samples)} 组问答定位与回读通过，共 {(perf_counter()-start)*1000:.0f} 毫秒，含协议和结构校验")
        rows = await call("search_handbook", platforms=["xhs"], stage="口播", month="2026-10",
                          topics=["其他平台推广"], kind="生财复盘")
        assert "E03" in {h["code"] for h in rows["hits"]}
        assert not (await call("search_handbook", query="P04"))["count"]
        assert not (await call("search_handbook", query="未曾入册的测试字串"))["count"]
        one = await call("search_handbook", query="E05")
        assert one["count"] == 1 and not one["hits"][0]["other_sections"]

        rulebook = load_rules(ROOT / "rules")
        full = await call("get_platform_rules", platforms=list(PLATFORMS))
        ids = {r["id"] for r in full["rules"]}
        assert not ids.intersection(full["pending_ids"])
        assert ids | set(full["pending_ids"]) == {k for k, v in rulebook.entries.items() if v.kind != "经验"}
        for row in full["rules"]:
            key = row["source"]
            assert full["sources"][key]["url"] == rulebook.sources[key].url
        pre = await call("get_platform_rules", platforms=["小红书", "xhs"], stage="发布前")
        assert pre["platforms"] == ["小红书"]
        assert all(r["scope"] in {"cn", "xhs"} for r in pre["rules"])
        assert {"RH05", "RH02", "CN02"} <= {r["id"] for r in pre["rules"]}
        assert {"P01", "P03", "P05"} <= {g["code"] for g in pre["guides"]}
        assert not any(s["heading"].startswith("X ") for g in pre["guides"] for s in g["sections"])
        x = await call("get_platform_rules", platforms=["推特"], stage="账号")
        assert all(r["scope"] == "twitter" for r in x["rules"])
        assert "X01" in {r["id"] for r in x["rules"]}
        for name, args in [("get_platform_rules", {"platforms": []}),
                           ("search_handbook", {"platforms": ["未知平台"]}),
                           ("search_handbook", {"stage": "错别字"}),
                           ("read_section", {"section_id": "P04"})]:
            assert (await client.call_tool(name, args)).isError
        print("六平台逐项资料", len(ids), "条，暂不用于判断", len(full["pending_ids"]), "条")


async def verify_updates():
    # 同一个客户端从空缓存开始。新增、修订、校验失败和撤下都需要立即生效。
    with TemporaryDirectory(prefix="platform-rules-check-") as temp:
        root = Path(temp)
        shutil.copyfile(ROOT / "server.py", root / "server.py")
        shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "rules", root / "rules")
        shutil.copytree(ROOT / "plugins" / "creatorbrain", root / "plugins" / "creatorbrain")
        book = root / BOOK.name
        shutil.copytree(BOOK, book, ignore=shutil.ignore_patterns("*.html", "目录.md"))
        params = StdioServerParameters(command=CONFIG["command"], args=[*CONFIG["args"][:-1], str(root/"server.py")])
        cache = index_path(book)
        try:
            assert not cache.exists()
            async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
                await client.initialize()

                async def lookup(term):
                    result = await client.call_tool("search_handbook", {"query": term})
                    assert not result.isError, result.content
                    return result.structuredContent

                original = await lookup("E05")
                rules_path = root / "rules" / "xhs.json"
                rules = json.loads(rules_path.read_text(encoding="utf-8"))
                item = next(r for r in rules if r["id"] == "RH05")
                item["title"] = "同一进程刷新规则"
                rules_path.write_text(json.dumps(rules), encoding="utf-8")
                changed = (await client.call_tool("get_platform_rules", {"platforms": ["小红书"]})).structuredContent
                assert changed["version"] != original["version"]
                assert any(r["title"] == item["title"] for r in changed["rules"])
                f = next((book / "生财复盘").glob("E05-*.md"))
                body = f.read_text(encoding="utf-8")
                new = body.replace("## 依据与日期", "## 新增的检索验证段\n\n临时检索内容甲乙。\n\n## 依据与日期")
                f.write_text(new, encoding="utf-8")
                revised = await lookup("临时检索内容甲乙")
                assert revised["count"] == 1 and revised["version"] != original["version"]
                assert revised["hits"][0]["section_id"] != original["hits"][0]["section_id"]
                expired = await client.call_tool("read_section", {"section_id": "E05", "version": original["version"]})
                assert expired.isError and "已更新" in expired.content[0].text
                f.write_text(new.replace("〔1〕", "〔1919〕", 1), encoding="utf-8")
                broken = await client.call_tool("search_handbook", {"query": "E05"})
                assert broken.isError and "索引更新失败" in broken.content[0].text
                f.write_text(new.replace("状态: 在用", "状态: 历史"), encoding="utf-8")
                assert not (await lookup("临时检索内容甲乙"))["count"]
                assert not (book / "离线阅读.html").exists()
            # 只改变副本的核验状态。日期到了、原稿仍待生效时，不能自行转正。
            after = date(2026, 12, 29)
            assert "RH12" in checklist(["小红书"], "all", book, after).pending_ids
            p = next((book / "平台规范").glob("P04-*.md"))
            p.write_text(p.read_text(encoding="utf-8").replace("状态: 待生效", "状态: 在用"), encoding="utf-8")
            assert "RH12" in checklist(["小红书"], "all", book, date(2026, 12, 28)).pending_ids
            assert {"RH12", "RH13"} <= {r.id for r in checklist(["小红书"], "all", book, after).rules}
            print("隔离副本通过冷启动、按需更新、旧版本拒读、错误稿拦截、状态撤下及生效边界检查")
        finally:
            cache.unlink(missing_ok=True)


async def main():
    await verify_tools()
    await verify_updates()


if __name__ == "__main__":
    asyncio.run(main())
