"""P0/P1/P2 深度优化门禁测试: RPC 上下文、HITL 合约绑定、Verifier 降级、
幻觉门、审计 ID 串联与时序、澄清追问、前端稳定性与无障碍标记。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from harness import harness as H
from harness import reasoner as RR
from harness import router as R
from harness import traces as T
from kernel2_diag import report as KR
from kernel2_diag import verifier as KV
from mcp_server import protocol as MCP
from mcp_server import tools as MT

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANCHOR = R.ANCHOR


def _rpc(name: str, args: dict) -> dict:
    return MCP.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": args}})


def test_rpc_context_inheritance_and_whitelist():
    schema = next(t["inputSchema"]["properties"] for t in MCP.TOOL_SCHEMAS
                  if t["name"] == "harness_route")
    assert "context" in schema
    first = _rpc("harness_route", {"text": f"帮我详细诊断 {ANCHOR}", "mine_id": "pyhasalmi"})["result"]["structuredContent"]
    follow = _rpc("harness_route", {
        "text": "它危不危险？", "mine_id": "pyhasalmi",
        "context": {"event_id": first["decision"]["event_id"],
                    "last_intent": first["decision"]["intent"],
                    "injected": "DROP TABLE audit_log"},
    })["result"]["structuredContent"]
    assert follow["decision"]["from_context"] is True
    assert follow["decision"]["event_id"] == first["decision"]["event_id"]
    assert follow["result_kind"] != "clarify"


def test_hitl_contract_binding_rejects_tampering():
    prop = _rpc("propose_drone", {"mine_id": "pyhasalmi", "event_id": ANCHOR})["result"]["structuredContent"]
    aid, chash = prop["approval_id"], prop["contract"]["contract_hash"]
    # 未审批直接派发 -> 403
    bad = _rpc("dispatch_drone", {"mine_id": "pyhasalmi", "approval_id": aid, "contract_hash": chash})
    assert bad["error"]["code"] == 403
    # 审批留痕
    appv = _rpc("approve_drone", {"mine_id": "pyhasalmi", "approval_id": aid,
                                  "approved": True, "approver": "gate-test"})["result"]["structuredContent"]
    assert appv["approver"] == "gate-test" and appv["audit_id"]
    # 篡改 contract_hash / level / 越界航点 -> 403
    for extra in ({"contract_hash": "f" * 64},
                  {"waypoints": [[99999, 99999]]}, {"altitude_m": 999}):
        resp = _rpc("dispatch_drone", {"mine_id": "pyhasalmi", "approval_id": aid,
                                       "contract_hash": chash, **extra})
        assert resp.get("error", {}).get("code") == 403, (extra, resp)
    # 合法调用: 伪造 level / event_id 被忽略, 所有关键字段由已存任务与 D07 真值派生
    ok = _rpc("dispatch_drone", {"mine_id": "pyhasalmi", "approval_id": aid,
                                 "contract_hash": chash, "level": "LOW",
                                 "event_id": "PYHASALMI_blasts_catalog_00001",
                                 "flag": "UNAVAILABLE"})["result"]["structuredContent"]
    assert ok["dispatch"]["dispatched"] is True and ok["approver"] == "gate-test"
    assert ok["proposal"]["event_id"] == ANCHOR and ok["proposal"]["level"] == "MEDIUM"


def test_k2_verifier_downgrade_on_bad_explanation(monkeypatch):
    # 强制解释槽返回带伪造数值/等级的文本, 验证 _run 真正降级并标 downgraded=True
    monkeypatch.setattr(KR, "_slot_text", lambda *a, **kw: (
        "等级 HIGH，新增数字 987654.321，与事实不符的编造解释。", False))
    ev, ctx, sol = MT._solve(ANCHOR)
    assert not KV.verify(sol, KV.SlotOutput(slot="D04", observation="o",
        basis="L-SD", explanation="数值 987654.321 编造", uncertainty="u"))[0]
    from store import paths as P
    report = KR.diagnose_event(sol, ctx, P.load_rule("pyhasalmi-v1"))
    slot = (report.get("slots") or {}).get("D04") or {}
    assert slot.get("downgraded") is True and slot.get("ok") is True
    assert "987654.321" not in slot["output"]["explanation"]


def test_k3_hallucination_gate_distinguishes_rejection_and_unavailable():
    facts = {"event_count": 50, "ml_max": 2.3573035015, "levels": {"MEDIUM": 49, "LOW": 1},
             "date": "2010-10-01", "event_id": ANCHOR, "note": "D07 L-SD UNCALIBRATED"}
    assert RR._verify_grounded("当日 50 起事件，最大 ML 2.3573035015，等级 MEDIUM。", facts)[0]
    assert not RR._verify_grounded("当日 99999 起事件。", facts)[0]
    assert not RR._verify_grounded("等级为 HIGH。", facts)[0]
    assert not RR._verify_grounded("发生于 2010-10-02。", facts)[0]

    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://127.0.0.1:1")
        monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy")
        monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
        rr = RR._reason_uncached("test", facts, "diagnose")
        assert rr["engine"] == "LLM_UNAVAILABLE" and rr["text"] == ""
    finally:
        monkeypatch.undo()


def test_no_silent_anchor_default_and_temporal_masking():
    clarify = H.run("解释一下风险")
    assert clarify["result_kind"] == "clarify" and clarify["decision"]["needs_clarification"]
    assert "event_id" in clarify["decision"]["assumed_fields"]
    assert "00001" in clarify["reply"] and "不能替您假定" in clarify["reply"]

    d = R.route("2010年10月1日发生了什么")
    assert d["intent"] == "day_summary" and d["date"] == "2010-10-01" and d["event_id"] is None
    assert R.route("诊断 999999 事件")["needs_clarification"] is True
    assert R.route("2010-10-01 至 2010-10-05 的微震情况")["temporal_note"]
    from knowledge.mine_brief import _dynamic_capabilities
    assert "12 个 MCP" in _dynamic_capabilities()["MCP 与审计"]


def test_audit_id_propagation_and_span_order():
    out = H.run(f"帮我详细诊断 {ANCHOR}", {"session_id": "s-gate", "turn_count": 3})
    aid = out["audit_id"]
    trace = T.read_trace(audit_id=aid, mine_id="pyhasalmi")
    seqs = [s["seq"] for s in trace["traces"] if s.get("seq") is not None]
    assert seqs == sorted(seqs) and len(seqs) == len(trace["traces"])
    assert trace["audits"] and json.loads(trace["audits"][0]["d01_d08_json"])["session_id"] == "s-gate"
    # 事件精确关联, 不再用 LIKE
    src = (T.__file__ and Path(T.__file__).read_text(encoding="utf-8"))
    assert "WHERE spec_json LIKE" not in src and "SELECT * FROM agent_action_log WHERE spec_json" not in src


def test_error_branch_early_return_without_grounded_label():
    err = H.run("查询 2099-01-01 的情况")
    assert err["ok"] is False and err["result_kind"] == "error"
    assert err["tool_result"]["error"]["code"] == -32602
    assert err["payload"] is None
    spans = T.read_trace(audit_id=err["audit_id"], mine_id="pyhasalmi")["traces"]
    assert all(s["verifier_result"] != "grounded-no-new-numbers"
               for s in spans if s["slot"] == "Xiaowei.Reply")


def test_frontend_stability_and_accessibility_markers():
    chat = (FRONT / "app/k3/Chat.tsx").read_text(encoding="utf-8")
    k4 = (FRONT / "app/k4/K4Console.tsx").read_text(encoding="utf-8")
    audit = (FRONT / "app/k5/Audit.tsx").read_text(encoding="utf-8")
    api = (FRONT / "lib/api.tsx").read_text(encoding="utf-8")
    assert 'role="dialog" aria-modal="true"' in chat
    assert 'drone-inline-cta' in chat and 'onClose={() => setPopup(null)}' not in chat.split("function DronePopup")[0]
    assert 'max-h-[calc(100vh-255px)]' not in chat
    assert '<textarea' in chat and 'chat-stop' in chat
    assert 'aria-live' in chat or 'role="status"' in chat
    assert 'JSON.parse(argsText)' in k4 and 'setArgErr' in k4
    assert '${BACKEND}/mcp/rpc' in k4
    assert 'safeParseJson' in audit and 'JSON.parse(s.output_json)' not in audit
    assert 'if (!res.ok)' in api and 'mine_id: MINE_ID' in api
    assert '...args, mine_id: MINE_ID' in api
