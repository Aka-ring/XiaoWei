"""小微 MCP SSE + HTTP 桥接 (ARCH2 §4.1): 云端同源 /mcp/sse 与 /mcp/messages.

FastAPI 直接用 StreamingResponse 实现 SSE (无需额外依赖), 消息端点接收
JSON-RPC 2.0 请求并回 202 + 向该会话 SSE 通道推送响应.
同时提供 /mcp/rpc 同步 POST 端点供 K4 演示页与 CI 实调.
"""
from __future__ import annotations

import asyncio
import json
import uuid

import anyio
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from mcp_server import protocol as MCP

router = APIRouter(prefix="/mcp", tags=["mcp"])
_SESSIONS: dict[str, asyncio.Queue] = {}


@router.get("/health")
def mcp_health():
    return {"ok": True, "server": MCP.SERVER_INFO,
            "tools": len(MCP.TOOL_SCHEMAS), "resources": len(MCP.RESOURCES)}


@router.get("/sse")
async def sse(authorization: str | None = Header(default=None),
              x_mcp_api_key: str | None = Header(default=None)):
    headers = {"x-mcp-api-key": x_mcp_api_key or ""}
    if not MCP.check_api_key(headers):
        raise HTTPException(401, "invalid MCP_API_KEY")
    sid = uuid.uuid4().hex[:12]
    q: asyncio.Queue = asyncio.Queue()
    _SESSIONS[sid] = q

    async def gen():
        try:
            yield f"event: endpoint\ndata: /mcp/messages?session_id={sid}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=25.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"event: message\ndata: {json.dumps(msg, ensure_ascii=False, default=str)}\n\n"
        finally:
            _SESSIONS.pop(sid, None)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/messages")
async def messages(request: Request, session_id: str,
                   x_mcp_api_key: str | None = Header(default=None)):
    if not MCP.check_api_key({"x-mcp-api-key": x_mcp_api_key or ""}):
        raise HTTPException(401, "invalid MCP_API_KEY")
    q = _SESSIONS.get(session_id)
    if q is None:
        raise HTTPException(404, "unknown MCP SSE session")
    body = await request.json()
    resp = await anyio.to_thread.run_sync(MCP.handle, body)
    await q.put(resp)
    return {"accepted": True, "id": body.get("id") if isinstance(body, dict) else None}


@router.post("/rpc")
async def rpc(request: Request, x_mcp_api_key: str | None = Header(default=None)):
    """同步 JSON-RPC 2.0 端点 (K4 页面实调与 CI 测试), 卸载到线程池避免阻塞事件循环。"""
    if not MCP.check_api_key({"x-mcp-api-key": x_mcp_api_key or ""}):
        raise HTTPException(401, "invalid MCP_API_KEY")
    body = await request.json()
    return await anyio.to_thread.run_sync(MCP.handle, body)
