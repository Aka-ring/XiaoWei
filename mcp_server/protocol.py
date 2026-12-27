"""MCP JSON-RPC 2.0 核心: 工具 Schema 注册 + 请求分发, 传输无关 (ARCH2 §4)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from mcp_server import tools as MT
from harness import harness as H

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "xiaowei-mcp", "version": "4.0.0"}

TOOL_SCHEMAS: list[dict] = [
    {"name": "diagnose_report",
     "description": "生成 Pyhäsalmi 事件详细诊断报告 (D01-D08 真链, 三槽四段式 COT, 等级只取 D07)",
     "inputSchema": {"type": "object", "required": ["event_id", "mine_id"],
                     "properties": {"event_id": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "dispatch_drone",
     "description": "HITL 审批后派发无人机; 校验 contract_hash + 越界门控 (无审批 403)",
     "inputSchema": {"type": "object",
                     "required": ["event_id", "level", "approval_id", "contract_hash", "mine_id"],
                     "properties": {"event_id": {"type": "string"},
                                    "level": {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW", "UNKNOWN"]},
                                    "approval_id": {"type": "string"},
                                    "contract_hash": {"type": "string"},
                                    "flag": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "generate_3d_evolution",
     "description": "生成 3D 地质演进 spec (ECharts 平面投影+深度示意, 帧<=300, N<50 短路)",
     "inputSchema": {"type": "object", "required": ["window_id", "mine_id"],
                     "properties": {"window_id": {"type": "string"},
                                    "event_ids": {"type": "array", "items": {"type": "string"}},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "get_solution",
     "description": "读取 K1 21 公式解算表 (零 LLM, W/E/L/T 四桶)",
     "inputSchema": {"type": "object", "required": ["event_id", "mine_id"],
                     "properties": {"event_id": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "window_summary",
     "description": "读取时段微震概况 (KPI / 窗口统计 / 趋势 / 待办, 复用 D07 物化, 零重算)",
     "inputSchema": {"type": "object", "required": ["mine_id"],
                     "properties": {"window_id": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "day_summary",
     "description": "按自然日 YYYY-MM-DD 查询当天微震真值 (等级/爆破/震级能量/分时趋势/事件清单, 零重算)",
     "inputSchema": {"type": "object", "required": ["mine_id", "date"],
                     "properties": {"date": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "mine_knowledge",
     "description": "矿山背景/产品能力只读知识卡 (服务层快照 + RAG 溯源; 不参与定级)",
     "inputSchema": {"type": "object", "required": ["mine_id"],
                     "properties": {"topic": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "rag_search",
     "description": "知识库检索 (FTS5 + mine_id 硬过滤 + 中英双查 + D06 引用溯源)",
     "inputSchema": {"type": "object", "required": ["query", "mine_id"],
                     "properties": {"query": {"type": "string"},
                                    "limit": {"type": "integer"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "get_audit_trace",
     "description": "读取 Trace 审计平面四表 (audit_log/llm_traces/hitl_tasks/agent_action_log)",
     "inputSchema": {"type": "object", "required": ["mine_id"],
                     "properties": {"audit_id": {"type": "string"},
                                    "event_id": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "propose_drone",
     "description": "由 D07 等级生成无人机 proposal + contract + PENDING HITL 任务",
     "inputSchema": {"type": "object", "required": ["mine_id"],
                     "properties": {"event_id": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "approve_drone",
     "description": "审批 HITL 任务 (PENDING -> APPROVED/REJECTED), 仅限 pyhasalmi 矿",
     "inputSchema": {"type": "object", "required": ["approval_id", "mine_id"],
                     "properties": {"approval_id": {"type": "string"},
                                    "approved": {"type": "boolean"},
                                    "approver": {"type": "string"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
    {"name": "harness_route",
     "description": "小微自然语言意图路由 + MCP 工具调度 (纯代码路由 + Trace)",
     "inputSchema": {"type": "object", "required": ["text", "mine_id"],
                     "properties": {"text": {"type": "string"},
                                    "context": {"type": "object",
                                                "description": "会话级多轮上下文 (event_id/window_id/date/last_intent/last_result_kind/turn_count)"},
                                    "mine_id": {"type": "string", "enum": ["pyhasalmi"]}}}},
]

RESOURCES: list[dict] = [
    {"uri": "mcp://pyhasalmi/knowledge/manifest", "name": "Knowledge Manifest",
     "description": "Pyhäsalmi 知识库清单", "mimeType": "application/json"},
    {"uri": "mcp://pyhasalmi/config/thresholds", "name": "Thresholds",
     "description": "只读阈值与围栏配置", "mimeType": "application/yaml"},
    {"uri": "mcp://pyhasalmi/anchors/00001", "name": "Anchor Report",
     "description": "锚点事件预计算诊断报告", "mimeType": "application/json"},
]


def _ok(id_, result) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _err(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _sanitize_context(raw) -> dict | None:
    """会话上下文字段白名单 + 长度约束; 防止客户端注入任意状态。"""
    if not isinstance(raw, dict):
        return None
    keys = ("event_id", "window_id", "date", "last_intent", "last_result_kind", "turn_count")
    out = {}
    for k in keys:
        v = raw.get(k)
        if v is None:
            continue
        if k == "turn_count":
            try:
                out[k] = max(0, min(int(v), 10000))
            except (TypeError, ValueError):
                pass
        elif isinstance(v, str):
            out[k] = v[:120]
    return out or None


def _read_resource(uri: str) -> str:
    if uri == "mcp://pyhasalmi/knowledge/manifest":
        return (ROOT / "knowledge" / "data" / "knowledge_manifest.json").read_text(encoding="utf-8")
    if uri == "mcp://pyhasalmi/config/thresholds":
        return (ROOT / "config" / "thresholds" / "pyhasalmi-v1.yaml").read_text(encoding="utf-8")
    if uri == "mcp://pyhasalmi/anchors/00001":
        return (ROOT / "precomputed" / "reports" / f"{MT.ANCHOR}.json").read_text(encoding="utf-8")
    raise MT.ToolError(-32602, f"unknown resource {uri}")


def handle(req: dict) -> dict:
    """处理单条 JSON-RPC 2.0 请求 (纯函数式, 不含传输)."""
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
        return _err(req.get("id") if isinstance(req, dict) else None, -32600, "Invalid Request")
    rid = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        return _ok(rid, {"protocolVersion": PROTOCOL_VERSION, "capabilities": {
            "tools": {"listChanged": False}, "resources": {"subscribe": False}},
            "serverInfo": SERVER_INFO})
    if method == "ping":
        return _ok(rid, {})
    if method == "tools/list":
        return _ok(rid, {"tools": TOOL_SCHEMAS})
    if method == "resources/list":
        return _ok(rid, {"resources": RESOURCES})
    if method == "resources/read":
        try:
            return _ok(rid, {"contents": [{"uri": params["uri"],
                                           "text": _read_resource(params["uri"])}]})
        except MT.ToolError as e:
            return _err(rid, e.code, e.message)
        except Exception as e:
            return _err(rid, -32603, str(e))
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "harness_route":
            try:
                result = H.run(args.get("text", ""), _sanitize_context(args.get("context")))
                return _ok(rid, {"content": [{"type": "text",
                                              "text": json.dumps(result, ensure_ascii=False, default=str)}],
                                 "isError": False, "structuredContent": result})
            except Exception as e:
                return _err(rid, -32603, f"{type(e).__name__}: {e}")
        fn = MT.TOOL_FUNCS.get(name)
        if fn is None:
            return _err(rid, -32601, f"unknown tool {name}")
        try:
            result = fn(args)
            return _ok(rid, {"content": [{"type": "text",
                                          "text": json.dumps(result, ensure_ascii=False, default=str)}],
                             "isError": False, "structuredContent": result})
        except MT.ToolError as e:
            return _err(rid, e.code, e.message)
        except Exception as e:
            return _err(rid, -32603, f"{type(e).__name__}: {e}")
    return _err(rid, -32601, f"Method not found: {method}")


def check_api_key(headers: dict) -> bool:
    """SSE 云端鉴权: MCP_API_KEY 未设置时本地免鉴权; 设置后必比对 X-MCP-API-Key."""
    expected = os.getenv("MCP_API_KEY", "")
    if not expected:
        return True
    got = headers.get("x-mcp-api-key") or headers.get("X-MCP-API-Key") or ""
    return got == expected
