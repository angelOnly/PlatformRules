"""用两个独立客户端同时查真实的 Streamable HTTP 服务，验证权限和检索依据。"""
import argparse
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCAL = "本地本人"
SAMPLES = [
    ("抖音要一万粉吗", "有效粉丝", "〔6〕"),
    ("B站1000粉", "LV3", "〔5〕"),
    ("视频号100粉", "有效关注", "〔3〕"),
    ("小红书500粉", "买手合作", "〔7〕"),
    ("今日头条0粉", "10 秒", "〔2〕"),
    ("公众号流量主", "返佣商品", "〔4〕"),
    ("快手创作者激励计划", "广告效果", "〔8〕"),
    ("YouTube创收门槛", "合格观看小时", "〔9〕"),
    ("TikTok创作者奖励计划", "1,000 次", "〔13〕"),
    ("X原创内容奖励", "50 万次", "〔14〕"),
]


@asynccontextmanager
async def connect(url, token):
    headers = {"Authorization": "Bearer " + token}
    async with httpx.AsyncClient(headers=headers, trust_env=False) as http:
        async with streamable_http_client(url + "/mcp", http_client=http) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                yield session


async def check(url, public_key, owner_key):
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await http.get(url + "/health")).json() == {"status": "ok"}
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            denied = await http.post(url + "/mcp", headers=headers)
            assert denied.status_code == 401 and denied.headers["www-authenticate"] == "Bearer"
        blocked = await http.post(url + "/mcp", headers={"Authorization": "Bearer " + public_key,
                                                       "Origin": "https://example.org"})
        assert blocked.status_code == 403

    async with connect(url, public_key) as public, connect(url, owner_key) as owner:
        tools = (await public.list_tools()).tools
        schemas = {t.name: Draft202012Validator(t.outputSchema) for t in tools}
        assert set(schemas) == {"get_knowledge_version", "get_knowledge_overview", "search_handbook",
                                "read_section", "find_similar_cases", "get_platform_rules"}
        assert all(t.annotations.readOnlyHint and not t.annotations.openWorldHint for t in tools)

        async def call(client, name, **kwargs):
            result = await client.call_tool(name, kwargs)
            assert not result.isError, result.content
            schemas[name].validate(result.structuredContent)
            return result.structuredContent

        async def reject(client, name, **kwargs):
            result = await client.call_tool(name, kwargs)
            assert result.isError, name

        version = await call(public, "get_knowledge_version")
        overview = await call(owner, "get_knowledge_overview")
        assert version["mode"] == "snapshot" and overview["version"] == version["version"]
        assert len(overview["platforms"]) == 10 and len(overview["rule_platforms"]) == 6
        assert "个人案例" not in overview["kinds"] and overview["document_count"] == version["document_count"]
        private = await call(owner, "get_knowledge_overview", group_id=LOCAL)
        assert private["document_count"] == overview["document_count"] + private["kinds"]["个人案例"]
        await reject(owner, "read_section", section_id="C03")
        await reject(owner, "read_section", section_id="C03", group_id="另一组")
        await reject(public, "read_section", section_id="P08", version="old")
        for name, args in [("read_section", {"section_id": "C03"}), ("search_handbook", {"query": "C03"}),
                           ("find_similar_cases", {"query": "B站还差多少粉"}),
                           ("get_knowledge_version", {}), ("get_knowledge_overview", {})]:
            await asyncio.gather(reject(public, name, group_id=LOCAL, **args),
                                 call(owner, name, group_id=LOCAL, **args))
        cases = await call(owner, "find_similar_cases", query="B站还差多少粉", group_id=LOCAL)
        assert cases["hits"][0]["code"] == "C03"
        for term in ("P04", "P09", "P10", "C03", "完全没有收录的临时字串甲乙"):
            assert not (await call(public, "search_handbook", query=term))["hits"]
        for question, word, mark in SAMPLES:
            result = await call(public, "search_handbook", query=question)
            hit = result["hits"][0]
            assert hit["code"] == "P08", question
            doc = await call(public, "read_section", section_id=hit["section_id"], version=result["version"])
            assert word in doc["markdown"] and mark in {s["mark"] for s in doc["sources"]}, question
        row = await call(public, "get_platform_rules", platforms=["快手", "公众号", "今日头条", "TikTok"])
        assert not row["rules"] and "暂无逐条规则" in row["note"] and any(g["code"] == "P08" for g in row["guides"])
        print("HTTP 实测通过，两个并发客户端、鉴权、个人案例隔离、十平台收益章节及证据、未命中。")
        print("版本", version["version"], "提交", version["git_revision"], "在用", private["document_count"])
        return version


