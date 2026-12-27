"""M5 门禁: K3 小微交互页 + 三功能子视图 (ARCH2 §5.1)."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.xiaowei import app
from harness import harness as H
from mcp_server import protocol as MCP

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"


def _tool(name: str, args: dict) -> dict:
    return MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}})


def test_natural_language_routes_to_three_views():
    cases = [
        (f"帮我详细诊断 {ANCHOR}", "/k3/report", "diagnose_report"),
        (f"{ANCHOR} 要不要派发无人机？", "/k3/drone", "propose_drone"),
        ("把 W60_real 的地质三维演进图画出来", "/k3/evolution", "generate_3d_evolution"),
    ]
    for text, view, tool in cases:
        out = H.run(text)
        assert out["ok"] is True, (text, out)
        assert out["view"] == view and out["tool"] == tool
        assert out["decision"]["mine_id"] == "pyhasalmi"
        assert out["audit_id"].startswith("AUD-")
        assert out["reply"]


def test_k3_report_level_equals_d07_and_slots_verified():
    rep = _tool("diagnose_report", {"event_id": ANCHOR, "mine_id": "pyhasalmi"})
    d = rep["result"]["structuredContent"]
    assert d["level"] == "MEDIUM"
    assert d["d01_d08"]["D07"].startswith("MEDIUM:")
    assert all(s["ok"] and s["verifier"] == "verifier pass" for s in d["slots"].values())
    assert "一、地质背景" in d["report_zh"] and "四、等级结论" in d["report_zh"]
    src = (FRONT / "app" / "k3" / "report" / "Report.tsx").read_text(encoding="utf-8")
    assert "D01–D08 八步灯" in src and "三槽四段式 COT" in src


def test_k3_drone_hitl_gate_and_tamper_rejection():
    p = _tool("propose_drone", {"event_id": ANCHOR, "mine_id": "pyhasalmi"})["result"]["structuredContent"]
    assert p["action"] == "inspect_high"  # MEDIUM+UNCALIBRATED 视同 HIGH
    ap, ch = p["approval_id"], p["contract"]["contract_hash"]
    assert _tool("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": ch,
                                    "mine_id": "pyhasalmi"})["error"]["code"] == 403
    _tool("approve_drone", {"approval_id": ap, "approved": True, "mine_id": "pyhasalmi"})
    assert _tool("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": "deadbeef",
                                    "mine_id": "pyhasalmi"})["error"]["code"] == 403
    ok = _tool("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                  "approval_id": ap, "contract_hash": ch,
                                  "mine_id": "pyhasalmi"})
    assert ok["result"]["structuredContent"]["dispatch"]["dispatched"] is True
    src = (FRONT / "app" / "k3" / "drone" / "Drone.tsx").read_text(encoding="utf-8")
    assert "HITL 人工二次审批" in src and "篡改 hash 被拒" in src


def test_k3_evolution_frames_cap_and_w20_short_circuit():
    w60 = _tool("generate_3d_evolution", {"window_id": "W60_real", "mine_id": "pyhasalmi"})["result"]["structuredContent"]
    assert w60["ok"] is True and 0 < w60["spec"]["frames"] <= 300
    w20 = _tool("generate_3d_evolution", {"window_id": "W20_real", "mine_id": "pyhasalmi"})["result"]["structuredContent"]
    assert w20["spec"]["mode"] == "unknown-short" and w20["spec"]["frames"] == 0
    assert w60["points"][w60["spec"]["ids"][0]]["time"]
    assert "is_blast" in w60["points"][w60["spec"]["ids"][0]]
    src = (FRONT / "app" / "k3" / "evolution" / "Evolution.tsx").read_text(encoding="utf-8")
    shared = (FRONT / "lib" / "evolution.tsx").read_text(encoding="utf-8")
    chat = (FRONT / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    assert "N &lt; 50" in shared and "scatter3D" in shared and "echarts-gl" in shared
    assert "EvolutionView" in src and "EvolutionView" in chat


def test_k3_bff_via_fastapi_and_component_wiring():
    c = TestClient(app)
    r = c.post("/mcp/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "harness_route",
                                            "arguments": {"text": f"帮我详细诊断 {ANCHOR}",
                                                          "mine_id": "pyhasalmi"}}})
    assert r.status_code == 200
    sc = r.json()["result"]["structuredContent"]
    assert sc["view"] == "/k3/report" and sc["ok"] is True

    chat = (FRONT / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    for token in ("chat-input", "chat-send", "data-testid=\"capability-list\"",
                  '"诊断任意事件"', '"无人机复核"', '"地质演进视图"', "harness_route"):
        assert token in chat, token
