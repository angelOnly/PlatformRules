"""默认本地标准输入输出。HTTP 模式在同一端口提供网页和 MCP。"""
import argparse
import os
from pathlib import Path

from .config.settings import load_clients
from .db.access import Access
from .db.index import publish
from .mcp_registry import create_server
from .tools import case_groups


def main():
    parser = argparse.ArgumentParser(description="CreatorBrain 只读知识库 MCP")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--http", action="store_true", help="启用 NAS Streamable HTTP")
    mode.add_argument("--check", action="store_true", help="预检 NAS 授权库、快照和数据挂载后退出")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    mode.add_argument("--setup-code", action="store_true", help="在控制台生成一次性管理员初始化口令")
    mode.add_argument("--import-keys", type=Path, help="显式导入一次旧版客户端 YAML 文件")
    parser.add_argument("--snapshot", type=Path, default=Path("knowledge.sqlite3"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    if not (args.http or args.check or args.setup_code or args.import_keys):
        case_groups.set(None)
        create_server().run(transport="stdio")
        return

    access = Access(args.data_dir.resolve())
    if args.setup_code or args.import_keys:
        try:
            if args.setup_code:
                print(access.setup_code())
            else:
                clients = load_clients(args.import_keys)
                access.import_once(clients)
                print(f"已导入 {len(clients)} 个客户端。")
        except ValueError as exc:
            parser.error(str(exc))
        return

    publish(args.snapshot.resolve(), args.data_dir.resolve(), os.getenv("GIT_REVISION") or None)
    from .http_service import protect

    app = protect(create_server(args.host).streamable_http_app(), access)
    if args.check:
        from .tools import get_knowledge_version
        print(get_knowledge_version().model_dump_json())
        return
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, access_log=False, ws="none")
