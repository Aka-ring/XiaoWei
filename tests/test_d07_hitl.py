"""D07 + HITL tests (ARCH §6.5 caps + §7.5 state machine)."""
import yaml
from kernel1_solver.schemas import SolveRequest
from kernel1_solver.executor import solve_event
from kernel2_diag.sop import d07_level
from kernel2_diag import red_lines as RL
from kernel2_diag.verifier import SlotOutput, verify
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def _anchor():
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["event"]["event_id"] == "PYHASALMI_catalog_7059_seismic_events_00001":
            return r
    raise AssertionError

def _rule():
    return yaml.safe_load(open(ROOT / "config/thresholds/pyhasalmi-v1.yaml", encoding="utf-8"))

def test_d07_high_candidate_on_anchor():
    r = _anchor()
    # P0 placeholder cap: e0 present but e0_calibrated=false -> UNCALIBRATED -> MEDIUM, HIGH forbidden
    sol = solve_event(SolveRequest(event=r["event"], ctx=r["ctx"]))
    assert sol.buckets["L"]["L-SD"].quality_flag == "UNCALIBRATED"
    level, reason = d07_level(sol, _rule())
    assert level == "MEDIUM", (level, reason)
    # calibrated path: same values but e0_calibrated=true -> HIGH candidate (still needs HITL approval)
    ctx_cal = dict(r["ctx"]); ctx_cal["e0_calibrated"] = True
    sol_cal = solve_event(SolveRequest(event=r["event"], ctx=ctx_cal))
    assert sol_cal.buckets["L"]["L-SD"].quality_flag == "OK_ASSUMED"
    level_cal, _ = d07_level(sol_cal, _rule())
    assert level_cal == "HIGH", (level_cal, sol_cal.buckets["L"]["L-SD"])

def test_d07_caps():
    # L-SD unavailable -> max LOW
    r = _anchor(); ctx = dict(r["ctx"]); ctx["e0"] = None; ctx["mu"] = None
    # mu=None kills E-VA -> L-DYN unavailable -> L-SD unavailable
    sol = solve_event(SolveRequest(event=r["event"], ctx=ctx))
    level, _ = d07_level(sol, _rule())
    assert level in ("LOW", "MEDIUM") and level != "HIGH"
    # e0 None but STATIC+DYN present -> UNCALIBRATED -> cap MEDIUM
    ctx2 = dict(r["ctx"]); ctx2["e0"] = None
    sol2 = solve_event(SolveRequest(event=r["event"], ctx=ctx2))
    assert sol2.buckets["L"]["L-SD"].quality_flag == "UNCALIBRATED"
    level2, _ = d07_level(sol2, _rule())
    assert level2 == "MEDIUM"

def test_verifier_grounding_and_no_level():
    r = _anchor()
    sol = solve_event(SolveRequest(event=r["event"], ctx=r["ctx"]))
    sd = sol.buckets["L"]["L-SD"]
    good = SlotOutput(slot="D05", observation="o", basis="L-SD + Li 2019",
                      explanation="e", uncertainty="u",
                      cited=[{"formula_id": "L-SD", "value": sd.value}])
    ok, _ = verify(sol, good)
    assert ok
    bad = SlotOutput(slot="D05", observation="o", basis="L-SD",
                     explanation="e", uncertainty="u",
                     cited=[{"formula_id": "L-SD", "value": float(sd.value) + 999}])
    ok2, _ = verify(sol, bad)
    assert not ok2

def test_hitl_dispatch_gate(tmp_path):
    import sqlite3
    db = str(tmp_path / "hitl.db")
    con = sqlite3.connect(db)
    con.executescript(open(ROOT / "store/schema.sql", encoding="utf-8").read())
    con.close()
    from kernel3_agent.hitl import create_task, decide, dispatch
    ap = create_task(db, "EVT-1", "hash123")
    try:
        dispatch(db, ap)
        raise AssertionError("must block before approve")
    except PermissionError:
        pass
    decide(db, ap, True, "chief")
    out = dispatch(db, ap)
    assert out["dispatched"] and out["approval_id"] == ap
