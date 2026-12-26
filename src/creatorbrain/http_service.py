"""分发 Web、健康检查与 MCP 请求，每次 MCP 调用单独绑定授权范围。"""
import sqlite3

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .db.access import Access
from .db.index import catalog
from .web.routes import build_web
from .tools import case_groups


def protect(app, access: Access):
    web = build_web(access)

    async def serve(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        if scope["path"] == "/health" and scope["method"] == "GET":
            try:
                await run_in_threadpool(access.ready)
                with catalog() as (db, _):
                    if db.execute("SELECT code FROM docs WHERE state='在用' LIMIT 1").fetchone() is None:
                        raise ValueError("没有在用篇目")
                response = JSONResponse({"status": "ok"})
            except (OSError, ValueError, sqlite3.Error):
                response = JSONResponse({"status": "unavailable"}, status_code=503)
            return await response(scope, receive, send)

        if scope["path"] != "/mcp":
            return await web(scope, receive, send)
        headers = Headers(scope=scope)
        # 此端点供直接连接的 MCP 客户端使用，不允许浏览器跨站调用。
        if "origin" in headers:
            return await JSONResponse({"error": "forbidden"}, 403)(scope, receive, send)
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer" and token and token.isascii():
            try:
                groups = await run_in_threadpool(access.authenticate, token)
            except sqlite3.Error:
                return await JSONResponse({"error": "unavailable"}, 503)(scope, receive, send)
            if groups is not None:
                marker = case_groups.set(groups)
                try:
                    return await app(scope, receive, send)
                finally:
                    case_groups.reset(marker)
        response = JSONResponse({"error": "unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"})
        return await response(scope, receive, send)

    return serve
