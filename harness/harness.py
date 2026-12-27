"""小微 Harness 调度器: 意图路由 -> MCP tools/call -> 生产卡片 + 全量 Trace + 推理阶段。

K1/K2 确定性内核负责计算与定级; K3 受约束推理层基于只读真值做综合研判与自然语言讲解。
"""
from __future__ import annotations

import json
import re

from harness import router as R
from harness import traces as T
from harness import reasoner as RR
from mcp_server import protocol as MCP

ANCHOR = R.ANCHOR

LEVEL_ZH = {"HIGH": "高风险", "MEDIUM": "中风险", "LOW": "低风险", "UNKNOWN": "未知"}
FLAG_ZH = {
    "UNCALIBRATED": "参数未标定（已按封顶规则约束）",
    "OK_ASSUMED": "采用已声明假设参数",
    "OK_MEASURED": "实测标定",
    "UNAVAILABLE": "数据不可用",
    "LITERATURE": "文献依据",
}


def _fmt_event_id(event_id: str | None) -> str:
    """把内部完整事件 ID 转为简洁可读编号, 保留来源语义。"""
    if not event_id:
        return "未指定事件"
    m = re.search(r"(\d{3,6})$", event_id)
    if not m:
        return event_id
    src = {"PYHASALMI_catalog_7059_seismic_events": "微震目录",
           "PYHASALMI_blasts_catalog": "爆破目录",
           "PYHASALMI_macroevent_catalog": " macroevent 目录",
           "PYHASALMI_correspondence_catalog": "对应目录"}.get(event_id.rsplit("_", 1)[0], "目录")
    return f"{src} {m.group(1)}"


def _zh_flag(flag: str | None) -> str:
    return FLAG_ZH.get(flag or "", flag or "—")




def _call(tool: str, args: dict, audit_id: str | None = None) -> dict:
    call_args = {**args, "audit_id": audit_id} if audit_id else args
    resp = MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": call_args}})
    if "error" in resp:
        return {"ok": False, "error": resp["error"]}
    return {"ok": True, "data": resp["result"]["structuredContent"]}


def _drone_suggestion(event_id: str, level: str, reason: str) -> dict | None:
    """风险达管控分支时主动建议无人机复核 (仅提示, 不自动派发, 仍走 HITL)."""
    if level not in ("HIGH", "MEDIUM"):
        return None
    return {
        "event_id": event_id,
        "level": level,
        "reason": reason,
        "prompt": f"事件 {event_id[-12:]} 处于 {level} 管控区间，是否需要派发无人机复核？",
    }


def _stage(stages: list[dict], key: str, title: str, detail: str, status: str = "done") -> None:
    stages.append({"key": key, "title": title, "detail": detail, "status": status})


def _reason(text: str, facts: dict, kind: str, audit_id: str, stages: list[dict]) -> tuple[str, str]:
    """调用 K3 受约束 DeepSeek 推理层; 返回 (reply, engine), 全程写 Trace。"""
    r = RR.reason(text, facts, kind)
    engine = r["engine"]
    T.write_span(audit_id, "K3.Reason", {"question": text[:300], "engine": engine,
                                         "reply": r["text"]},
                 prompt_version="k3-grounded-v1", model=engine,
                 verifier_result=r["verifier"])
    _stage(stages, "reason", "DeepSeek 受约束综合研判",
           f"{engine} · {r['verifier']}" if r["text"]
           else f"{engine} · 未通过数值幻觉门，回退确定性模板")
    return r["text"], engine


