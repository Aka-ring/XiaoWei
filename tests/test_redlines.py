"""Redlines: mine_id / NaN-Inf / event-immutable / API gates (ARCH §9-10)."""
from __future__ import annotations
import math
import sqlite3
from pathlib import Path
from kernel1_solver.schemas import SolveRequest, Cell, EventSolution
from kernel2_diag.rag import search
from store.migrate import save_cells

ROOT = Path(__file__).resolve().parents[1]


def _anchor():
    import json
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["event"]["event_id"] == "PYHASALMI_catalog_7059_seismic_events_00001":
            return r
    raise AssertionError


def test_rag_requires_mine_id(tmp_path):
    db = str(tmp_path / "rag.db")
    con = sqlite3.connect(db)
    con.executescript(open(ROOT / "store/schema.sql", encoding="utf-8").read())
    con.close()
    try:
        search(db, "velocity", "", 5)
        raise AssertionError("must reject empty mine_id")
    except AssertionError as e:
        assert "mine_id" in str(e)


def test_cells_reject_nan_inf(tmp_path):
    from kernel1_solver.executor import solve_event
    r = _anchor()
    sol = solve_event(SolveRequest(event=r["event"], ctx=r["ctx"]))
    bad = sol.model_copy(deep=True)
    bad.buckets["L"]["L-SD"] = Cell(value=float("nan"), unit="-",
                                    quality_flag="OK_ASSUMED", method="x",
                                    formula_id="L-SD")
    try:
        save_cells(str(tmp_path / "c.db"), bad, "2026-11-08T00:00:00+00:00")
        raise AssertionError("must reject NaN")
    except ValueError as e:
        assert "NaN/Inf" in str(e)
    bad2 = sol.model_copy(deep=True)
    bad2.buckets["L"]["L-SD"] = Cell(value=float("inf"), unit="-",
                                     quality_flag="OK_ASSUMED", method="x",
                                     formula_id="L-SD")
    try:
        save_cells(str(tmp_path / "c2.db"), bad2, "2026-11-08T00:00:00+00:00")
        raise AssertionError("must reject Inf")
    except ValueError as e:
        assert "NaN/Inf" in str(e)


def test_event_immutable_and_no_default_mu():
    """event dict is never mutated by solve; mu=None must not fall back to 30GPa."""
    from kernel1_solver.executor import solve_event
    r = _anchor()
    before = dict(r["event"])
    ctx = dict(r["ctx"])
    ctx["mu"] = None
    sol = solve_event(SolveRequest(event=r["event"], ctx=ctx))
    assert r["event"] == before, "solve_event must not mutate event"
    assert sol.buckets["E"]["E-SIGA"].quality_flag == "UNAVAILABLE"
    assert sol.buckets["E"]["E-SIGA"].reason == "missing_mu"


def test_api_gates_mine_id_and_approval():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    r = c.get("/v1/windows/W60_real")
    assert r.status_code == 400, r.text
    r2 = c.post("/v1/rag/search", json={"query": "velocity"})
    assert r2.status_code == 400, r2.text
    r3 = c.post("/v1/hitl/approve", json={"approved": True})
    assert r3.status_code == 400, r3.text


def test_diagnose_true_chain_inline(tmp_path, monkeypatch):
    """诊断真链在隔离的服务层副本上执行, 不改动冻结只读物化快照。"""
    monkeypatch.setenv("SERVING_DB_PATH", str(tmp_path / "serving.sqlite"))
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    r = _anchor()
    resp = c.post("/v1/diagnose", json={"event": r["event"], "ctx": r["ctx"],
                                        "profile": "pyhasalmi-v1"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # P0 placeholder: e0 uncalibrated -> MEDIUM cap, HIGH forbidden
    assert body["level"] == "MEDIUM", body
    assert body["verifier"] == "verifier pass", body
    assert "L-SD" in body["slot"]["basis"], body
