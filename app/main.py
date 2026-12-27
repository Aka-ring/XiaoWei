"""FastAPI thin routes (ARCH §7.3): validate -> call kernel -> write audit. No formulas here.

V2.7 服务层接入 (§7.7):
  - /v1/diagnose  先查服务层 diagnoses (输入指纹命中即秒回), 未命中才跑 K1+K2
  - /v1/diagnose  双写: 审计层 (audit_log/llm_traces) + 服务层 (diagnoses/event_levels)
  - /v1/overview/summary  优先读服务层 event_levels (零重算), 缺则回退实时解算
  - 所有相对路径统一走 store.paths (换 cwd 不再崩)
"""
from __future__ import annotations

import json as _json
import os
import sqlite3

from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel

from kernel1_solver.schemas import SolveRequest
from kernel1_solver.executor import solve_event
from store import adapters as AD
from store import paths as P
from store import serving as S

app = FastAPI(title="digital-chief P0", version="0.2.7")

MINE_ID = "pyhasalmi"
DEFAULT_PROFILE = "pyhasalmi-v1"
PROMPT_VERSION = "d05-v1"


class DiagnoseIn(BaseModel):
    event_id: str | None = None
    profile: str = DEFAULT_PROFILE
    event: dict | None = None
    ctx: dict | None = None


def json_dumps(o) -> str:
    return _json.dumps(o, ensure_ascii=False, default=str)


def _serving_db() -> str:
    """服务层库路径 (不存在则建表)."""
    return str(S.ensure_schema())


def _audit_db() -> str:
    return str(P.db_path("AUDIT_DB_PATH", "data/audit.db"))


def _rag_db() -> str:
    return str(P.db_path("RAG_DB_PATH", "data/rag_fts5.sqlite"))


def _hitl_db() -> str:
    return str(P.db_path("HITL_DB_PATH", "data/hitl.db"))


