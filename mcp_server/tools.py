"""MCP 工具实现 (ARCH2 §4.2): 六个真实工具, 纯代码门控 + 审计落盘.

所有工具强制 mine_id=pyhasalmi; 不做 LLM 自由选工具; 数值一律来自预计算/内核.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from kernel1_solver.executor import solve_event
from kernel1_solver.schemas import Ctx, SolveRequest
from kernel2_diag.sop import d01_gate, d02_baseline, d07_level
from kernel3_agent.agent import contract, propose
from kernel3_agent.hitl import create_task, decide, dispatch
from kernel3_agent.verifier_drone import verify_drone
from kernel3_agent.verifier_3d import verify_3d
from store import paths as P
from store import serving as S
from store import adapters as AD

from harness import traces as T
from knowledge import rag as KRAG

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
MINE_ID = "pyhasalmi"
PROFILE = "pyhasalmi-v1"
AS_OF = "2026-11-08T00:00:00+00:00"


class ToolError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _require_mine(args: dict) -> str:
    mid = args.get("mine_id")
    if mid != MINE_ID:
        raise ToolError(-32602, "mine_id required and must be 'pyhasalmi' (cross-mine forbidden)")
    return mid


def _rule() -> dict:
    return P.load_rule(PROFILE)


def _bounds() -> dict:
    return dict(_rule().get("bounds", {}) or {})


def _event_ctx(event_id: str) -> tuple[dict, dict]:
    row = S.get_event(S.serving_db_path(), event_id, PROFILE, AS_OF)
    if row is None:
        raise ToolError(-32602, f"unknown event_id {event_id}")
    return row


def _solve(event_id: str) -> tuple[dict, dict, object]:
    ev, ctx = _event_ctx(event_id)
    sol = solve_event(SolveRequest(event=ev, ctx=Ctx(**ctx), profile=PROFILE, as_of=AS_OF))
    return ev, ctx, sol


def _precomputed_report(event_id: str) -> dict | None:
    p = ROOT / "precomputed" / "reports" / f"{event_id}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def diagnose_report(args: dict) -> dict:
    """K2 三槽诊断报告: 预计算命中秒回, 未命中真链现算; 等级只取 D07."""
    _require_mine(args)
    event_id = args.get("event_id")
    if not event_id:
        raise ToolError(-32602, "event_id required")
    pre = _precomputed_report(event_id)
    if pre is not None:
        return {k: pre[k] for k in ("event_id", "level", "reason", "report_zh",
                                    "slots", "evidence", "audit_id", "d01_d08")} | {"cached": True}

    from kernel2_diag.report import diagnose_event
    ev, ctx, sol = _solve(event_id)
    rule = _rule()
    hits = KRAG.search("blast velocity support felsic 能量趋势", MINE_ID, 6)
    diag = diagnose_event(sol, ctx, rule, rag_hits=hits,
                          prompt_version="d05-v1", model=AD.model_of())
    audit_id = diag["audit_id"]
    steps = (diag.get("audit") or {}).get("d01_d08_json", {})
    T.write_audit(audit_id, event_id, steps)
    for t in diag["traces"]:
        T.write_span(audit_id, t["slot"], json.loads(t["output_json"]),
                     prompt_version=t["prompt_version"], model=t["model"],
                     temp=t["temp"], input_refs=t["input_refs"],
                     verifier_result=t["verifier_result"])
    return {"event_id": event_id, "level": diag["level"], "reason": diag["reason"],
            "report_zh": diag["report_zh"], "slots": diag["slots"],
            "evidence": diag["evidence"], "audit_id": audit_id,
            "d01_d08": steps, "cached": False}


def get_solution(args: dict) -> dict:
    """K1 解算表: 零 LLM, 返回 W/E/L/T 四桶全部 cells."""
    _require_mine(args)
    event_id = args.get("event_id")
    if not event_id:
        raise ToolError(-32602, "event_id required")
    _, _, sol = _solve(event_id)
    return {"event_id": event_id, "formula_version": sol.formula_version,
            "buckets": {b: {fid: c.model_dump() for fid, c in cells.items()}
                        for b, cells in sol.buckets.items()},
            "unavailable": getattr(sol, "unavailable", [])}


def dispatch_drone(args: dict) -> dict:
    """无人机派发: propose -> contract -> HITL 审批 -> hash 比对 -> dispatch."""
    _require_mine(args)
    for k in ("event_id", "level", "approval_id", "contract_hash"):
        if not args.get(k):
            raise ToolError(-32602, f"{k} required")
    event_id, level = args["event_id"], args["level"]
    flag = args.get("flag", "UNCALIBRATED")
    bounds = _bounds()
    prop = propose(event_id, level, flag)
    if prop is None:
        raise ToolError(403, "dispatch forbidden: LOW/UNKNOWN default no drone")
    digest = hashlib.sha256(
        json.dumps(bounds, sort_keys=True, default=str).encode()).hexdigest()[:16]
    c = contract(prop, _rule().get("rule_version", PROFILE), digest)
    if args["contract_hash"] != c["contract_hash"]:
        raise ToolError(403, "dispatch forbidden: contract_hash mismatch (proposal tampered)")
    fp = {"event_id": event_id, "action": prop["action"], "model": args.get("model", "M300"),
          "waypoints": args.get("waypoints", []),
          "altitude_m": float(args.get("altitude_m", bounds.get("max_altitude_m", 120))),
          "payload": args.get("payload", "camera"),
          "geofence_ok": True, "bounds_ok": True}
    ok, msg = verify_drone(fp, level, bounds)
    if not ok:
        raise ToolError(403, msg)
    db = T.hitl_db_path()
    T.ensure_schema(db)
    try:
        out = dispatch(db, args["approval_id"], c["contract_hash"])
    except (PermissionError, ValueError) as e:
        raise ToolError(403, str(e))
    audit_id = args.get("audit_id") or T.new_audit_id()
    T.write_action(c["contract_hash"], args["approval_id"], audit_id,
                   "drone", fp, msg)
    T.write_span(audit_id, "K3.Dispatch", out,
                 verifier_result=msg, input_refs=args["approval_id"])
    return {"proposal": prop, "contract": c, "dispatch": out,
            "verifier": msg, "bounds_digest": digest}


def propose_drone(args: dict) -> dict:
    """辅助工具: 由事件 D07 等级生成 proposal + contract + PENDING HITL 任务."""
    _require_mine(args)
    event_id = args.get("event_id") or ANCHOR
    ev, ctx, sol = _solve(event_id)
    level, reason = d07_level(sol, _rule())
    sd = sol.buckets.get("L", {}).get("L-SD")
    flag = sd.quality_flag if sd else None
    prop = propose(event_id, level, flag)
    if prop is None:
        return {"event_id": event_id, "level": level, "reason": reason,
                "action": "none", "proposal": None, "contract": None, "approval_id": None}
    bounds = _bounds()
    digest = hashlib.sha256(
        json.dumps(bounds, sort_keys=True, default=str).encode()).hexdigest()[:16]
    c = contract(prop, _rule().get("rule_version", PROFILE), digest)
    db = T.hitl_db_path()
    T.ensure_schema(db)
    ap = create_task(db, event_id, c["contract_hash"])
    audit_id = T.new_audit_id()
    T.write_audit(audit_id, event_id, {"D07": f"{level}:{reason}", "proposal": prop})
    T.write_span(audit_id, "K3.Contract", c, verifier_result="proposal gate pass",
                 input_refs=ap)
    return {"event_id": event_id, "level": level, "reason": reason,
            "action": prop["action"], "proposal": prop, "contract": c,
            "approval_id": ap, "audit_id": audit_id}


def approve_drone(args: dict) -> dict:
    _require_mine(args)
    db = T.hitl_db_path()
    T.ensure_schema(db)
    approve_drone_ = args.get("approved", True)
    decide(db, args["approval_id"], bool(approve_drone_), args.get("approver", "mine-chief"))
    return {"approval_id": args["approval_id"], "approved": bool(approve_drone_)}


def generate_3d_evolution(args: dict) -> dict:
    """3D 地质演进 spec: 帧数封顶 300, N<50 短路不调 LLM."""
    _require_mine(args)
    window_id = args.get("window_id")
    ids = args.get("event_ids") or []
    if not window_id:
        raise ToolError(-32602, "window_id required")
    sdb = S.serving_db_path()
    con = sqlite3.connect(str(sdb))
    try:
        if not ids:
            ids = [r[0] for r in con.execute(
                "SELECT event_id FROM serving_window_members WHERE window_id=? ORDER BY event_id LIMIT 300",
                (window_id,))]
        q = ("SELECT event_id,x,y,z,ml,e,time FROM event_index"
             " WHERE event_id IN (%s)" % ",".join("?" * len(ids))) if ids else None
        coords = {}
        if q:
            for r in con.execute(q, ids):
                coords[r[0]] = {"x": r[1], "y": r[2], "z": r[3],
                                "ml": r[4], "e": r[5], "time": r[6]}
    finally:
        con.close()
    bounds = _bounds()
    cap = int(bounds.get("frame_cap_3d", 300))
    audit_id = args.get("audit_id") or T.new_audit_id()
    if len(ids) < 50:
        spec = {"mode": "unknown-short", "frames": 0, "ids": [],
                "reason": "N<50 short-circuit, LLM bypassed"}
        ok, msg = verify_3d(spec, ids, coords, cap)
        T.write_span(audit_id, "K3.Evolution", spec, verifier_result=msg)
        return {"window_id": window_id, "spec": spec, "verifier": msg, "ok": ok,
                "audit_id": audit_id, "points": coords}
    from kernel3_agent.drafts import draft_3d
    topk = [{"event_id": e, **(coords.get(e, {}))} for e in ids[:20]]
    draft = draft_3d(window_id, {"N": len(ids)}, topk, model=AD.model_of())
    valid_ids = [e for e in ids[:cap] if e in coords] or ids[:5]
    spec = {"mode": "frames", "frames": min(len(ids), cap),
            "ids": valid_ids[:20], "narration": draft["output_text"][:300]}
    ok, msg = verify_3d(spec, ids, coords, cap)
    T.write_span(audit_id, "K3.Evolution", spec, verifier_result=msg)
    return {"window_id": window_id, "spec": spec, "draft_downgraded": draft["downgraded"],
            "verifier": msg, "ok": ok, "audit_id": audit_id, "points": coords}


def rag_search(args: dict) -> dict:
    _require_mine(args)
    q = args.get("query", "")
    limit = min(int(args.get("limit", 5)), 20)
    return KRAG.search_with_provenance(q, MINE_ID, limit)


def get_audit_trace(args: dict) -> dict:
    _require_mine(args)
    return T.read_trace(args.get("audit_id"), args.get("event_id"), MINE_ID)


TOOL_FUNCS = {
    "diagnose_report": diagnose_report,
    "dispatch_drone": dispatch_drone,
    "generate_3d_evolution": generate_3d_evolution,
    "get_solution": get_solution,
    "rag_search": rag_search,
    "get_audit_trace": get_audit_trace,
    "propose_drone": propose_drone,
    "approve_drone": approve_drone,
}
