"""小微意图路由器 (ARCH2 §3.3): 纯代码 NLU, 意图 -> MCP 工具白名单 -> 生产卡片。

不让 LLM 自主规划工具; 未命中/低置信度 -> fallback_chat (由 K3 受约束推理层回应, 不调工具).
"""
from __future__ import annotations

import re

MINE_ID = "pyhasalmi"
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
DEFAULT_WINDOW = "W60_real"

EVENT_RE = re.compile(r"(PYHASALMI_[A-Za-z0-9_]+|(?<![A-Za-z0-9_])\d{3,6}(?![A-Za-z0-9_]))")
WINDOW_RE = re.compile(r"\b(W\d+_(?:real|synthetic))\b", re.IGNORECASE)
RANGE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*(?:至|到|~|-|—)\s*(\d{4}-\d{2}-\d{2})")
WINDOW_LOOSE_RE = re.compile(r"(W\d{1,3}_(?:real|synthetic))", re.IGNORECASE)
DAYS_RE = re.compile(r"(?:最近|近|过去)\s*(\d{1,3})\s*天")
ISO_DAY_RE = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")
CN_YMD_RE = re.compile(r"(?<!\d)(20\d{2})年(1[0-2]|0?[1-9])月(3[01]|[12]\d|0?[1-9])[日号]?(?!\d)")
CN_DAY_RE = re.compile(r"(?<!\d)(1[0-2]|0?[1-9])月(3[01]|[12]\d|0?[1-9])[日号](?!\d)")
TEMPORAL_MASK_RE = re.compile(
    r"(20\d{2}-\d{2}-\d{2}|20\d{2}年\d{1,2}月\d{1,2}[日号]?|\d{1,2}月\d{1,2}[日号]|"
    r"(?:最近|近|过去)\s*\d{1,3}\s*天|\d{4}-\d{2}-\d{2})")

# 顺序 = 优先级; 每条意图绑定唯一 MCP 工具与生产结果卡片类型
INTENTS: list[dict] = [
    {"intent": "mcp_info", "tool": None, "view": "/k4", "result_kind": "mcp",
     "zh": ("mcp", "工具列表", "服务演示", "协议", "接口", "tools", "resources"),
     "en": ("mcp", "tool list", "protocol", "resources", "json-rpc")},
    {"intent": "get_audit_trace", "tool": "get_audit_trace", "view": "/k5", "result_kind": "audit",
     "zh": ("审计", "trace", "追踪", "调用链", "verifier", "日志", "留痕"),
     "en": ("audit", "trace", "span", "log")},
    {"intent": "dispatch_drone", "tool": "dispatch_drone", "view": "/k3/drone", "result_kind": "drone",
     "zh": ("派", "无人机", "巡检", "飞行", "审批"), "en": ("drone", "dispatch", "uav")},
    {"intent": "generate_3d_evolution", "tool": "generate_3d_evolution", "view": "/k3/evolution", "result_kind": "evolution",
     "zh": ("三维", "演进", "演化", "动画", "趋势图", "散点", "3d"), "en": ("3d", "evolution", "evolve", "animate")},
    {"intent": "day_summary", "tool": "day_summary", "view": "/k3", "result_kind": "day_summary",
     "zh": ("这天", "当天", "这一天", "某一天", "一天的情况", "日概况", "日统计", "日内"),
     "en": ("day summary", "daily", "that day")},
    {"intent": "mine_knowledge", "tool": "mine_knowledge", "view": "/k3", "result_kind": "mine_knowledge",
     "zh": ("介绍矿山", "矿山背景", "矿山情况", "介绍一下矿", "矿的背景", "了解矿山", "矿地质", "地质背景", "矿山概况", "什么矿", "介绍功能", "能做什么", "有哪些功能", "能力", "怎么用", "介绍一下自己", "你是谁"),
     "en": ("introduce", "about mine", "capabilities", "what can you do")},
    {"intent": "window_summary", "tool": "window_summary", "view": "/k3", "result_kind": "window_summary",
     "zh": ("这段时间", "这段", "最近", "时段", "概况", "微震情况", "整体", "汇总", "窗口"),
     "en": ("window", "summary", "overview", "recent")},
    {"intent": "diagnose_report", "tool": "diagnose_report", "view": "/k3/report", "result_kind": "report",
     "zh": ("诊断", "报告", "研判", "分析", "解释", "等级", "为什么", "详细", "危险", "风险", "危不危险", "异常", "这个事件", "看一下", "查一下", "查查", "事件"),
     "en": ("diagnose", "report", "explain", "analysis", "level", "risk", "danger", "event")},
    {"intent": "get_solution", "tool": "get_solution", "view": "/k3/report", "result_kind": "solution",
     "zh": ("解算表", "公式", "数值", "参数", "查一下"), "en": ("solution", "formula", "value", "cell")},
    {"intent": "rag_search", "tool": "rag_search", "view": "/k3/report", "result_kind": "rag",
     "zh": ("知识库", "文献", "资料", "检索", "岩性", "支护", "爆破"),
     "en": ("knowledge", "literature", "search", "lithology", "support")},
]


