"""小微意图路由器 (ARCH2 §3.3): 纯代码 NLU, 意图 -> MCP 工具白名单 -> K3 子视图。

不让 LLM 自主规划工具; 未命中/低置信度 -> fallback_chat (澄清, 不调工具).
"""
from __future__ import annotations

import re

MINE_ID = "pyhasalmi"
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"

EVENT_RE = re.compile(r"(PYHASALMI_[A-Za-z0-9_]+|(?<!\w)\d{5}(?!\w))")
WINDOW_RE = re.compile(r"\b(W\d+_(?:real|synthetic))\b", re.IGNORECASE)

# 顺序 = 优先级; 每条意图绑定唯一 MCP 工具与 K3 子视图
INTENTS: list[dict] = [
    {"intent": "dispatch_drone", "tool": "dispatch_drone", "view": "/k3/drone",
     "zh": ("派", "无人机", "巡检", "飞行", "审批"), "en": ("drone", "dispatch", "uav")},
    {"intent": "generate_3d_evolution", "tool": "generate_3d_evolution", "view": "/k3/evolution",
     "zh": ("三维", "演进", "演化", "动画", "趋势图", "散点", "3d"), "en": ("3d", "evolution", "evolve", "animate")},
    {"intent": "diagnose_report", "tool": "diagnose_report", "view": "/k3/report",
     "zh": ("诊断", "报告", "研判", "分析", "解释", "等级", "为什么", "详细"),
     "en": ("diagnose", "report", "explain", "analysis", "level")},
    {"intent": "get_solution", "tool": "get_solution", "view": "/k3/report",
     "zh": ("解算表", "公式", "数值", "参数", "查一下"), "en": ("solution", "formula", "value", "cell")},
    {"intent": "get_audit_trace", "tool": "get_audit_trace", "view": "/k5",
     "zh": ("审计", "trace", "追踪", "调用链", "verifier", "日志"),
     "en": ("audit", "trace", "span", "log")},
    {"intent": "rag_search", "tool": "rag_search", "view": "/k3/report",
     "zh": ("知识库", "文献", "资料", "检索", "岩性", "支护", "爆破"),
     "en": ("knowledge", "literature", "search", "lithology", "support")},
]


def _score(text: str, entry: dict) -> int:
    low = text.lower()
    return sum(1 for kw in entry["zh"] if kw in text) + sum(1 for kw in entry["en"] if kw in low)


def route(text: str) -> dict:
    """返回 {intent, tool, view, mine_id, event_id, window_id, confidence, matched}."""
    raw = (text or "").strip()
    m_ev = EVENT_RE.search(raw)
    event_id = m_ev.group(1) if m_ev else None
    if event_id and not event_id.startswith("PYHASALMI_"):
        event_id = f"PYHASALMI_catalog_7059_seismic_events_{int(event_id):05d}"
    m_win = WINDOW_RE.search(raw)
    window_id = m_win.group(1) if m_win else None

    best = None
    for entry in INTENTS:
        s = _score(raw, entry)
        if s > 0:
            if best is None or s > best[0]:
                best = (s, entry)
    if best is None:
        return {"intent": "fallback_chat", "tool": None, "view": "/k3",
                "mine_id": MINE_ID, "event_id": event_id, "window_id": window_id,
                "confidence": 0.0, "matched": []}

    score, entry = best
    # 事件 ID / 窗口 ID 与意图冲突校验: 3D 必须带 window, 否则默认 W60_real
    if entry["intent"] == "generate_3d_evolution" and not window_id:
        window_id = "W60_real"
    if entry["intent"] == "diagnose_report" and not event_id:
        event_id = ANCHOR
    if entry["intent"] == "dispatch_drone" and not event_id:
        event_id = ANCHOR
    return {
        "intent": entry["intent"], "tool": entry["tool"], "view": entry["view"],
        "mine_id": MINE_ID, "event_id": event_id, "window_id": window_id,
        "confidence": min(1.0, 0.5 + 0.25 * score), "matched": list(entry["zh"] + entry["en"]),
    }


INTENT_COVERAGE = {e["intent"] for e in INTENTS} | {"fallback_chat"}
TOOL_WHITELIST = {e["tool"] for e in INTENTS}
