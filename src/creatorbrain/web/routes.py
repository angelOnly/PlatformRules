"""浏览器会话仅用于管理界面。MCP Bearer 密钥不能登录网页。"""
from ipaddress import ip_address
import os
from pathlib import Path
import sqlite3
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from ..db.access import Access, SESSION_SECONDS
from . import reading

ASSETS = Path(__file__).parent / "static"
FILES = ("index.html", "app.css", "app.js")
COOKIE = "creatorbrain_session"
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
                               "frame-ancestors 'none'; form-action 'self'",
}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeyDetails(Payload):
    name: str
    groups: list[str]


class Query(Payload):
    query: str = ""
    platform: str | None = None
    kind: Literal["平台规范", "生财复盘", "个人案例"] | None = None
    group: str | None = None


class Read(Payload):
    code: str
    version: str
    group: str | None = None


def group_scope(group):
    if group is not None and group not in reading.available_groups():
        raise ValueError("所选案例组已不可用，请刷新。")
    return group


def key_details(body):
    item = KeyDetails.model_validate(body)
    if not item.name.strip():
        raise ValueError("请填写客户端名称。")
    if not set(item.groups) <= set(reading.available_groups()):
        raise ValueError("请核对可用案例组。")
    return dict(name=item.name.strip(), groups=set(item.groups))


def reply(data, status=200):
    return JSONResponse(data, status, headers=HEADERS)


def local_peers():
    """Docker 将宿主机对回环端口的访问转为来自网桥网关的连接。"""
    peers = {"127.0.0.1", "::1"}
    if os.getenv("CREATORBRAIN_BIND") == "127.0.0.1":
        route = Path("/proc/net/route")
        if route.is_file():
            for line in route.read_text().splitlines()[1:]:
                _, destination, gateway, *_ = line.split()
                if destination == "00000000" and gateway != "00000000":
                    peers.add(str(ip_address(bytes.fromhex(gateway)[::-1])))
    return peers


def build_web(access: Access):
    local = local_peers()
    trusted = os.getenv("CREATORBRAIN_SETUP_IP")
    if trusted:
        trusted = str(ip_address(trusted.strip()))

    def can_setup(request):
        # 只看实际连接来源。反向代理不能代表访问者认领管理员。
        if not request.client or any(h in request.headers for h in
                                     ("forwarded", "x-forwarded-for", "x-real-ip", "x-forwarded-host")):
            return False
        peer = request.client.host
        if trusted and peer == trusted:
            return True
        return peer in local and request.url.hostname in {"127.0.0.1", "localhost", "::1"}

    for name in FILES:
        if not (ASSETS / name).stat().st_size:
            raise ValueError(f"网页资源为空：{name}")

    def page(request):
        asset = request.path_params.get("asset", "index.html")
        if asset not in FILES:
            return reply({"error": "没有这个文件。"}, 404)
        return FileResponse(ASSETS / asset, headers=HEADERS)

    def dispatch(request, data):
        path, method = request.url.path, request.method
        session = request.cookies.get(COOKIE, "")
        if path == "/api/session":
            ready = access.ready()
            return reply({"ready": ready, "authenticated": access.signed_in(session),
                          "can_setup": not ready and can_setup(request)})
        if path in ("/api/login", "/api/setup"):
            if path == "/api/setup" and not can_setup(request):
                return reply({"error": "请从服务本机或受信任的设备首次设置密码。"}, 403)
            password = data.get("password")
            if not isinstance(password, str):
                raise ValueError("登录信息不完整。")
            token = access.setup(password) if path == "/api/setup" else access.login(password)
            res = reply({"authenticated": True})
            secure = request.url.scheme == "https" or request.headers.get("origin", "").startswith("https://")
            res.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                           secure=secure, samesite="strict", path="/api")
            return res
        if path == "/api/logout":
            access.logout(session)
            res = reply({"authenticated": False})
            res.delete_cookie(COOKIE, path="/api")
            return res
        if not access.signed_in(session):
            return reply({"error": "请重新登录管理员。"}, 401)
        if path == "/api/overview":
            return reply(reading.overview())
        if path == "/api/search":
            item = Query.model_validate(data)
            return reply(reading.lookup(item.query, item.platform, item.kind, group_scope(item.group)))
        if path == "/api/read":
            args = Read.model_validate(data)
            return reply(reading.article(args.code, args.version, group_scope(args.group)))
        if path == "/api/keys":
            if method == "GET":
                return reply({"clients": access.list_keys()})
            return reply(access.create(**key_details(data)), 201)
        key_id = request.path_params["key_id"]
        if method == "DELETE":
            access.change(key_id, state="revoked")
        elif set(data) == {"state"} and data["state"] in ("disabled", "active"):
            access.change(key_id, state=data["state"])
        else:
            access.change(key_id, **key_details(data))
        return reply({"ok": True})

    async def api(request: Request):
        # 同源 JavaScript 才能通过浏览器携带此自定义头。不开放 CORS。
        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if (origin and origin not in {f"http://{host}", f"https://{host}"}) or (
                request.method != "GET" and request.headers.get("x-creatorbrain") != "web"):
            return reply({"error": "请从知识库网页操作，并检查代理是否保留 Host。"}, 403)
        try:
            data = {} if request.method in {"GET", "DELETE"} else await request.json()
            if not isinstance(data, dict):
                raise ValueError("请输入有效参数。")
            return await run_in_threadpool(dispatch, request, data)
        except (ValidationError, UnicodeError, OverflowError):
            return reply({"error": "请核对输入的字段和类型。"}, 400)
        except ValueError as exc:
            return reply({"error": str(exc)}, 400)
        except sqlite3.Error:
            return reply({"error": "数据库暂时不可用，请检查挂载或稍后重试。"}, 503)

    return Starlette(routes=[
        Route("/", page), Route("/static/{asset}", page),
        *[Route("/api/" + name, api, methods=["GET"]) for name in ("session", "overview")],
        *[Route("/api/" + name, api, methods=["POST"])
          for name in ("setup", "login", "logout", "search", "read")],
        Route("/api/keys", api, methods=["GET", "POST"]),
        Route("/api/keys/{key_id:int}", api, methods=["PATCH", "DELETE"]),
    ])