def _score(text: str, entry: dict) -> int:
    low = text.lower()
    score = sum(1 for kw in entry["zh"] if kw in text) + sum(1 for kw in entry["en"] if kw in low)
    if entry["intent"] == "generate_3d_evolution" and any(
        kw in text for kw in ("演进图", "演化图", "三维图", "3D 图", "3d图", "演进视图")):
        score += 3
    if entry["intent"] == "window_summary" and any(
        kw in text for kw in ("微震情况", "时段概况", "整体情况", "统计一下", "汇总一下")):
        score += 2
    # 自然日强特征：明确日期直接锁定 day_summary，避免「查一下某天事件」误走单事件诊断
    if entry["intent"] == "day_summary" and (
        ISO_DAY_RE.search(text) or CN_DAY_RE.search(text)
        or any(kw in text for kw in ("某一天", "当天", "这一天", "这天", "一天的情况"))):
        score += 4
    if entry["intent"] == "mine_knowledge" and any(
        kw in text for kw in ("介绍矿山", "矿山背景", "介绍功能", "能做什么", "你是谁", "介绍一下矿山")):
        score += 4
    # 明确「审计 Trace」优先, 不要求事件 ID 才给出审计链
    if entry["intent"] == "get_audit_trace" and "审计" in text:
        score += 4
    # 无人机征询可在无事件 ID 时先给出澄清追问, 不因缺 ID 降级置信度
    if entry["intent"] == "dispatch_drone" and "无人机" in text:
        score += 4
    # 明确「解算表/公式」优先于事件诊断词「查一下」
    if entry["intent"] == "get_solution" and any(kw in text for kw in ("解算表", "公式")):
        score += 4
    # 事件 ID / 爆破编号优先单事件诊断，避免与「爆破」知识检索冲突
    if entry["intent"] == "diagnose_report" and (
        EVENT_RE.search(text) and not ISO_DAY_RE.search(text) and not CN_DAY_RE.search(text)):
        score += 2
    return score


def _extract_date(raw: str, ctx: dict) -> str | None:
    m = ISO_DAY_RE.search(raw) or CN_YMD_RE.search(raw)
    if m:
        y, mo, d = m.groups() if m.re is CN_YMD_RE else (m.group(1), m.group(2), m.group(3))
        return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
    m = CN_DAY_RE.search(raw)
    if m:
        year = 2010 if int(m.group(1)) >= 10 else 2011
        return f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    if re.search(r"(这天|当天|这一天|那一天|日内)", raw) and ctx.get("date"):
        return ctx["date"]
    return None


def _event_exists(event_id: str) -> bool:
    """校验事件 ID 是否存在于只读 serving.sqlite; 不存在则不伪造诊断对象。"""
    import sqlite3
    from pathlib import Path
    db = Path(__file__).resolve().parents[1] / "data" / "serving.sqlite"
    if not db.exists():
        return True
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            return con.execute("SELECT 1 FROM event_index WHERE event_id=? LIMIT 1",
                               (event_id,)).fetchone() is not None
        finally:
            con.close()
    except sqlite3.Error:
        return True


