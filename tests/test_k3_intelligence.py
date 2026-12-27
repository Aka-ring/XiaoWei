"""K3 智能体门禁: 任意事件/自然日查询 + 矿山与能力讲解 + DeepSeek 受约束研判 + 红线不变。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from harness import harness as H
from harness import reasoner as RR
from harness import router as R
from mcp_server import protocol as MCP
from knowledge.mine_brief import mine_knowledge

ROOT = Path(__file__).resolve().parents[1]
MINE = "pyhasalmi"
ANCHOR = R.ANCHOR


def _call(name: str, args: dict) -> dict:
    return MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": {"mine_id": MINE, **args}}})


def test_router_natural_day_event_and_knowledge_intents():
    assert R.route("2010-10-01 的情况怎么样")["intent"] == "day_summary"
    d = R.route("2010-10-01 的情况怎么样")
    assert d["date"] == "2010-10-01" and d["event_id"] is None
    assert R.route("10月1日发生了什么")["date"] == "2010-10-01"
    assert R.route("你好，今天天气怎么样")["intent"] == "fallback_chat"

    e = R.route("帮我查 00500 事件")
    assert e["intent"] == "diagnose_report"
    assert e["event_id"] == "PYHASALMI_catalog_7059_seismic_events_00500"
    assert R.route("04007")["event_id"] == "PYHASALMI_catalog_7059_seismic_events_04007"
    assert R.route("PYHASALMI_blasts_catalog_00003")["event_id"] == "PYHASALMI_blasts_catalog_00003"

    assert R.route("介绍一下矿山")["topic"] == "mine"
    assert R.route("介绍功能")["topic"] == "capability"
    assert R.route("你能做什么")["intent"] == "mine_knowledge"


def test_day_summary_and_mine_knowledge_tools_truth():
    day = _call("day_summary", {"date": "2010-10-01"})["result"]["structuredContent"]
    assert day["event_count"] == 50 and day["blast_count"] == 3 and day["natural_count"] == 47
    assert day["levels"] == {"MEDIUM": 49, "LOW": 1}
    assert len(day["hourly"]) == 24 and len(day["events"]) == 50
    assert "D07" in day["note"]

    bad = _call("day_summary", {"date": "2099-01-01"})
    assert bad["error"]["code"] == -32602

    kb = _call("mine_knowledge", {"topic": "mine"})["result"]["structuredContent"]
    assert kb["facts"]["event_total"] == 8113 and kb["facts"]["drillholes"] == 99
    assert kb["manifest_ok"] is True and kb["doc_ids"]
    assert _call("mine_knowledge", {"topic": "x", "mine_id": "other"})["error"]["code"] == -32602


def test_k3_grounded_reasoning_and_verifier():
    facts = mine_knowledge("mine")
    assert RR._verify_grounded("事件总量 8113 条。", facts)[0] is True
    assert RR._verify_grounded("事件总量 99999 条。", facts)[0] is False
    assert RR._verify_grounded("", facts)[0] is False


def test_harness_day_knowledge_and_open_event_chain():
    day = H.run("2010-10-01 的情况怎么样")
    assert day["ok"] and day["result_kind"] == "day_summary"
    assert day["payload"]["event_count"] == 50
    assert "50" in day["reply"] and any(s["key"] == "reason" for s in day["stages"])

    kb = H.run("介绍一下矿山")
    assert kb["ok"] and kb["result_kind"] == "mine_knowledge"
    assert "8113" in kb["reply"] and "D07" in kb["reply"]
    assert any(s["key"] == "reason" and "deepseek-chat" in s["detail"] for s in kb["stages"])

    cap = H.run("介绍功能")
    assert cap["ok"] and cap["decision"]["topic"] == "capability"
    assert "微震" in cap["reply"] or "小微" in cap["reply"]

    # 非预计算事件真链现算，不误命中 00001 缓存
    ev = H.run("帮我诊断 00500 事件")
    assert ev["ok"] and ev["decision"]["event_id"].endswith("00500")
    assert ev["payload"]["cached"] is False and ev["payload"]["level"] in ("LOW", "MEDIUM", "HIGH", "UNKNOWN")
    assert any(s["key"] == "reason" for s in ev["stages"])

    # 红线：等级仍来自 D07，HIGH 在 e0 未标定情况下绝不出现
    assert ev["payload"]["level"] != "HIGH"


def test_frontend_declarative_cards_wired():
    chat = (ROOT / "frontend" / "app" / "k3" / "Chat.tsx").read_text(encoding="utf-8")
    for token in ("day-summary-card", "mine-knowledge-card", "case \"day_summary\"",
                  "case \"mine_knowledge\"", "查询某一天情况", "矿山背景与能力"):
        assert token in chat, token