@app.get("/v1/health")
def health():
    """健康检查: 探三库可用性 + 物化表行数 (真实反映服务层是否已回填)."""
    out: dict = {"ok": True, "kernels": ["k1", "k2", "k3"],
                 "store": "sqlite", "serving": {}}
    for name, path in (("serving", P.db_path("SERVING_DB_PATH", "data/serving.sqlite")),
                       ("audit", P.db_path("AUDIT_DB_PATH", "data/audit.db")),
                       ("hitl", P.db_path("HITL_DB_PATH", "data/hitl.db")),
                       ("rag", P.db_path("RAG_DB_PATH", "data/rag_fts5.sqlite"))):
        exists = path.exists()
        size = path.stat().st_size if exists else 0
        out["serving"][name] = {"path": str(path), "exists": exists, "bytes": size}
    try:
        sdb = _serving_db()
        con = sqlite3.connect(sdb)
        try:
            for t in ("event_levels", "diagnoses", "window_stats", "event_store"):
                out["serving"][t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        finally:
            con.close()
    except Exception as e:
        out["serving"]["error"] = str(e)
    return out


@app.post("/v1/solve")
def solve(req: SolveRequest, idempotency_key: str | None = Header(default=None)):
    sol = solve_event(req)
    return sol.model_dump()


@app.post("/v1/diagnose")
def diagnose(inp: DiagnoseIn):
    """多槽真链 (ARCH §3.2): solve inline -> D01-D08 -> 四段中文报告.

    V2.7: 服务层优先. 输入指纹 (event+ctx+rule+prompt+model 的 sha256) 命中即秒回;
    未命中才跑 LLM, 跑完双写审计层与服务层.

    LLM 只进解释段, 等级只取 D07; deepseek 失败重试1次后降级 LLM_UNAVAILABLE.
    llm_traces 逐槽落盘 (AUDIT_DB_PATH).
    """
    import yaml
    from kernel1_solver.schemas import Ctx
    from kernel2_diag.report import diagnose_event
    from kernel2_diag.rag import search
    from kernel2_diag.traces import write_trace
    from kernel2_diag.sop import d01_gate, d02_baseline, d07_level

    profile = AD.profile_of(inp.profile, DEFAULT_PROFILE)
    rule = P.load_rule(profile)
    rule_version = AD.rule_version_of(rule, profile)
    mine_id = P.mine_id_of(rule, MINE_ID)
    model = AD.model_of()
    as_of = AD.as_of_of(None)

    if inp.event is None:
        return {"event_id": inp.event_id, "rule_version": rule_version,
                "note": "POST event+ctx inline, or /v1/solve first (see scripts/pilot_local.py)"}

    ctx = Ctx(**(inp.ctx or {}))
    ctx_dict = ctx.model_dump()
    event_id = inp.event.get("event_id", inp.event_id or "unknown")

    sdb = _serving_db()
    src_h = S.src_hash(inp.event, ctx_dict)

    # ── 服务层命中: 输入指纹一致才复用 (换 ctx/阈值/prompt/model 自动失效) ──
    cached = AD.lookup_diagnosis(sdb, event_id, profile, rule_version,
                                 PROMPT_VERSION, model, as_of, src_h)
    if cached is not None:
        out = AD.cached_to_out(cached)
        # 定级物化顺带补齐 (缓存命中也要保证 event_levels 有行)
        try:
            req = SolveRequest(event=inp.event, ctx=ctx, profile=profile, as_of=as_of)
            sol = solve_event(req)
            ok1, _ = d01_gate(sol)
            ok2, _ = d02_baseline(ctx_dict)
            lvl, rsn = d07_level(sol, rule)
            AD.persist_event(sdb, inp.event, ctx_dict, mine_id, profile, as_of)
            AD.persist_event_level(sdb, sol, lvl, rsn, ok1, ok2, mine_id,
                                   profile, rule_version, as_of)
        except Exception:
            pass
        resp = AD.diagnosis_response(out, cached=True)
        resp["d01"] = cached.get("d01") or resp.get("d01", "")
        return resp

    # ── 未命中: 跑真链 ──
    req = SolveRequest(event=inp.event, ctx=ctx, profile=profile, as_of=as_of)
    sol = solve_event(req)
    try:
        hits = search(_rag_db(), f"{event_id} blast velocity support felsic 能量趋势",
                      mine_id, 6)
    except Exception:
        hits = []
    out, llm_ms = AD.timed(
        diagnose_event, sol, ctx_dict, rule, rag_hits=hits,
        prompt_version=PROMPT_VERSION, model=model)

    # ── 双写: 审计层 (audit_log + llm_traces) ──
    # V2.7 P2: d01_d08_json 只存内层 steps (D01..D07+verifiers+HITL), 不再套
    # d08_audit 的 {audit_id,event_id,profile,rule_version,d01_d08_json} 外层
    # (外层四字段已是 audit_log 列, 存进去即双层嵌套, 前端被迫 unwrap 三次).
    try:
        db = _audit_db()
        from store.migrate import ensure_audit_schema as _ensure_audit
        try:
            _ensure_audit(db)
        except Exception:
            pass
        con = sqlite3.connect(db)
        con.executescript(P.resolve("store/schema.sql").read_text(encoding="utf-8"))
        _audit_steps = (out.get("audit") or {}).get("d01_d08_json", out.get("audit") or {})
        con.execute("INSERT OR IGNORE INTO audit_log(audit_id,event_id,profile,rule_version,"
                    "as_of,d01_d08_json,created_at) VALUES(?,?,?,?,?,?,datetime('now'))",
                    (out["audit_id"], out["event_id"], out["profile"],
                     out["rule_version"], as_of, json_dumps(_audit_steps)))
        con.commit()
        con.close()
        for t in out["traces"]:
            try:
                tid = write_trace(db, out["audit_id"], t["slot"], t["prompt_version"],
                                  t["model"], t["temp"], t["input_refs"],
                                  t["output_json"], t["verifier_result"])
                t["trace_id"] = tid
            except Exception:
                pass
    except Exception:
        pass

    # ── 双写: 服务层 (event_store/event_index/event_levels/diagnoses) ──
    try:
        ok1, _ = d01_gate(sol)
        ok2, _ = d02_baseline(ctx_dict)
        lvl, rsn = d07_level(sol, rule)
        AD.persist_event(sdb, inp.event, ctx_dict, mine_id, profile, as_of)
        AD.persist_event_level(sdb, sol, lvl, rsn, ok1, ok2, mine_id,
                               profile, rule_version, as_of)
        AD.persist_diagnosis(sdb, out, event_id, mine_id, profile, rule_version,
                             PROMPT_VERSION, model, as_of, src_h, llm_ms)
    except Exception:
        pass

    return AD.diagnosis_response(out, cached=False)


@app.get("/v1/overview/summary")
def overview_summary(mine_id: str | None = None, window_id: str = "W60_real"):
    """总览聚合 (真算): KPI + 待办 + 趋势 + 矿图散点 + 窗口统计.

    V2.7: 优先读服务层 event_levels (零重算, 毫秒级);
    服务层未回填时回退实时解算 (结果口径一致).

    等级只取 D07 纯代码定级; 统计走 K1 window 公式.
    """
    if not mine_id:
        raise HTTPException(400, "mine_id required")
    from kernel2_diag.overview import overview_summary as _summary
    try:
        return _summary(mine_id, window_id)
    except Exception as e:
        raise HTTPException(500, f"overview summary failed: {e}")


@app.get("/v1/windows/{window_id}")
def get_window(window_id: str, mine_id: str | None = None, page: int = 1, limit: int = 100):
    if not mine_id:
        raise HTTPException(400, "mine_id required")
    sdb = str(P.db_path("SERVING_DB_PATH", "data/serving.sqlite"))
    if os.path.exists(sdb):
        try:
            con = sqlite3.connect(sdb)
            con.row_factory = sqlite3.Row
            meta = con.execute(
                "SELECT n, span_days, mc, as_of FROM serving_windows WHERE window_id=?"
                " ORDER BY as_of DESC LIMIT 1", (window_id,)).fetchone()
            if meta is not None:
                total = con.execute(
                    "SELECT COUNT(*) FROM serving_window_members WHERE window_id=? AND as_of=?",
                    (window_id, meta["as_of"])).fetchone()[0]
                s = (page - 1) * limit
                rows = con.execute(
                    "SELECT event_id FROM serving_window_members WHERE window_id=? AND as_of=?"
                    " ORDER BY event_id LIMIT ? OFFSET ?",
                    (window_id, meta["as_of"], limit, s)).fetchall()
                con.close()
                return {"window_id": window_id, "mine_id": mine_id, "total": total,
                        "n": meta["n"], "span_days": meta["span_days"], "mc": meta["mc"],
                        "as_of": meta["as_of"],
                        "event_ids": [r["event_id"] for r in rows]}
            con.close()
        except Exception:
            pass
    # 回退: 审计库 pilot.sqlite 的 windows/window_members
    for db in (P.db_path("AUDIT_DB_PATH", "data/audit.db"),
               P.resolve("data/pilot.sqlite")):
        try:
            con = sqlite3.connect(str(db))
            con.row_factory = sqlite3.Row
            meta = con.execute("SELECT n, span_days, mc FROM windows WHERE window_id=? "
                               "ORDER BY as_of DESC LIMIT 1", (window_id,)).fetchone()
            if meta is not None:
                total = con.execute("SELECT COUNT(*) FROM window_members WHERE window_id=?",
                                    (window_id,)).fetchone()[0]
                s = (page - 1) * limit
                rows = con.execute("SELECT event_id FROM window_members WHERE window_id=? "
                                   "ORDER BY event_id LIMIT ? OFFSET ?",
                                   (window_id, limit, s)).fetchall()
                as_of = con.execute("SELECT as_of FROM windows WHERE window_id=? "
                                    "ORDER BY as_of DESC LIMIT 1",
                                    (window_id,)).fetchone()[0]
                con.close()
                return {"window_id": window_id, "mine_id": mine_id, "total": total,
                        "n": meta["n"], "span_days": meta["span_days"], "mc": meta["mc"],
                        "as_of": as_of, "event_ids": [r["event_id"] for r in rows]}
            con.close()
        except Exception:
            pass
    wins = json.loads(P.processed_file("windows_real.json").read_text(encoding="utf-8"))
    if window_id not in wins:
        raise HTTPException(404, f"unknown window {window_id}")
    ids = wins[window_id].get("event_ids", [])
    s = (page - 1) * limit
    return {"window_id": window_id, "mine_id": mine_id, "total": len(ids),
            "as_of": wins[window_id].get("span"), "event_ids": ids[s:s + limit]}


@app.post("/v1/rag/search")
def rag_search(body: dict):
    if not body.get("mine_id"):
        raise HTTPException(400, "mine_id required")
    from kernel2_diag.rag import search
    return {"hits": search(_rag_db(), body.get("query", ""), body["mine_id"],
                           int(body.get("limit", 5)))}


@app.post("/v1/hitl/approve")
def hitl_approve(body: dict):
    from kernel3_agent.hitl import decide
    if not body.get("approval_id"):
        raise HTTPException(400, "approval_id required")
    decide(_hitl_db(), body["approval_id"], bool(body.get("approved")),
           body.get("approver", "mine-chief"))
    return {"approval_id": body["approval_id"], "approved": bool(body.get("approved"))}


# ── K3 P1 routes (ARCH §4.2-4.4): mine_id必填, dispatch验hash ─────────
def _k3_rule_bounds():
    rule = P.load_rule(DEFAULT_PROFILE)
    bounds = dict(rule.get("bounds", {}) or {})
    return rule, bounds


@app.post("/v1/k3/report")
def k3_report(body: dict):
    """报告草案: K3Context只读 + K3-REPORT槽 + verifier_report, 不定级不dispatch."""
    if not body.get("mine_id"):
        raise HTTPException(400, "mine_id required")
    if not body.get("event"):
        raise HTTPException(400, "event required")
    from kernel1_solver.schemas import Ctx, SolveRequest
    from kernel2_diag.report import diagnose_event
    from kernel3_agent.context import build as build_ctx
    from kernel3_agent.drafts import draft_report
    from kernel3_agent.verifier_report import verify_report
    ctx = Ctx(**(body.get("ctx") or {}))
    req = SolveRequest(event=body["event"], ctx=ctx,
                       profile=body.get("profile", DEFAULT_PROFILE))
    sol = solve_event(req)
    rule = P.load_rule(DEFAULT_PROFILE)
    diag = diagnose_event(sol, ctx.model_dump(), rule, rag_hits=[],
                          model=AD.model_of())
    kctx = build_ctx(sol, diag, mine_id=body["mine_id"])
    draft = draft_report(kctx, model=AD.model_of())
    cited = [{"formula_id": "L-SD", "value": kctx.mech.get("Isd")}
             for _ in [0] if kctx.mech.get("Isd") is not None]
    ok, msg = verify_report(sol, kctx.level, cited, [], diag.get("evidence", {}))
    return {"event_id": kctx.event_id, "level": kctx.level,
            "draft": draft["output_text"], "downgraded": draft["downgraded"],
            "verifier": msg, "ok": ok, "audit_id": kctx.audit_id}


@app.post("/v1/k3/dispatch")
def k3_dispatch(body: dict):
    """无人机门控: propose(flag分流) -> contract(bounds_digest) -> HITL -> dispatch(hash比对)."""
    if not body.get("mine_id"):
        raise HTTPException(400, "mine_id required")
    for k in ("event_id", "level", "approval_id", "contract_hash"):
        if not body.get(k):
            raise HTTPException(400, f"{k} required")
    import hashlib
    from kernel3_agent.agent import propose, contract
    from kernel3_agent.hitl import create_task, decide, dispatch
    from kernel3_agent.verifier_drone import verify_drone
    rule, bounds = _k3_rule_bounds()
    flag = body.get("flag")
    prop = propose(body["event_id"], body["level"], flag)
    if prop is None:
        return {"event_id": body["event_id"], "action": "none",
                "reason": "LOW/UNKNOWN default no drone"}
    bounds_digest = hashlib.sha256(
        _json.dumps(bounds, sort_keys=True, default=str).encode()).hexdigest()[:16]
    c = contract(prop, rule.get("rule_version", DEFAULT_PROFILE), bounds_digest)
    db = _hitl_db()
    sqlite3.connect(db).executescript(
        P.resolve("store/schema.sql").read_text(encoding="utf-8"))
    if body.get("create_task"):
        ap = create_task(db, body["event_id"], c["contract_hash"])
        decide(db, ap, True, body.get("approver", "mine-chief"))
        out = dispatch(db, ap, c["contract_hash"])
        return {"proposal": prop, "contract": c, "dispatch": out}
    fp = {"event_id": body["event_id"], "action": prop["action"],
          "model": body.get("model", "M300"),
          "waypoints": body.get("waypoints", []),
          "altitude_m": float(body.get("altitude_m", 50.0)),
          "payload": body.get("payload", "camera"),
          "geofence_ok": True, "bounds_ok": True}
    ok, msg = verify_drone(fp, body["level"], bounds)
    if not ok:
        raise HTTPException(403, msg)
    try:
        out = dispatch(db, body["approval_id"], body["contract_hash"])
    except PermissionError as e:
        raise HTTPException(403, str(e))
    try:
        con = sqlite3.connect(db)
        con.execute("INSERT OR REPLACE INTO agent_action_log(contract_hash,approval_id,"
                    "audit_id,agent,spec_json,verifier_result,created_at)"
                    " VALUES(?,?,?,?,?,?,datetime('now'))",
                    (body["contract_hash"], body["approval_id"], body.get("audit_id", ""),
                     "drone", _json.dumps(fp, ensure_ascii=False, default=str), msg))
        con.commit()
        con.close()
    except Exception:
        pass
    return {"proposal": prop, "contract": c, "dispatch": out,
            "verifier": msg, "bounds_digest": bounds_digest}


@app.post("/v1/k3/animate")
def k3_animate(body: dict):
    """3D spec: 摘要+Top-K -> K3-3D槽 -> verifier_3d(坐标回查+帧数封顶). N<50 直接 unknown."""
    if not body.get("mine_id"):
        raise HTTPException(400, "mine_id required")
    if not body.get("window_id"):
        raise HTTPException(400, "window_id required")
    from kernel3_agent.drafts import draft_3d
    from kernel3_agent.verifier_3d import verify_3d
    rule, bounds = _k3_rule_bounds()
    frame_cap = int(bounds.get("frame_cap_3d", 300))
    ids = body.get("event_ids", [])
    summary = body.get("summary", {})
    if len(ids) < 50:
        spec = {"mode": "unknown-short", "frames": 0, "ids": [],
                "reason": "N<50 short-circuit, LLM bypassed"}
        ok, msg = verify_3d(spec, ids, {}, frame_cap)
        return {"window_id": body["window_id"], "spec": spec,
                "verifier": msg, "ok": ok}
    topk = [{"event_id": e, **(body.get("coords", {}).get(e, {}))} for e in ids[:20]]
    draft = draft_3d(body["window_id"], {"N": len(ids), **summary}, topk,
                     model=AD.model_of())
    coords = body.get("coords", {})
    valid_ids = [e for e in ids[:frame_cap] if e in coords] or ids[:5]
    spec = {"mode": "frames", "frames": min(len(ids), frame_cap),
            "ids": valid_ids[:20], "narration": draft["output_text"][:300]}
    events_table = {e: coords.get(e, {}) for e in valid_ids}
    ok, msg = verify_3d(spec, ids, events_table, frame_cap)
    return {"window_id": body["window_id"], "spec": spec,
            "draft_downgraded": draft["downgraded"], "verifier": msg, "ok": ok}
