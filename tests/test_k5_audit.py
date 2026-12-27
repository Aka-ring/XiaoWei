"""M4 门禁: K5 审计页契约 (LangSmith 式 Trace 时间线 + Span + 指标, ARCH2 §5.3)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.xiaowei import app
from harness import traces as T
from mcp_server import protocol as MCP

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"


def test_k5_trace_timeline_links_audit_traces_contract_and_actions():
    # 通过真实 MCP 走一次 小微路由 + propose + approve + dispatch, 验证四表串通
    anchor = "PYHASALMI_catalog_7059_seismic_events_00001"
    route = MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "harness_route",
                                   "arguments": {"text": f"帮我详细诊断 {anchor}", "mine_id": "pyhasalmi"}}})
    route_audit = route["result"]["structuredContent"]["audit_id"]
    prop = MCP.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": "propose_drone",
                                  "arguments": {"event_id": anchor, "mine_id": "pyhasalmi"}}})["result"]["structuredContent"]
    ap, ch, audit_id = prop["approval_id"], prop["contract"]["contract_hash"], prop["audit_id"]
    MCP.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "approve_drone",
                           "arguments": {"approval_id": ap, "approved": True, "mine_id": "pyhasalmi"}}})
    MCP.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "dispatch_drone",
                           "arguments": {"event_id": anchor, "level": prop["level"],
                                         "approval_id": ap, "contract_hash": ch,
                                         "mine_id": "pyhasalmi"}}})

    # 通过 event_id 查可覆盖所有关联审计的 HITL 任务与动作日志
    trace = T.read_trace(event_id=anchor, mine_id="pyhasalmi")
    assert any(a["audit_id"] == audit_id for a in trace["audits"])
    slots = {s["slot"] for s in trace["traces"]}
    assert "K3.Contract" in slots
    assert any(t["approval_id"] == ap and t["contract_hash"] == ch for t in trace["tasks"])
    assert any(a["approval_id"] == ap and a["contract_hash"] == ch for a in trace["actions"])

    dispatch_audit = next(a["audit_id"] for a in trace["actions"] if a["contract_hash"] == ch)
    dispatch_trace = T.read_trace(audit_id=dispatch_audit, mine_id="pyhasalmi")
    assert "K3.Dispatch" in {s["slot"] for s in dispatch_trace["traces"]}

    route_tr = T.read_trace(audit_id=route_audit, mine_id="pyhasalmi")
    assert {"Xiaowei.Route", "MCP.ToolCall", "Xiaowei.Reply"} <= {s["slot"] for s in route_tr["traces"]}


def test_k5_metrics_match_four_audit_tables_and_thresholds_readonly():
    c = TestClient(app)
    r = c.post("/mcp/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "get_audit_trace",
                                            "arguments": {"event_id": "PYHASALMI_catalog_7059_seismic_events_00001",
                                                          "mine_id": "pyhasalmi"}}})
    assert r.status_code == 200
    d = r.json()["result"]["structuredContent"]
    assert len(d["audits"]) >= 1 and len(d["traces"]) >= 3
    assert {"audits", "traces", "tasks", "actions"} <= set(d)
    # 页面源码核验: 只读指标、四段式 COT 字段、无阈值编辑入口
    src = (FRONT / "app" / "k5" / "Audit.tsx").read_text(encoding="utf-8")
    for token in ("Trace 时间线", "Span 详情", "Verifier 通过率", "LLM 降级 Span",
                  "红线违例（只读阈值）", "prompt_version", "contract_hash", "agent_action_log"):
        assert token in src, token
    assert "edit" not in src.lower() and "update" not in src.lower()


def test_k5_only_three_top_level_pages_in_navigation():
    nav = (FRONT / "lib" / "api.tsx").read_text(encoding="utf-8")
    assert 'href: "/k3"' in nav
    assert 'href: "/k4"' not in nav and 'href: "/k5"' not in nav
    assert 'href: "/k0"' not in nav and 'href: "/k1"' not in nav and 'href: "/k2"' not in nav
    chat = (FRONT / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    assert "inline-audit-panel" in chat and "inline-mcp-panel" in chat
    routes = sorted(str(p.relative_to(FRONT / "app")) for p in (FRONT / "app").rglob("page.tsx"))
    assert set(routes) == {"k3/page.tsx", "k3/drone/page.tsx", "k3/evolution/page.tsx",
                           "k3/report/page.tsx", "k4/page.tsx", "k5/page.tsx", "page.tsx"}
