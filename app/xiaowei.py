"""小微 V4 后端路由 (ARCH2 §4, §5): 挂载 MCP SSE / RPC + 三页 BFF 契约。"""
from __future__ import annotations

from fastapi import FastAPI

from app.main import app as legacy_app
from mcp_server.sse import router as mcp_router
from mcp_server import protocol as MCP

app = FastAPI(title="小微 V4 · Pyhäsalmi 垂直智能体", version="4.0.0")

# 保留旧版 /v1/* 回归测试口径，同时挂载真实 MCP 传输
app.include_router(mcp_router)
for route in legacy_app.routes:
    if getattr(route, "path", "").startswith("/v1/"):
        app.router.routes.append(route)


@app.get("/v1/xiaowei/health")
def xiaowei_health():
    return {
        "ok": True,
        "product": "小微",
        "mine_id": "pyhasalmi",
        "pages": ["/k3", "/k4", "/k5"],
        "mcp_tools": len(MCP.TOOL_SCHEMAS),
        "protocol_version": MCP.PROTOCOL_VERSION,
    }