def _followups(decision: dict, result_kind: str, suggest: dict | None) -> list[str]:
    eid = decision.get("event_id") or ANCHOR
    wid = decision.get("window_id") or R.DEFAULT_WINDOW
    short = eid[-5:]
    day = decision.get("date")
    if result_kind == "day_summary":
        return ([f"把 {day} 这天的地质演进图画出来", "介绍一下矿山背景", "查看 MCP 工具列表"]
                if day else ["查一下 2010-10-01 的情况", "介绍一下矿山背景"])
    if result_kind == "mine_knowledge":
        return ["查一下 2010-10-01 的情况", "诊断 00001 事件", "介绍我能做什么"]
    if suggest:
        return [f"为什么 {eid[-5:]} 被判为{sug_level}？"
                for sug_level in suggest["level"].split("/") if sug_level.strip()] + \
               ["换一个事件再诊断", "查看这次分析的审计 Trace"]
    if result_kind == "report":
        return [f"{short} 要不要派发无人机复核？", "这段时间整体微震情况怎么样？", "查看这次分析的审计 Trace"]
    if result_kind == "window_summary":
        return [f"把 {wid} 的地质演进图画出来", "查看优先待核查事件的详细诊断", "查看 MCP 工具列表"]
    if result_kind == "evolution":
        return [f"{wid} 的时段微震概况是什么？", "查看 MCP 工具列表"]
    if result_kind == "drone":
        return [f"解释一下 {short} 的判定依据", "查看这次审批的审计 Trace"]
    return ["帮我详细诊断锚点事件", "分析一下最近这段时间的微震情况", "介绍矿山背景与我能做什么"]


