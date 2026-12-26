"""本地与 NAS 共享唯一的工具清单和参数定义。"""
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import tools


def create_server(host="127.0.0.1"):
    server = FastMCP(
        "platform-rules", host=host, stateless_http=True, json_response=True,
        streamable_http_path="/mcp", log_level="ERROR",
        instructions="只查已入库内容，不联网。用 search_handbook 定位，read_section 带 version 读依据。"
                     "按平台和环节核对时用 get_platform_rules。find_similar_cases 仅提供个案。"
                     "无结果请说明缺口。分析和是否另行调研由本机 Codex 负责。")
    hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    for fn in (tools.search_handbook, tools.read_section, tools.find_similar_cases,
               tools.get_platform_rules, tools.get_knowledge_overview, tools.get_knowledge_version):
        server.add_tool(fn, annotations=hints)
    return server
