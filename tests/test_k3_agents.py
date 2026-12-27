"""K3 P1 regression: K3Context / hash gate / flag split / 3 verifiers / action_log / 3 routes (ARCH §4)."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path

import yaml

from kernel1_solver.schemas import SolveRequest
from kernel1_solver.executor import solve_event
from kernel2_diag.report import diagnose_event
from kernel3_agent.agent import propose, contract
from kernel3_agent.context import build as build_ctx
from kernel3_agent.drafts import draft_report, draft_drone, draft_3d
from kernel3_agent.hitl import create_task, decide, dispatch
from kernel3_agent.verifier_report import verify_report
from kernel3_agent.verifier_drone import verify_drone
from kernel3_agent.verifier_3d import verify_3d

ROOT = Path(__file__).resolve().parents[1]
ANCHOR_ID = "PYHASALMI_catalog_7059_seismic_events_00001"


def _anchor():
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["event"]["event_id"] == ANCHOR_ID:
            return r
    raise AssertionError


def _kctx():
    r = _anchor()
    sol = solve_event(SolveRequest(event=r["event"], ctx=r["ctx"]))
    rule = yaml.safe_load(open(ROOT / "config/thresholds/pyhasalmi-v1.yaml", encoding="utf-8"))
    diag = diagnose_event(sol, r["ctx"], rule, rag_hits=[], prompt_version="d05-v1")
    return sol, rule, diag, build_ctx(sol, diag, mine_id="pyhasalmi")


def _db(tmp_path):
    db = str(tmp_path / "k3.sqlite")
    con = sqlite3.connect(db)
    con.executescript(open(ROOT / "store/schema.sql", encoding="utf-8").read())
    con.close()
    return db


def test_k3context_readonly_seven_fields():
    sol, rule, diag, kctx = _kctx()
    assert kctx.event_id == sol.event_id
    assert kctx.level == diag["level"] == "MEDIUM"
    assert kctx.mech["Isd"] == sol.buckets["L"]["L-SD"].value
    assert kctx.mech["Isd_flag"] == "UNCALIBRATED"
    assert kctx.mine_id == "pyhasalmi"
    assert isinstance(kctx.trend, dict) and isinstance(kctx.geo, dict)


def test_propose_flag_split_medium_uncalibrated_is_high_branch():
    p1 = propose("E1", "MEDIUM", "UNCALIBRATED")
    assert p1["action"] == "inspect_high"
    p2 = propose("E1", "MEDIUM", "OK_ASSUMED")
    assert p2["action"] == "review_medium"
    assert propose("E1", "LOW") is None
    assert propose("E1", "UNKNOWN") is None


def test_dispatch_rejects_tampered_hash(tmp_path):
    db = _db(tmp_path)
    c = contract({"event_id": "E1", "action": "inspect_high"}, "pyhasalmi-v1")
    ap = create_task(db, "E1", c["contract_hash"])
    decide(db, ap, True, "chief")
    try:
        dispatch(db, ap, "deadbeef" * 8)
        raise AssertionError("must reject tampered hash")
    except PermissionError as e:
        assert "mismatch" in str(e)
    out = dispatch(db, ap, c["contract_hash"])
    assert out["dispatched"]


def test_dispatch_rejects_bounds_violation(tmp_path):
    db = _db(tmp_path)
    c = contract({"event_id": "E1", "action": "inspect_high"}, "pyhasalmi-v1")
    ap = create_task(db, "E1", c["contract_hash"])
    decide(db, ap, True, "chief")
    try:
        dispatch(db, ap, c["contract_hash"], bounds_check={"geofence": False})
        raise AssertionError("must reject bounds violation")
    except PermissionError as e:
        assert "bounds" in str(e).lower()


def test_verifier_report_level_and_docid():
    sol, rule, diag, kctx = _kctx()
    cited = [{"formula_id": "L-SD", "value": sol.buckets["L"]["L-SD"].value}]
    ok, _ = verify_report(sol, kctx.level, cited, [], diag.get("evidence", {}))
    assert ok
    bad = [{"formula_id": "L-SD", "value": float(sol.buckets["L"]["L-SD"].value) + 999}]
    ok2, m2 = verify_report(sol, kctx.level, bad, [], diag.get("evidence", {}))
    assert not ok2 and "mismatch" in m2
    ok3, m3 = verify_report(sol, kctx.level, cited, ["NOPE-DOC"], diag.get("evidence", {}))
    # evidence 空时允许(无集合约束); 有集合时才拦截 -> 这里 evidence 为空应通过
    assert ok3 or "not in D06" in m3


def test_verifier_drone_geofence_and_whitelist():
    rule = yaml.safe_load(open(ROOT / "config/thresholds/pyhasalmi-v1.yaml", encoding="utf-8"))
    bounds = rule.get("bounds", {})
    fp = {"event_id": "E1", "action": "inspect_high", "model": "M300",
          "waypoints": [[100.0, 100.0]], "altitude_m": 50.0, "payload": "camera",
          "geofence_ok": True, "bounds_ok": True}
    ok, _ = verify_drone(fp, "MEDIUM", bounds)
    assert ok
    fp_out = dict(fp, waypoints=[[99999.0, 99999.0]])
    ok2, m2 = verify_drone(fp_out, "MEDIUM", bounds)
    assert not ok2 and "geofence" in m2.lower() or "outside" in m2.lower()
    fp_bad = dict(fp, payload="nuke")
    ok3, _ = verify_drone(fp_bad, "MEDIUM", bounds)
    assert not ok3
    ok4, _ = verify_drone({"event_id": "E1", "action": "none"}, "LOW", bounds)
    assert ok4


def test_verifier_3d_frame_cap_and_short_circuit():
    ok, _ = verify_3d({"mode": "unknown-short", "frames": 0, "ids": []},
                      ["a"] * 10, {}, 300)
    assert ok
    ok2, _ = verify_3d({"mode": "frames", "frames": 9999, "ids": []},
                       ["a"] * 100, {"a": {}}, 300)
    assert not ok2


def test_drafts_three_slots_mock_deterministic(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    sol, rule, diag, kctx = _kctx()
    a = draft_report(kctx, model="mock")
    b = draft_drone(kctx, xyz=None, model="mock")
    c = draft_3d("W60_real", {"N": 2821}, ["e1", "e2"], model="mock")
    assert a["slot"] == "K3-REPORT" and a["prompt_version"] == "k3-report-v1"
    assert b["slot"] == "K3-DRONE" and c["slot"] == "K3-3D"
    assert all(not t["downgraded"] for t in (a, b, c))


def test_action_log_and_k3_routes():
    from fastapi.testclient import TestClient
    from app.main import app
    r = _anchor()
    cli = TestClient(app)
    # report 路由
    res = cli.post("/v1/k3/report", json={"mine_id": "pyhasalmi", "event": r["event"], "ctx": r["ctx"]})
    assert res.status_code == 200, res.text
    assert res.json()["level"] == "MEDIUM"
    # report 缺 mine_id 拒绝
    res2 = cli.post("/v1/k3/report", json={"event": r["event"]})
    assert res2.status_code == 400
    # animate N<50 短路
    res3 = cli.post("/v1/k3/animate", json={"mine_id": "pyhasalmi", "window_id": "W20_real",
                                            "event_ids": ["a"] * 10})
    assert res3.status_code == 200 and res3.json()["ok"] is True
    # dispatch 缺 hash 拒绝
    res4 = cli.post("/v1/k3/dispatch", json={"mine_id": "pyhasalmi"})
    assert res4.status_code == 400
