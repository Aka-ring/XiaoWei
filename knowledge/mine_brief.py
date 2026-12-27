"""矿山背景与产品能力只读知识包 (供小微自然语言讲解, 每条事实附来源, 不参与定级)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from kernel2_diag.day_query import available_days
from knowledge import manifest as KB
from knowledge import rag as KRAG
from store import paths as P

ROOT = Path(__file__).resolve().parents[1]
MINE_ID = "pyhasalmi"
PROFILE = "pyhasalmi-v1"


def _facts_from_snapshot() -> dict:
    con = sqlite3.connect(f"file:{ROOT / 'data' / 'serving.sqlite'}?mode=ro", uri=True)
    try:
        total = con.execute("SELECT COUNT(*) FROM event_index WHERE mine_id=? AND profile=?",
                            (MINE_ID, PROFILE)).fetchone()[0]
        blasts = con.execute("SELECT COUNT(*) FROM event_index WHERE mine_id=? AND profile=? AND is_blast=1",
                             (MINE_ID, PROFILE)).fetchone()[0]
        t0, t1 = con.execute("SELECT MIN(time),MAX(time) FROM event_index WHERE mine_id=? AND profile=?",
                             (MINE_ID, PROFILE)).fetchone()
        levels = dict(con.execute("SELECT level,COUNT(*) FROM event_levels WHERE mine_id=? AND profile=? GROUP BY level",
                                  (MINE_ID, PROFILE)).fetchall())
    finally:
        con.close()
    geo = json.loads((ROOT / "data" / "processed" / "pyhasalmi_geology.json").read_text(encoding="utf-8"))
    rule = P.load_rule(PROFILE)
    return {
        "mine_id": MINE_ID,
        "event_total": total, "blast_count": blasts, "natural_count": total - blasts,
        "time_span": [t0[:10], t1[:10]], "available_days": len(available_days()),
        "levels": levels,
        "velocity": geo["velocity_model"],
        "drillholes": geo["drillholes"]["n_holes"],
        "lithology_intervals": geo["drillholes"]["n_intervals"],
        "blast_targets": geo["blast_targets"]["n"],
        "crs": geo["crs"], "timezone": geo["timezone"],
        "rule": {
            "rule_version": rule["rule_version"],
            "L_SD": rule["L_SD"], "T_gate": rule["T_gate"],
            "bounds": rule["bounds"],
        },
    }


CAPABILITY_FACTS = {
    "确定性内核": "K1 21 项公式（W/E/L/T 四桶）+ D01–D08 SOP，D07 纯代码定级，零 LLM 参与，未标定 e0 封顶 MEDIUM 禁 HIGH。",
    "物理机制解释": "K2 D04/D05/D06 解释槽，DeepSeek 仅可写四段式解释，数值回查 SolutionTable，verifier 不通过则降级。",
    "微震研判": "支持按单个事件、自然日、时段窗口（W60_real / W20_real）查询真值，并生成 3D 地质演进视图（frames≤300、N<50 短路）。",
    "无人机复核": "风险达 MEDIUM/HIGH 管控区间主动征询；propose→contract(bounds_digest)→HITL 人工审批→contract_hash 门控→dispatch 回执。",
    "MCP 与审计": "MCP JSON-RPC 2.0 工具与资源清单由服务端 schema 动态暴露；每一次路由、工具调用、verifier 与审批都写 audit_log / llm_traces / hitl_tasks / agent_action_log，按自然语言按需内联查看。",
    "硬约束": "mine_id=pyhasalmi 硬过滤；跨矿拒绝；无审批或 hash 不符返回 403；所有数值来自只读物化快照，不编造。",
}


def _dynamic_capabilities() -> dict:
    """能力口径动态对齐服务端 MCP.TOOL_SCHEMAS / RESOURCES, 避免写死工具数量。"""
    caps = dict(CAPABILITY_FACTS)
    try:
        from mcp_server.protocol import TOOL_SCHEMAS, RESOURCES
        tools = [t["name"] for t in TOOL_SCHEMAS]
        caps["MCP 与审计"] = (
            f"{len(tools)} 个 MCP JSON-RPC 2.0 工具（{', '.join(tools)}）+ "
            f"{len(RESOURCES)} 个资源；每一次路由、工具调用、verifier 与审批都写 "
            "audit_log / llm_traces / hitl_tasks / agent_action_log，按自然语言按需内联查看。"
        )
    except Exception:
        pass
    return caps


def mine_knowledge(topic: str = "mine") -> dict:
    """返回只读事实卡 + 可溯源 RAG 证据; 讲解语言由 DeepSeek 在此事实范围内组织。"""
    facts = _facts_from_snapshot()
    q = {
        "mine": "Pyhasalmi mine geology velocity lithology support blast seismic",
        "capability": "Pyhasalmi blast support lithology velocity event rate",
        "geology": "Pyhasalmi 1D velocity Vp Vs drillhole lithology UCS felsic",
        "safety": "D07 UNCALIBRATED blast support",
    }.get(topic, topic)
    hits = KRAG.search(q, MINE_ID, 6)
    docs = [{"doc_id": h["doc_id"], "title": h["title"], "source_ref": h.get("source_ref", "")}
            for h in hits]
    manifest = KB.verify()
    return {
        "topic": topic, "mine_id": MINE_ID,
        "facts": facts,
        "capabilities": _dynamic_capabilities(),
        "doc_ids": [d["doc_id"] for d in docs],
        "sources": docs,
        "manifest_ok": bool(manifest.get("ok")),
        "note": "事实来自只读服务层快照与知识库清单；本卡仅供自然语言讲解，不参与 D07 定级与公式选择。",
    }
