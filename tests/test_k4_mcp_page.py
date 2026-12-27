"""M6 门禁: K4 MCP 服务演示页 + 协议实调与错误码 (ARCH2 §5.2)."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.xiaowei import app
from mcp_server import protocol as MCP

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
MINE = "pyhasalmi"
c = TestClient(app)


def _rpc(method: str, params: dict | None = None) -> dict:
    r = c.post("/mcp/rpc", json={"jsonrpc": "2.0", "id": 42, "method": method,
                                 "params": params or {}})
    assert r.status_code == 200
    return r.json()


def _call(name: str, args: dict) -> dict:
    return _rpc("tools/call", {"name": name, "arguments": args})


def test_k4_tools_list_and_resources_displayed():
    tools = _rpc("tools/list")["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"diagnose_report", "dispatch_drone", "generate_3d_evolution",
            "get_solution", "rag_search", "get_audit_trace"} <= names
    assert len(_rpc("resources/list")["result"]["resources"]) == 3
    src = (FRONT / "app" / "k4" / "K4Console.tsx").read_text(encoding="utf-8")
    for token in ("tools/list", "tools/call", "resources/list", "mcp-tool-list",
                  "mcp-request", "mcp-response", "POST /mcp/rpc"):
        assert token in src, token


def test_k4_three_live_calls_and_audit_persisted():
    rep = _call("diagnose_report", {"event_id": ANCHOR, "mine_id": MINE})
    assert "error" not in rep
    d = rep["result"]["structuredContent"]
    assert d["level"] == "MEDIUM" and d["audit_id"].startswith("AUD-")

    evo = _call("generate_3d_evolution", {"window_id": "W60_real", "mine_id": MINE})
    assert "error" not in evo and evo["result"]["structuredContent"]["spec"]["frames"] <= 300

    prop = _call("propose_drone", {"event_id": ANCHOR, "mine_id": MINE})["result"]["structuredContent"]
    _call("approve_drone", {"approval_id": prop["approval_id"], "approved": True, "mine_id": MINE})
    disp = _call("dispatch_drone", {"event_id": ANCHOR, "level": prop["level"],
                                    "approval_id": prop["approval_id"],
                                    "contract_hash": prop["contract"]["contract_hash"],
                                    "mine_id": MINE})
    assert "error" not in disp and disp["result"]["structuredContent"]["dispatch"]["dispatched"]

    trace = _call("get_audit_trace", {"event_id": ANCHOR, "mine_id": MINE})["result"]["structuredContent"]
    assert any(t["approval_id"] == prop["approval_id"] for t in trace["tasks"])


def test_k4_error_demos_return_real_jsonrpc_errors():
    no_mine = _call("rag_search", {"query": "blast"})
    assert no_mine["error"]["code"] == -32602
    unapproved = _call("dispatch_drone", {"event_id": ANCHOR, "level": "MEDIUM",
                                          "approval_id": "APR-NOPE",
                                          "contract_hash": "0" * 64, "mine_id": MINE})
    assert unapproved["error"]["code"] == 403
    tampered = _call("dispatch_drone", {"event_id": ANCHOR, "level": "MEDIUM",
                                        "approval_id": "APR-NOPE",
                                        "contract_hash": "f" * 64, "mine_id": MINE})
    assert tampered["error"]["code"] == 403
    short = _call("generate_3d_evolution", {"window_id": "W20_real", "mine_id": MINE})
    assert short["result"]["structuredContent"]["spec"]["mode"] == "unknown-short"
    src = (FRONT / "app" / "k4" / "K4Console.tsx").read_text(encoding="utf-8")
    for token in ("缺 mine_id", "未审批 dispatch", "篡改 contract_hash", "W20 3D 短路"):
        assert token in src, token


def test_k4_sse_transport_and_auth():
    # 直接驱动异步 SSE 生成器, 避免 TestClient 流式连接关闭提前清理 session
    import asyncio
    from mcp_server import sse as S

    async def _exercise():
        resp = await S.sse(x_mcp_api_key=None, authorization=None)
        body = resp.body_iterator
        first = await anext(body)
        assert "event: endpoint" in first and "session_id=" in first
        sid = first.split("session_id=")[1].splitlines()[0].strip()
        # 在同一事件循环中调用 messages, 再读取推送的 message 事件
        class _Req:
            async def json(self):
                return {"jsonrpc": "2.0", "id": 9, "method": "tools/list"}

        msg_resp = await S.messages(_Req(), sid, x_mcp_api_key=None)
        pushed = await anext(body)
        await body.aclose()
        return msg_resp, pushed

    msg_resp, pushed = asyncio.run(_exercise())
    assert msg_resp == {"accepted": True, "id": 9}
    assert "event: message" in pushed and "tools" in pushed