def run(text: str, context: dict | None = None) -> dict:
    """主入口: 用户自然语言 (+ 可选会话上下文) -> 小微结构化响应 + 推理阶段。"""
    decision = R.route(text, context)
    audit_id = T.new_audit_id()
    stages: list[dict] = []
    T.write_span(audit_id, "Xiaowei.Route", decision,
                 verifier_result="pure-code route", input_refs=text[:300])
    intent = decision["intent"]
    kind = decision["result_kind"]
    T.write_audit(audit_id, decision.get("event_id") or "",
                  {"session_id": (context or {}).get("session_id", ""),
                   "turn_id": (context or {}).get("turn_count", 0),
                   "intent": intent, "text": text[:300]})

    _stage(stages, "intent", "识别意图",
           f"{decision['confidence']:.0%} 置信度 · 意图 {intent}"
           + ("（承接上文）" if decision.get("from_context") else "")
           + (" · 需澄清缺省对象" if decision.get("needs_clarification") else ""))

    if decision.get("needs_clarification"):
        assumed = decision.get("assumed_fields") or []
        if "event_id" in assumed:
            reply = ("您没有指定具体事件，我不能替您假定是 00001。"
                     "请给出事件编号（如 00500、04007）或完整事件 ID，我再调确定性内核诊断。")
            followups = ["帮我诊断 00001 事件", "帮我诊断 00500 事件",
                         "2010-10-01 的情况怎么样？", "介绍矿山背景与我能做什么"]
        else:
            reply = ("您没有指定具体日期，我不能替您假定为 2010-10-01。"
                     "请输入 YYYY-MM-DD（如 2010-10-01）或「10月1日」，我再查当天真值。")
            followups = ["2010-10-01 的情况怎么样？", "10月1日发生了什么？",
                         "分析一下最近这段时间的微震情况", "介绍矿山背景与我能做什么"]
        _stage(stages, "clarify", "缺省对象澄清", "未静默绑定锚点/默认日期，等待用户指定")
        T.write_span(audit_id, "Xiaowei.Clarify", {"assumed_fields": assumed},
                     verifier_result="no-silent-default")
        return {"audit_id": audit_id, "decision": decision, "reply": reply,
                "view": "/k3", "result_kind": "clarify", "tool": None,
                "payload": None, "suggest_drone": None, "tool_result": None,
                "stages": stages, "followups": followups, "ok": True}

    if intent == "fallback_chat":
        base_reply = ("你好，我是小微，负责 Pyhäsalmi 矿的微震垂类智能助手。"
                      "可以让我诊断单个事件、汇总某一天或一段时期的微震情况、了解矿山背景与系统能力、"
                      "生成地质演进图，或在风险升高时安排无人机复核。所有数值来自确定性内核，所有动作都有留痕。")
        reply, _ = _reason(
            text, {"assistant": "小微", "mine_id": R.MINE_ID,
                   "capabilities": ["单事件诊断", "自然日查询", "时段汇总", "矿山背景与功能讲解",
                                    "3D 演进视图", "HITL 无人机复核", "MCP 与审计留痕"],
                   "baseline_reply": base_reply},
            "assistant", audit_id, stages)
        _stage(stages, "reply", "生成回复", "未命中工具白名单，只做澄清，不调用外部动作")
        T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply},
                     verifier_result="clarification")
        return {"audit_id": audit_id, "decision": decision, "reply": reply,
                "view": "/k3", "result_kind": "chat", "tool": None,
                "payload": None, "suggest_drone": None, "tool_result": None,
                "stages": stages, "followups": _followups(decision, "chat", None), "ok": True}

    if intent == "mcp_info":
        tools = MCP.TOOL_SCHEMAS
        reply = (f"当前开放 {len(tools)} 个 MCP 工具与 {len(MCP.RESOURCES)} 个资源，"
                 "支持 JSON-RPC 2.0 的 tools/list、tools/call 与 resources/list。")
        payload = {"tools": tools, "resources": MCP.RESOURCES,
                   "protocol_version": MCP.PROTOCOL_VERSION}
        _stage(stages, "mcp", "读取 MCP 契约", f"tools/list = {len(tools)}，resources/list = {len(MCP.RESOURCES)}")
        _stage(stages, "reply", "生成回复", "只读元信息，未触发物理计算或外部动作")
        T.write_span(audit_id, "MCP.Info", {"tools": len(tools)},
                     verifier_result="read-only")
        T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply, "view": decision["view"]},
                     verifier_result="grounded-no-new-numbers")
        return {"audit_id": audit_id, "decision": decision, "reply": reply,
                "view": decision["view"], "result_kind": "mcp", "tool": None,
                "payload": payload, "suggest_drone": None, "tool_result": None,
                "stages": stages, "followups": _followups(decision, "mcp", None), "ok": True}

    tool = decision["tool"]
    args: dict = {"mine_id": decision["mine_id"]}
    if intent == "diagnose_report":
        args["event_id"] = decision["event_id"] or ANCHOR
    if intent in ("get_solution", "dispatch_drone"):
        args["event_id"] = decision["event_id"]
    if intent == "dispatch_drone":
        tool = "propose_drone"
    if intent == "generate_3d_evolution":
        args["window_id"] = decision["window_id"]
    if intent == "window_summary":
        args["window_id"] = decision["window_id"]
    if intent == "day_summary":
        args["date"] = decision["date"]
    if intent == "mine_knowledge":
        args["topic"] = decision.get("topic") or "mine"
    if intent == "rag_search":
        args["query"] = text
        args["limit"] = 5
    if intent == "get_audit_trace":
        args["event_id"] = decision["event_id"]

    _stage(stages, "tool", "选择确定性工具", f"{tool} · mine_id={decision['mine_id']} 硬过滤")
    if decision.get("temporal_note"):
        _stage(stages, "temporal", "时间跨度降级提示", decision["temporal_note"])
    if decision.get("ambiguity_note"):
        _stage(stages, "ambiguity", "意图消歧", decision["ambiguity_note"])
    result = _call(tool, args, audit_id)
    data = result.get("data") or {}
    suggest = None
    view = decision["view"]
    if result["ok"]:
        level = data.get("level")
        if intent == "diagnose_report":
            lvl_zh = LEVEL_ZH.get(level, level or "未知")
            suffix = f"综合等级为 **{lvl_zh}**（{data.get('reason', '')}），由 D07 纯代码定级。" if level else ""
            template = (f"已完成 {_fmt_event_id(decision['event_id'])} 的诊断。{suffix}"
                        "报告包含观察、依据、解释与不确定性四段，并附 verifier 校验与证据溯源。")
            reply, _ = _reason(
                text,
                {"event_id": decision["event_id"], "level": level, "reason": data.get("reason"),
                 "cached": data.get("cached"), "audit_id": data.get("audit_id"),
                 "report_zh_excerpt": str(data.get("report_zh", ""))[:1200]},
                "diagnose", audit_id, stages)
            reply = reply or template
            _stage(stages, "kernel", "物理内核与知识检索",
                   ("预计算快照命中，秒回已校验报告" if data.get("cached")
                    else "K1 21 公式现算 + K2 三槽解释（DeepSeek 仅写解释段）"))
            _stage(stages, "verifier", "D07 与 Verifier 校验",
                   f"等级 {level} · {data.get('reason', '')[:60]}")
            suggest = _drone_suggestion(decision["event_id"], level or "", data.get("reason", ""))
            if suggest:
                _stage(stages, "risk", "风险门控", "命中管控区间 -> 主动征询无人机复核（不自动派发）")
        elif intent == "day_summary":
            template = (f"已核实 {decision['date']} 当天共 {data.get('event_count', 0)} 起微震事件，"
                        f"其中爆破 {data.get('blast_count', 0)} 起、天然 {data.get('natural_count', 0)} 起；"
                        f"等级分布 {data.get('levels', {})}，最大 ML {data.get('ml_max', '—')}。")
            reply, _ = _reason(text, data, "day_summary", audit_id, stages)
            reply = reply or template
            if decision.get("temporal_note"):
                reply += f"\n\n说明：{decision['temporal_note']}"
            _stage(stages, "kernel", "自然日真值聚合",
                   f"{decision['date']} · {data.get('event_count', 0)} 起事件（只读 serving.sqlite，零重算）")
            _stage(stages, "verifier", "D07 等级核对",
                   f"HIGH {data.get('high_count', 0)} · MEDIUM {data.get('medium_count', 0)} · "
                   f"LOW {data.get('low_count', 0)}")
            top = (data.get("top_events") or [{}])[0]
            if top and top.get("level") in ("HIGH", "MEDIUM") and top.get("event_id"):
                suggest = _drone_suggestion(top["event_id"], top["level"],
                                            f"{decision['date']} 当日最大 ML 事件（{top.get('reason', '')}）")
                if suggest:
                    _stage(stages, "risk", "风险门控", "当日重点事件处于管控区间 -> 主动征询无人机复核")
        elif intent == "mine_knowledge":
            template = ("Pyhäsalmi 矿微震服务层已核验："
                        f"{data['facts']['event_total']} 条事件、{data['facts']['blast_count']} 条爆破、"
                        f"{data['facts']['drillholes']} 个钻孔、{data['facts']['blast_targets']} 个爆破目标；"
                        "等级由 D07 纯代码定级，未标定 e0 封顶 MEDIUM 禁 HIGH。")
            reply, _ = _reason(text, data, decision.get("topic") or "mine", audit_id, stages)
            reply = reply or template
            _stage(stages, "rag", "只读快照与知识溯源",
                   f"doc_ids={','.join(data.get('doc_ids', [])[:4])} · manifest_ok={data.get('manifest_ok')}")
        elif intent == "window_summary":
            kpi = data.get("kpi") or {}
            cells = data.get("cells") or {}
            tb = (cells.get("T-B") or {}).get("value")
            template = (f"已汇总 {decision['window_id']} 时段微震情况：共 {kpi.get('window_event_count', 0)} 起事件，"
                        f"中风险 {kpi.get('mid_count', 0)} 起、低风险 {kpi.get('low_count', 0)} 起、高危 {kpi.get('high_count', 0)} 起。")
            if tb is not None:
                template += f" b 值 {round(float(tb), 4)}（质量说明：{_zh_flag((cells.get('T-B') or {}).get('quality_flag'))}）。"
            reply, _ = _reason(text, data, "window_summary", audit_id, stages)
            reply = reply or template
            _stage(stages, "kernel", "物化时段聚合",
                   f"{decision['window_id']} · {kpi.get('window_event_count', 0)} 起事件（D07 物化，零重算）")
            todos = data.get("todos") or []
            _stage(stages, "verifier", "红线与待办筛查",
                   f"高危 {kpi.get('high_count', 0)} 起 · 优先待办 {len(todos)} 条")
            if todos:
                top = todos[0]
                top_level = "HIGH" if top.get("level") == "高" else "MEDIUM"
                suggest = _drone_suggestion(top["event_id"], top_level,
                                            f"时段内优先级最高的待核查事件（{top.get('reason', '')}）")
                if suggest:
                    _stage(stages, "risk", "风险门控", "存在优先待核查事件 -> 主动征询无人机复核")
        elif intent == "dispatch_drone":
            rep = data.get("proposal") or {}
            action = rep.get("action", "none")
            action_zh = {"inspect_high": "执行高空复核巡检", "review_medium": "开展中风险复核",
                         "none": "无需派发无人机"}.get(action, action)
            lvl_zh = LEVEL_ZH.get(level or data.get("level"), "未知")
            reply = (f"{_fmt_event_id(decision.get('event_id') or data.get('event_id'))} 的无人机处置建议为 **{action_zh}**"
                     f"（等级 {lvl_zh}）。"
                     "请核对合约指纹后人工审批，未审批或 hash 不符一律拒绝派发。")
            _stage(stages, "contract", "生成处置合约", f"action={action} · contract_hash 已生成")
            _stage(stages, "gate", "HITL 门控", "未审批不派发；dispatch 须比对 contract_hash + bounds_digest")
        elif intent == "generate_3d_evolution":
            spec = data.get("spec") or {}
            mode_zh = {"frames": "真实事件逐帧演进", "unknown-short": "事件不足，已按示意短帧短路",
                       "synthetic": "示意演进"}.get(spec.get("mode"), str(spec.get("mode", "—")))
            reply = (f"已生成 {decision['window_id']} 的地质演进视图：{mode_zh}，"
                     f"共 {spec.get('frames', 0)} 帧（帧数封顶 300，事件少于 50 起自动短路）。")
            _stage(stages, "kernel", "演进帧构建", f"mode={spec.get('mode')} · frames={spec.get('frames')}")
            _stage(stages, "verifier", "3D Verifier 校验", data.get("verifier", "ok"))
        elif intent == "get_solution":
            reply = f"已读取 {_fmt_event_id(decision['event_id'])} 的 21 项公式解算表（零 LLM）。"
            _stage(stages, "kernel", "K1 解算表读取", "21 项公式 W/E/L/T 四桶，零 LLM")
        elif intent == "rag_search":
            reply = f"知识库命中 {len(data.get('hits', []))} 篇 Pyhäsalmi 文档，证据已按 supporting/contradicting 溯源。"
            _stage(stages, "rag", "FTS5 双语检索", f"命中 {len(data.get('hits', []))} 篇 · mine_id 硬过滤")
        else:
            reply = f"已调取审计留痕：{len(data.get('audits', []))} 条审计，{len(data.get('traces', []))} 个 Span。"
            _stage(stages, "audit", "审计四表读取",
                   f"audit_log={len(data.get('audits', []))} · llm_traces={len(data.get('traces', []))}")
        _stage(stages, "reply", "组织结论卡片", "仅使用内核真值，不编造数值、不覆盖 D07 等级")
    else:
        code = result["error"]["code"]
        msg = result["error"]["message"]
        hint = ("请确认已针对该事件完成人工审批并核对合约指纹；"
                if code == 403 else "请核对事件编号、日期或窗口参数后重试；")
        reply = f"确定性门控拒绝了本次操作（{code}）：{msg}。{hint}未产生任何外部动作。"
        _stage(stages, "gate", "确定性门控拒绝", f"错误码 {code} · 无外部动作")
        T.write_span(audit_id, "MCP.ToolCall", {"tool": tool, "arguments": args},
                     verifier_result=f"error {code}", input_refs=json.dumps(args, ensure_ascii=False))
        T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply, "view": "/k3"},
                     verifier_result="tool-rejected")
        return {"audit_id": audit_id, "decision": decision, "reply": reply,
                "view": "/k3", "result_kind": "error", "tool": tool,
                "payload": None, "suggest_drone": None, "tool_result": result,
                "stages": stages,
                "followups": ["帮我诊断 00001 事件", "查看 MCP 工具列表", "介绍矿山背景与我能做什么"],
                "ok": False}

    T.write_span(audit_id, "MCP.ToolCall", {"tool": tool, "arguments": args},
                 verifier_result="ok", input_refs=json.dumps(args, ensure_ascii=False))
    T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply, "view": view},
                 verifier_result="grounded-no-new-numbers")
    return {"audit_id": audit_id, "decision": decision, "reply": reply,
            "view": view, "result_kind": kind, "tool": tool,
            "payload": data if result["ok"] else None,
            "suggest_drone": suggest, "tool_result": result,
            "stages": stages, "followups": _followups(decision, kind, suggest),
            "ok": result["ok"]}