def create_config(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    clients = [{"token": secrets.token_hex(32), "groups": groups} for groups in ([], [LOCAL])]
    with path.open("x", encoding="utf-8") as out:
        yaml.safe_dump({"clients": clients}, out, allow_unicode=True)
    return [c["token"] for c in clients]


async def web_check(url, original):
    async with httpx.AsyncClient(base_url=url, trust_env=False, headers={"X-CreatorBrain": "web"}) as admin:
        assert (await admin.get("/api/session")).json() == {
            "ready": False, "authenticated": False, "can_setup": True}
        assert (await admin.get("/api/keys", headers={"Authorization": "Bearer "+original})).status_code == 401
        assert (await admin.post("/api/read", json={"code": "C03"})).status_code == 401
        attempts = [{"password": secrets.token_urlsafe()} for _ in range(2)]
        for headers in ({"X-Forwarded-For": "127.0.0.1"}, {"Host": "example.org"}):
            assert not (await admin.get("/api/session", headers=headers)).json()["can_setup"]
            assert (await admin.post("/api/setup", json=attempts[0], headers=headers)).status_code == 403
        assert (await admin.post("/api/setup", json={"password": "  "})).status_code == 400
        # 同一份未初始化的授权库只能接受一次设置。
        results = await asyncio.gather(*(admin.post("/api/setup", json=item) for item in attempts))
        assert sorted(r.status_code for r in results) == [200, 400]
        winner = next(i for i, r in enumerate(results) if r.is_success)
        auth = attempts[winner]
        assert "Max-Age=2592000" in results[winner].headers["set-cookie"]
        assert (await admin.get("/api/session")).json() == {
            "ready": True, "authenticated": True, "can_setup": False}
        assert (await admin.post("/api/setup", json=auth)).status_code == 400
        assert (await admin.post("/api/keys", json={}, headers={"Origin": "https://example.org"})).status_code == 403
        meta = (await admin.get("/api/overview")).json()
        assert LOCAL in meta["groups"]
        result = (await admin.post("/api/search", json={"query": "抖音一万粉"})).json()
        hit = result["hits"][0]
        body = (await admin.post("/api/read", json={"code": hit["code"], "version": result["version"]})).json()
        assert hit["code"] == "P08" and hit["section_id"] in body["html"] and body["sources"]
        assert (await admin.post("/api/read", json={"code": "P08", "version": "old"})).status_code == 400
        case = {"code": "C03", "version": result["version"]}
        assert (await admin.post("/api/read", json=case)).status_code == 400
        assert (await admin.post("/api/read", json={**case, "group": LOCAL})).is_success

        details = {"name": "临时设备", "groups": []}
        created = (await admin.post("/api/keys", json=details)).json()
        token, path = created["token"], "/api/keys/" + str(created["id"])
        assert token not in (await admin.get("/api/keys")).text
        async with connect(url, token) as client:
            args = {"section_id": "C03", "group_id": LOCAL}
            assert (await client.call_tool("read_section", args)).isError
            assert (await admin.patch(path, json={**details, "groups": [LOCAL]})).is_success
            assert not (await client.call_tool("read_section", args)).isError
            assert (await admin.patch(path, json=details)).is_success
            assert (await client.call_tool("read_section", args)).isError
        assert (await admin.get("/api/keys")).json()["clients"][0]["last_used"]
        async with httpx.AsyncClient(base_url=url, trust_env=False) as raw:
            headers = {"Authorization": "Bearer "+token}
            assert (await admin.patch(path, json={"state": "disabled"})).is_success
            assert (await raw.post("/mcp", headers=headers)).status_code == 401
            async with connect(url, original) as other:
                assert not (await other.call_tool("get_knowledge_version", {})).isError
            assert (await admin.patch(path, json={"state": "active"})).is_success
            async with connect(url, token) as same:
                assert not (await same.call_tool("get_knowledge_version", {})).isError
            assert (await admin.delete(path)).is_success
            assert (await raw.post("/mcp", headers=headers)).status_code == 401
            assert (await admin.patch(path, json={"state": "active"})).status_code == 400
        assert (await admin.post("/api/logout", json={})).is_success
        assert (await admin.get("/api/keys")).status_code == 401
        assert (await admin.post("/api/login", json=attempts[1 - winner])).status_code == 400
        login = await admin.post("/api/login", json=auth)
        assert login.is_success and "Max-Age=2592000" in login.headers["set-cookie"]
        print("Web 首次设置、30 天登录、会话隔离、在线阅读和授权变更通过")
        return token, auth["password"]


async def local_test(root):
    config = root / "config.yml"
    tokens = create_config(config)
    # 旧授权只可显式导入一次，服务自身不依赖配置文件。
    sys.path.insert(0, str(ROOT / "src"))
    from creatorbrain.config.settings import load_clients
    invalid = root / "invalid.yml"
    for text in ("clients: []", "clients: [{token: ''}]", "clients: [{token: x}, {token: x}]",
                 "clients: [{token: x, groups: 本地本人}]"):
        invalid.write_text(text, encoding="utf-8")
        try:
            load_clients(invalid)
        except ValueError:
            continue
        raise AssertionError("错误配置未被拦截")
    snapshot = root / "knowledge.sqlite3"
    compiler = ROOT / "plugins/creatorbrain/skills/curate-creator-handbook/scripts/handbook.py"
    subprocess.run([sys.executable, "-B", str(compiler), str(ROOT / "运营手册"), "--snapshot", str(snapshot)], check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    cli = [sys.executable, "-B", str(ROOT / "server.py"), "--data-dir", str(root / "data")]
    subprocess.run([*cli, "--import-keys", str(config)], check=True)
    assert subprocess.run([*cli, "--import-keys", str(config)], capture_output=True).returncode != 0
    process = subprocess.Popen([sys.executable, "-B", str(ROOT / "server.py"), "--http",
                                "--snapshot", str(snapshot), "--data-dir", str(root / "data"), "--port", str(port)],
                               env={**os.environ, "GIT_REVISION": "test-local"})
    try:
        async with httpx.AsyncClient(trust_env=False) as http:
            for _ in range(150):
                if process.poll() is not None:
                    raise RuntimeError("测试服务启动失败")
                try:
                    if (await http.get(url + "/health")).is_success:
                        break
                except httpx.ConnectError:
                    pass
                await asyncio.sleep(0.1)
            else:
                raise TimeoutError("等待测试服务就绪超时")
        revoked, password = await web_check(url, tokens[0])
        version = await check(url, *tokens)
        access_file = root / "data/access.sqlite3"
        raw = access_file.read_bytes()
        assert all(secret.encode() not in raw for secret in [*tokens, password, revoked])
        with sqlite3.connect(access_file) as db:
            assert db.execute("SELECT count(*) FROM clients WHERE state='revoked'").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
            assert 29 * 86400 < db.execute("SELECT expires - unixepoch() FROM sessions").fetchone()[0] <= 30 * 86400
        db.close()
        assert version["git_revision"] == "test-local"
        assert (root / "data" / (version["version"] + ".sqlite3")).read_bytes() == snapshot.read_bytes()
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="已启动的隔离测试服务根地址")
    parser.add_argument("--test-config", type=Path, help="仅传临时测试配置，首项公共，次项本人")
    args = parser.parse_args()
    if args.url and args.test_config:
        items = yaml.safe_load(args.test_config.read_text(encoding="utf-8"))["clients"]
        asyncio.run(check(args.url.rstrip("/"), *(item["token"] for item in items)))
    elif args.url or args.test_config:
        parser.error("外部测试需要同时指定 --url 和 --test-config")
    else:
        with TemporaryDirectory() as directory:
            asyncio.run(local_test(Path(directory)))
