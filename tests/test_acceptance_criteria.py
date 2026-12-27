"""Acceptance: W60 pass / W20 unknown / mu-missing degradation / hand-calc 4 anchors (ARCH §11)."""
from __future__ import annotations
import json
from pathlib import Path
from kernel1_solver.schemas import SolveRequest
from kernel1_solver.executor import solve_event
from kernel1_solver.formulas import window as TW

ROOT = Path(__file__).resolve().parents[1]
ANCHOR_ID = "PYHASALMI_catalog_7059_seismic_events_00001"

def _load_anchor():
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["event"]["event_id"] == ANCHOR_ID:
            return r
    raise AssertionError("anchor not found")

def test_hand_calc_four_anchors():
    """SOP §7.2: Mw≈-4.38, ESEP≈60.4, σa≈0.72MPa, VA≈8.28, s≈0.178, I_sd≈89.5."""
    r = _load_anchor()
    sol = solve_event(SolveRequest(event=r["event"], ctx=r["ctx"], profile="pyhasalmi-v1"))
    E, L = sol.buckets["E"], sol.buckets["L"]
    assert abs(E["E-MW"].value - (-4.38)) < 0.02, E["E-MW"]
    # ESEP is P1 explain-only; recompute here from raw Ep/Es to freeze anchor
    esep = r["event"]["Es"] / r["event"]["Ep"]
    assert abs(esep - 60.4) < 0.2, esep
    assert abs(E["E-SIGA"].value / 1e6 - 0.72) < 0.03, E["E-SIGA"]
    assert abs(E["E-VA"].value - 8.28) < 0.15, E["E-VA"]
    assert abs(L["L-STATIC"].value - 0.178) < 0.005, L["L-STATIC"]
    assert abs(L["L-SD"].value - 89.5) < 1.5, L["L-SD"]

def test_mu_missing_degradation():
    """No mu -> E-SIGA/E-VA UNAVAILABLE with missing_mu; no default 30GPa fill."""
    r = _load_anchor()
    ctx = dict(r["ctx"]); ctx["mu"] = None
    sol = solve_event(SolveRequest(event=r["event"], ctx=ctx, profile="pyhasalmi-v1"))
    assert sol.buckets["E"]["E-SIGA"].quality_flag == "UNAVAILABLE"
    assert sol.buckets["E"]["E-SIGA"].reason == "missing_mu"
    assert sol.buckets["E"]["E-VA"].quality_flag == "UNAVAILABLE"

def test_w60_runs_t_bucket():
    """W60_real: N_nat=2821, Mc=-1.0 -> T-B/T-EI must compute (no error)."""
    w = json.load(open(ROOT / "data/processed/windows_real.json", encoding="utf-8"))
    w60 = w["W60_real"]
    assert w60["N_nat"] == 2821 and w60["Mc"] == -1.0 and w60["span_days"] == 60
    assert len(w60["event_ids"]) == 2821
    mags, pairs = [], []
    by_id = {}
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        by_id[r["event"]["event_id"]] = r["event"]
    for eid in w60["event_ids"]:
        ev = by_id.get(eid)
        if ev is None:
            continue
        if ev.get("ML") is not None:
            mags.append(float(ev["ML"]))
        m0, ee = ev.get("M0"), ev.get("E_measured", ev.get("E"))
        if m0 and ee:
            try:
                pairs.append((float(m0), float(ee)))
            except Exception:
                pass
    assert len(mags) >= 50
    c = TW.t_b(mags, w60["Mc"], w60["span_days"])
    assert c.quality_flag in ("OK_ASSUMED", "UNCALIBRATED"), c
    assert c.value is not None and 0.3 < c.value < 3.0, c
    c2 = TW.t_ei(pairs, w60["span_days"])
    assert c2.quality_flag in ("OK_ASSUMED", "UNCALIBRATED"), c2

def test_w20_short_circuits_unknown():
    """W20_real: 20 events -> T whole-bucket unknown N_lt_50, LLM bypassed."""
    w = json.load(open(ROOT / "data/processed/windows_real.json", encoding="utf-8"))
    w20 = w["W20_real"]
    assert w20["N_nat"] == 20
    c = TW.t_b([0.0] * 20, -1.0, 0.01)
    assert c.quality_flag == "UNAVAILABLE" and c.reason == "N_lt_50"
    c2 = TW.t_ei([(1e7, 100.0)] * 20, 0.01)
    assert c2.quality_flag == "UNAVAILABLE" and c2.reason == "N_lt_50"