def route(text: str, context: dict | None = None) -> dict:
    """返回 {intent, tool, view, result_kind, mine_id, event_id, window_id, date, ...}。

    context 支持会话级多轮继承: {event_id, window_id, date, last_intent, last_result_kind, turn_count};
    指代表达（它 / 这个事件 / 这段时间 / 换一个 / 继续）按最近上下文解析, 不引入 LLM 规划。
    """
    raw = (text or "").strip()
    ctx = context or {}
    # 先屏蔽全部时间表达与数值量词, 避免 2010年10月1日 / 最近365天 被 EVENT_RE 误判为事件编号
    masked = TEMPORAL_MASK_RE.sub(" ", raw)
    m_ev = EVENT_RE.search(masked)
    event_id = m_ev.group(1) if m_ev else None
    if event_id and not event_id.startswith("PYHASALMI_"):
        event_id = f"PYHASALMI_catalog_7059_seismic_events_{int(event_id):05d}"
    if event_id and not _event_exists(event_id):
        # 精确事件 ID 命中但不在索引中 -> 拒绝伪造诊断对象, 触发澄清
        event_id = None
    m_win = WINDOW_RE.search(raw) or WINDOW_LOOSE_RE.search(raw)
    window_id = m_win.group(1) if m_win else None
    if window_id:
        parts = window_id.split("_")
        window_id = f"{parts[0].upper()}_{parts[1].lower()}"
    m_range = RANGE_RE.search(raw)
    m_days = DAYS_RE.search(raw)
    date = _extract_date(raw, ctx)
    # 时间范围/天数提取到但无专用工具: 显式降级到窗口工具并告知, 不静默忽略
    temporal_note = None
    if m_range or m_days:
        temporal_note = ("当前仅支持自然日与预物化窗口（W60_real / W20_real）；"
                         "已按可用窗口给出概况，未对任意跨度重新聚合。")

    ranked = sorted((( _score(raw, e), e) for e in INTENTS if _score(raw, e) > 0),
                    key=lambda x: -x[0])
    best = ranked[0] if ranked and ranked[0][0] >= 2 else None
    ambiguity_note = None
    if len(ranked) >= 2 and ranked[0][0] - ranked[1][0] <= 1:
        ambiguity_note = f"同时命中「{ranked[0][1]['intent']}」与「{ranked[1][1]['intent']}」，已按更强特征消歧；如非此意可补充具体事件或日期。"
    base = {
        "mine_id": MINE_ID, "event_id": event_id, "window_id": window_id,
        "date": date,
        "date_range": [m_range.group(1), m_range.group(2)] if m_range else None,
        "days": int(m_days.group(1)) if m_days else None,
    }

    # 多轮指代解析: 只有出现明确指代或延续词时才继承, 避免污染首轮/独立问句
    anaphora = bool(re.search(
        r"(它|他|这个|那个|该事件|该矿|这段时间|这段|上面|刚才|继续|换一个|下一个|再|同样|还是|接着)",
        raw))
    from_ctx = False
    if best is None:
        if date:  # 给出自然日即查询当天真值
            entry = next(e for e in INTENTS if e["intent"] == "day_summary")
            best = (1, entry)
        elif event_id:
            entry = next(e for e in INTENTS if e["intent"] == "diagnose_report")
            best = (1, entry)
        elif anaphora and ctx.get("last_intent"):
            entry = next((e for e in INTENTS if e["intent"] == ctx["last_intent"]), None)
            if entry is None:
                entry = next(e for e in INTENTS if e["intent"] == "diagnose_report")
            best = (1, entry)
            from_ctx = True
        else:
            return {"intent": "fallback_chat", "tool": None, "view": "/k3",
        "result_kind": "chat", "confidence": 0.0, "matched": [],
        "from_context": False, "topic": None, "assumed_fields": [],
        "needs_clarification": False, **base}

    score, entry = best
    assumed: list[str] = []
    needs_clarification = False
    if entry["intent"] in ("generate_3d_evolution", "window_summary") and not window_id:
        if ctx.get("window_id") and (from_ctx or anaphora or entry["intent"] == ctx.get("last_intent")):
            window_id, from_ctx = ctx["window_id"], True
        else:
            window_id = DEFAULT_WINDOW
            assumed.append("window_id")
    if entry["intent"] in ("diagnose_report", "dispatch_drone") and not event_id:
        if ctx.get("event_id") and (from_ctx or anaphora or entry["intent"] == ctx.get("last_intent")):
            event_id, from_ctx = ctx["event_id"], True
        elif entry["intent"] == "diagnose_report" and (score >= 2 or entry is best[1]):
            # 显式诊断请求但缺少事件 ID -> 澄清, 不静默锚定 00001
            event_id = ANCHOR
            assumed.append("event_id")
            needs_clarification = True
    if entry["intent"] == "get_audit_trace" and not event_id:
        # 审计 Trace 不绑定单事件: 查询会话级审计链, 无静默事件假设
        needs_clarification = False
    if entry["intent"] in ("generate_3d_evolution", "window_summary") and (m_range or m_days):
        needs_clarification = False  # 有显式窗口兜底, 只提示时间跨度降级, 不阻断回答
    if entry["intent"] == "day_summary" and not date:
        date = "2010-10-01"
        assumed.append("date")
        needs_clarification = True
    if entry["intent"] == "mine_knowledge":
        if any(kw in raw for kw in ("功能", "能做什么", "能力", "怎么用", "介绍一下自己", "你是谁", "capabilities")):
            topic = "capability"
        elif any(kw in raw for kw in ("地质", "岩性", "速度", "钻孔", "geology")):
            topic = "geology"
        elif any(kw in raw for kw in ("安全", "红线", "审批", "阈值", "safety")):
            topic = "safety"
        else:
            topic = "mine"
    else:
        topic = None
    return {
        "intent": entry["intent"], "tool": entry["tool"], "view": entry["view"],
        "result_kind": entry["result_kind"],
        "confidence": min(1.0, 0.5 + 0.25 * score) * (0.5 if needs_clarification else 1.0),
        "matched": list(entry["zh"] + entry["en"]),
        "from_context": from_ctx,
        "assumed_fields": assumed,
        "needs_clarification": needs_clarification,
        "temporal_note": temporal_note,
        "ambiguity_note": ambiguity_note,
        **base, "window_id": window_id, "event_id": event_id,
        "topic": topic,
    }


INTENT_COVERAGE = {e["intent"] for e in INTENTS} | {"fallback_chat"}
TOOL_WHITELIST = {e["tool"] for e in INTENTS if e["tool"]}
