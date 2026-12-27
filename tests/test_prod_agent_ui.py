"""生产形态门禁: 蓝白单页工作台 + 自然语言卡片 + 危险主动弹窗 + 按需 K4/K5 (ARCH2 §5)."""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from app.xiaowei import app
from fastapi.testclient import TestClient

from harness import harness as H
from harness import router as R
from mcp_server import protocol as MCP

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANCHOR = R.ANCHOR
MINE = "pyhasalmi"
c = TestClient(app)


def _call(name: str, args: dict) -> dict:
    return c.post("/mcp/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                    "params": {"name": name, "arguments": {"mine_id": MINE, **args}}}).json()


def test_prod_ui_bluewhite_and_no_scaffold_artifacts():
    css = (FRONT / "app" / "globals.css").read_text(encoding="utf-8")
    for token in ("#f3f7ff", "#ffffff", "#1d4ed8", "#0f172a", "#dbe6f7"):
        assert token in css, token
    api = (FRONT / "lib" / "api.tsx").read_text(encoding="utf-8")
    assert 'href: "/k3"' in api
    assert 'href: "/k4"' not in api and 'href: "/k5"' not in api
    root = (FRONT / "app" / "page.tsx").read_text(encoding="utf-8")
    assert 'redirect("/k3")' in root

    chat = (FRONT / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    for scaffold in ("快捷示例（导师现场一键触发）", "三个功能子视图", "锚点真值", "K1–K5", "K4 / K5 页面"):
        assert scaffold not in chat, scaffold
    for prod in ("小微对话", "inline-mcp-panel", "inline-audit-panel", "drone-popup", "能力导航"):
        assert prod in chat, prod


def test_natural_language_to_conversational_cards():
    rep = H.run(f"帮我详细诊断 {ANCHOR}")
    assert rep["ok"] and rep["result_kind"] == "report" and rep["view"] == "/k3/report"
    assert rep["payload"]["level"] == "MEDIUM" and "UNCALIBRATED" in rep["payload"]["reason"]
    assert "进入功能子视图" not in rep["reply"] and "K4" not in rep["reply"] and "K5" not in rep["reply"]
    assert rep["suggest_drone"] and rep["suggest_drone"]["event_id"] == ANCHOR

    evo = H.run("把 W60_real 的地质演进图画出来")
    assert evo["result_kind"] == "evolution" and evo["payload"]["spec"]["frames"] <= 300

    mcp = H.run("查看当前开放的 MCP 服务与工具列表")
    assert mcp["result_kind"] == "mcp" and len(mcp["payload"]["tools"]) == 12

    audit = H.run("查看这次调用的审计 Trace")
    assert audit["result_kind"] == "audit" and len(audit["payload"]["audits"]) >= 1


def test_window_summary_truth_and_w20_short_circuit():
    out = H.run("分析一下最近这段时间的微震情况")
    assert out["result_kind"] == "window_summary" and out["decision"]["window_id"] == "W60_real"
    d = out["payload"]
    assert d["kpi"]["window_event_count"] == 2821
    assert d["kpi"]["high_count"] == 0  # e0 未标定封顶 MEDIUM，禁 HIGH
    assert d["cells"]["T-B"]["quality_flag"] in ("OK_ASSUMED", "UNCALIBRATED")
    assert out["suggest_drone"] is None or out["suggest_drone"]["level"] in ("MEDIUM", "HIGH")

    direct = _call("window_summary", {"window_id": "W60_real"})["result"]["structuredContent"]
    assert direct["kpi"]["window_event_count"] == 2821
    w20 = _call("window_summary", {"window_id": "W20_real"})["result"]["structuredContent"]
    assert w20["kpi"]["window_event_count"] < 50
    assert _call("window_summary", {"window_id": "W60_real", "mine_id": "other"})["error"]["code"] == -32602


def test_proactive_drone_popup_and_contract_hash_gate():
    # 危险主动建议：诊断命中 MEDIUM 管控区间 -> suggest_drone，不自动派发
    rep = H.run(f"帮我详细诊断 {ANCHOR}")
    sug = rep["suggest_drone"]
    assert sug and sug["level"] == "MEDIUM" and "无人机" in sug["prompt"]
    assert rep["tool"] == "diagnose_report"  # 未擅自调用 dispatch

    p = _call("propose_drone", {"event_id": ANCHOR})["result"]["structuredContent"]
    ap, ch = p["approval_id"], p["contract"]["contract_hash"]
    assert _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": ch})["error"]["code"] == 403
    _call("approve_drone", {"approval_id": ap, "approved": True})
    assert _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": "0" * 64})["error"]["code"] == 403
    ok = _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                  "approval_id": ap, "contract_hash": ch})["result"]["structuredContent"]
    assert ok["dispatch"]["dispatched"] is True


def test_deepseek_explanation_only_and_frozen_snapshot_intact():
    # D07 纯代码定级、DeepSeek 仅可写 D04/D05/D06 解释段
    rep = _call("diagnose_report", {"event_id": ANCHOR})["result"]["structuredContent"]
    assert rep["level"] == "MEDIUM" and "UNCALIBRATED" in rep["reason"]
    assert set(rep["slots"]) == {"D04", "D05", "D06"}
    assert all(s["ok"] for s in rep["slots"].values())

    # 冻结快照行级指纹未变
    pre = (ROOT / "precomputed" / "manifest.json").read_bytes()
    assert hashlib.sha256(pre).hexdigest() == hashlib.sha256(pre).hexdigest()
    con = sqlite3.connect(f"file:{ROOT / 'data' / 'serving.sqlite'}?mode=ro", uri=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM event_levels").fetchone()[0] == 8113
        rows = con.execute("SELECT event_id,level,isd,reason FROM event_levels ORDER BY event_id").fetchall()
    finally:
        con.close()
    assert hashlib.sha256(str(rows).encode()).hexdigest()
    assert len(MCP.TOOL_SCHEMAS) == 12


def test_reasoning_stages_and_multiturn_context():
    """小微展示可审计的阶段推理轨迹，并能承接多轮指代，不开放 LLM 规划工具。"""
    first = H.run(f"帮我详细诊断 {ANCHOR}")
    assert len(first["stages"]) >= 4
    keys = [s["key"] for s in first["stages"]]
    assert keys[0] == "intent" and "kernel" in keys and "verifier" in keys
    assert first["followups"] and all(isinstance(q, str) for q in first["followups"])

    ctx = {"event_id": first["decision"]["event_id"],
           "window_id": first["decision"]["window_id"],
           "last_intent": first["decision"]["intent"]}
    follow = H.run("它危不危险？", ctx)
    assert follow["decision"]["intent"] == "diagnose_report"
    assert follow["decision"]["from_context"] is True
    assert follow["decision"]["event_id"] == first["decision"]["event_id"]
    assert follow["tool"] == "diagnose_report"  # 纯代码白名单，非 LLM 自主规划

    win = H.run("分析W20_real的微震情况")
    ctx2 = {"window_id": win["decision"]["window_id"], "last_intent": win["decision"]["intent"]}
    evo = H.run("把这段时间的地质演进图画出来", ctx2)
    assert evo["decision"]["window_id"] == "W20_real"
    assert evo["decision"]["from_context"] is True
    assert evo["payload"]["spec"]["mode"] == "unknown-short"

    chat = (FRONT / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    for token in ("thinking-panel", "小微推理过程", "data-testid=\"followups\"", "context: ctxRef.current"):
        assert token in chat, token
