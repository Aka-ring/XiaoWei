"""小微 Harness 调度器: 意图路由 -> MCP tools/call -> K3 子视图 + 全量 Trace.

纯代码门控; 小微对话回复由模板组装 (不编造数值, 不覆盖 D07 等级).
"""
from __future__ import annotations

import json

from harness import router as R
from harness import traces as T
from mcp_server import protocol as MCP
from knowledge import rag as KRAG

ANCHOR = R.ANCHOR


def _call(tool: str, args: dict) -> dict:
    resp = MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": args}})
    if "error" in resp:
        return {"ok": False, "error": resp["error"]}
    return {"ok": True, "data": resp["result"]["structuredContent"]}


def run(text: str) -> dict:
    """主入口: 用户自然语言 -> 小微结构化响应 (含子视图与工具调用结果)."""
    decision = R.route(text)
    audit_id = T.new_audit_id()
    T.write_span(audit_id, "Xiaowei.Route", decision,
                 verifier_result="pure-code route", input_refs=text[:300])

    intent = decision["intent"]
    if intent == "fallback_chat":
        reply = ("我是小微，服务芬兰 Pyhäsalmi 矿的确定性研判智能体。可以帮我：\n"
                 "1. 生成详细诊断报告（输入事件 ID 或说“诊断锚点事件”）\n"
                 "2. 判断并审批是否派发无人机\n"
                 "3. 生成地质三维演进图（如“W60_real 演进”）")
        T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply},
                     verifier_result="clarification")
        return {"audit_id": audit_id, "decision": decision, "reply": reply,
                "view": "/k3", "tool_result": None, "ok": True}

    tool = decision["tool"]
    args: dict = {"mine_id": decision["mine_id"]}
    if intent == "diagnose_report":
        args["event_id"] = decision["event_id"] or ANCHOR
    if intent in ("get_solution", "dispatch_drone"):
        args["event_id"] = decision["event_id"]
    if intent == "dispatch_drone":
        # 无人机意图由事件 D07 等级导向 propose/contract/HITL, 不调用 dispatch 强门控
        tool = "propose_drone"
    if intent == "generate_3d_evolution":
        args["window_id"] = decision["window_id"]
    if intent == "rag_search":
        args["query"] = text
        args["limit"] = 5
    if intent == "get_audit_trace":
        args["event_id"] = decision["event_id"]

    result = _call(tool, args)
    data = result.get("data") or {}
    if result["ok"]:
        level = data.get("level")
        if intent == "diagnose_report":
            suffix = f"等级 **{level}**（{data.get('reason', '')}），依据 D07 纯代码定级。" if level else ""
            reply = (f"已生成事件 {decision['event_id']} 的详细诊断报告。{suffix}"
                     f"报告含 D01–D08 八步链与 D04/D05/D06 三槽四段式解释，可进入「诊断报告」查看。")
        elif intent == "dispatch_drone":
            rep = data.get("proposal") or {}
            action = rep.get("action", "none")
            reply = (f"事件 {decision['event_id']} 的无人机处置建议为 **{action}**"
                     f"（等级 {level or data.get('level', 'UNKNOWN')}）。"
                     "动作需人工二次审批并校验 contract_hash 后方可派发，可进入「无人机派发」确认。")
        elif intent == "generate_3d_evolution":
            spec = data.get("spec") or {}
            reply = (f"已生成 {decision['window_id']} 演进视图：mode={spec.get('mode')}，"
                     f"frames={spec.get('frames')}（帧数封顶 300，N<50 自动短路）。")
        elif intent == "get_solution":
            reply = f"已读取 {decision['event_id']} 的 K1 解算表（21 公式四桶，零 LLM）。"
        elif intent == "rag_search":
            reply = f"知识库命中 {len(data.get('hits', []))} 篇 Pyhäsalmi 文档，证据已入 D06 supporting/contradicting。"
        else:
            reply = f"已查询审计 Trace：{len(data.get('audits', []))} 条审计，{len(data.get('traces', []))} 个 Span。"
    else:
        reply = f"工具 {tool} 拒绝执行：{result['error']['message']}（确定性门控，未产生外部动作）。"

    view = decision["view"]
    T.write_span(audit_id, "MCP.ToolCall", {"tool": tool, "arguments": args},
                 verifier_result="ok" if result["ok"] else f"error {result['error']['code']}",
                 input_refs=json.dumps(args, ensure_ascii=False))
    T.write_span(audit_id, "Xiaowei.Reply", {"reply": reply, "view": view},
                 verifier_result="grounded-no-new-numbers")
    return {"audit_id": audit_id, "decision": decision, "reply": reply,
            "view": view, "tool": tool, "tool_result": result, "ok": result["ok"]}
