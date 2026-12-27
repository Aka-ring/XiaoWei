"""M3 门禁: 小微 Harness + 真实 MCP 协议 (stdio / JSON-RPC 2.0) (ARCH2 §3.3 / §4)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness import harness as H
from harness import router as R
from harness import traces as T
from mcp_server import protocol as MCP

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = R.ANCHOR
MINE = "pyhasalmi"


def _call(name: str, args: dict) -> dict:
    return MCP.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                       "params": {"name": name, "arguments": args}})


def test_router_full_intent_coverage_and_whitelist():
    samples = {
        "diagnose_report": f"帮我详细诊断 {ANCHOR}",
        "dispatch_drone": "这个事件要不要派发无人机？",
        "generate_3d_evolution": "把 W60_real 的地质三维演进图画出来",
        "get_solution": f"查一下 {ANCHOR} 的解算表公式",
        "rag_search": "检索知识库中的支护资料",
        "get_audit_trace": "查看这次调用的审计 Trace",
    }
    for expected, text in samples.items():
        d = R.route(text)
        assert d["intent"] == expected, text
        assert d["tool"] in R.TOOL_WHITELIST
        assert d["mine_id"] == MINE
        assert d["confidence"] >= 0.75
    assert R.route("你好，今天天气怎么样")["intent"] == "fallback_chat"
    assert R.INTENT_COVERAGE == set(samples) | {"fallback_chat", "window_summary", "mcp_info", "day_summary", "mine_knowledge"}
    assert R.route("分析一下最近这段时间的微震情况")["intent"] == "window_summary"
    assert R.route("查看 MCP 工具列表")["intent"] == "mcp_info"


def test_mcp_initialize_list_and_resources():
    init = MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "xiaowei-mcp"
    assert init["result"]["protocolVersion"] == "2025-03-26"

    tools = MCP.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"diagnose_report", "dispatch_drone", "generate_3d_evolution",
            "get_solution", "rag_search", "get_audit_trace"} <= names
    for t in tools:
        assert "mine_id" in t["inputSchema"]["required"]

    res = MCP.handle({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})["result"]["resources"]
    assert len(res) == 3
    read = MCP.handle({"jsonrpc": "2.0", "id": 4, "method": "resources/read",
                       "params": {"uri": "mcp://pyhasalmi/config/thresholds"}})
    assert "rule_version" in read["result"]["contents"][0]["text"]


def test_mcp_tools_call_three_core_functions_real():
    rep = _call("diagnose_report", {"event_id": ANCHOR, "mine_id": MINE})
    assert "error" not in rep, rep
    d = rep["result"]["structuredContent"]
    assert d["level"] == "MEDIUM" and "UNCALIBRATED" in d["reason"]
    assert set(d["slots"]) == {"D04", "D05", "D06"}
    assert all(s["ok"] for s in d["slots"].values())

    sol = _call("get_solution", {"event_id": ANCHOR, "mine_id": MINE})["result"]["structuredContent"]
    assert round(sol["buckets"]["L"]["L-SD"]["value"], 2) == 89.51
    assert sol["buckets"]["L"]["L-SD"]["quality_flag"] == "UNCALIBRATED"

    evo = _call("generate_3d_evolution", {"window_id": "W60_real", "mine_id": MINE})
    assert "error" not in evo, evo
    e = evo["result"]["structuredContent"]
    assert e["ok"] is True and e["spec"]["frames"] <= 300
    short = _call("generate_3d_evolution", {"window_id": "W20_real", "mine_id": MINE})
    assert "error" not in short
    assert short["result"]["structuredContent"]["spec"]["mode"] == "unknown-short"


def test_mcp_mine_id_gate_and_hitl_contract_hash_gate():
    bad = _call("rag_search", {"query": "blast", "mine_id": "other"})
    assert bad["error"]["code"] == -32602
    no_mine = _call("diagnose_report", {"event_id": ANCHOR})
    assert no_mine["error"]["code"] == -32602

    prop = _call("propose_drone", {"event_id": ANCHOR, "mine_id": MINE})["result"]["structuredContent"]
    assert prop["action"] == "inspect_high"
    ap, ch = prop["approval_id"], prop["contract"]["contract_hash"]

    unapproved = _call("dispatch_drone", {"event_id": ANCHOR, "level": "MEDIUM",
                                          "approval_id": ap, "contract_hash": ch, "mine_id": MINE})
    assert unapproved["error"]["code"] == 403

    _call("approve_drone", {"approval_id": ap, "approved": True, "mine_id": MINE})
    tampered = _call("dispatch_drone", {"event_id": ANCHOR, "level": "MEDIUM",
                                        "approval_id": ap, "contract_hash": "0" * 64,
                                        "mine_id": MINE})
    assert tampered["error"]["code"] == 403 and "contract_hash mismatch" in tampered["error"]["message"]

    ok = _call("dispatch_drone", {"event_id": ANCHOR, "level": "MEDIUM",
                                  "approval_id": ap, "contract_hash": ch, "mine_id": MINE})
    assert "error" not in ok, ok
    assert ok["result"]["structuredContent"]["dispatch"]["dispatched"] is True

    trace = _call("get_audit_trace", {"event_id": ANCHOR, "mine_id": MINE})["result"]["structuredContent"]
    assert any(t["approval_id"] == ap for t in trace["tasks"])


def test_stdio_transport_real_subprocess():
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "rag_search", "arguments": {"query": "支护", "mine_id": MINE}}},
    ]
    payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in reqs) + "\n"
    p = subprocess.run([sys.executable, "-m", "mcp_server.stdio"],
                       cwd=ROOT, input=payload, text=True,
                       capture_output=True, timeout=30)
    assert p.returncode == 0, p.stderr
    lines = [json.loads(l) for l in p.stdout.strip().splitlines()]
    assert len(lines) == 3
    assert lines[0]["result"]["serverInfo"]["name"] == "xiaowei-mcp"
    assert len(lines[1]["result"]["tools"]) >= 6
    assert lines[2]["result"]["structuredContent"]["evidence_nonempty"] is True


def test_harness_end_to_end_and_span_write():
    out = H.run(f"帮我详细诊断 {ANCHOR}")
    assert out["ok"] is True and out["view"] == "/k3/report"
    assert out["tool"] == "diagnose_report"
    assert "MEDIUM" in out["reply"]
    trace = T.read_trace(audit_id=out["audit_id"], mine_id=MINE)
    slots = {t["slot"] for t in trace["traces"]}
    assert {"Xiaowei.Route", "MCP.ToolCall", "Xiaowei.Reply"} <= slots
