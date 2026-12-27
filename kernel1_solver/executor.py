"""K1 executor: 21-formula order W-* → E-* → L-* (T-* window-level via window.py)."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from kernel1_solver.schemas import SolveRequest, EventSolution, Cell
from kernel1_solver.formulas import waveform as W
from kernel1_solver.formulas import source as S
from kernel1_solver.formulas import li_xibing as L


def _load_ref_table(ref: str | None) -> dict | None:
    if not ref:
        return None
    try:
        p = Path(ref)
        if not p.is_absolute():
            p = Path(__file__).resolve().parents[1] / ref
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def solve_event(req: SolveRequest, wave_stats: dict | None = None) -> EventSolution:
    ev = req.event
    ctx = req.ctx
    if wave_stats is None:
        wave_stats = _load_ref_table(req.wave_stats_ref)
    # None -> waveform.resolve_wave_stats falls back to default data/processed/wave_stats.json
    as_of = req.as_of or datetime.now(timezone.utc).isoformat()
    buckets: dict[str, dict[str, Cell]] = {"W": {}, "E": {}, "L": {}}
    unavailable: list[dict[str, str]] = []

    def put(bucket: str, cell: Cell):
        buckets[bucket][cell.formula_id] = cell
        if cell.quality_flag == "UNAVAILABLE":
            unavailable.append({"formula_id": cell.formula_id, "reason": cell.reason or "unavailable"})

    put("W", W.w_snr(ev, wave_stats))
    c_m0 = S.e_m0(ev, ctx.mu); put("E", c_m0)
    m0v = c_m0.value if isinstance(c_m0.value, (int, float)) else None
    c_mw = S.e_mw(m0v); put("E", c_mw)
    mwv = c_mw.value if isinstance(c_mw.value, (int, float)) else None
    put("W", W.w_pga(ev, wave_stats))
    c_fdom = W.w_fdom(ev, wave_stats); put("W", c_fdom)
    put("E", S.e_p(ev, ctx.mu))
    c_e = S.e_e(ev); put("E", c_e)
    ev_ = c_e.value if isinstance(c_e.value, (int, float)) else None
    c_me = S.e_me(ev_); put("E", c_me)
    mev = c_me.value if isinstance(c_me.value, (int, float)) else None
    put("E", S.e_dme(mev, mwv))
    put("E", S.e_siga(ev_, m0v, ctx.mu))
    c_va = S.e_va(m0v, ev_, ctx.mu); put("E", c_va)
    vav = c_va.value if isinstance(c_va.value, (int, float)) else None
    # E-DSIG: prefer W-FDOM measured fE, fallback catalog f0
    f0v = c_fdom.value if isinstance(c_fdom.value, (int, float)) else ev.get("f0")
    f0_src = ("W-FDOM" if isinstance(c_fdom.value, (int, float)) and c_fdom.quality_flag == "OK_MEASURED"
              else "catalog.f0")
    put("E", S.e_dsig(m0v, f0v, ctx.vs, f0_src))
    put("E", S.e_esep(ev))
    c_s = L.l_static(ctx.sigma_static, ctx.sigma_c); put("L", c_s)
    sv = c_s.value if isinstance(c_s.value, (int, float)) else None
    c_dyn = L.l_dyn(ev_, vav); put("L", c_dyn)
    dynv = c_dyn.value if isinstance(c_dyn.value, (int, float)) else None
    put("L", L.l_sd(sv, dynv, ctx.e0, ctx.e0_calibrated))
    put("L", L.l_retain(ctx.lithology))

    return EventSolution(event_id=str(ev.get("event_id", "")), profile=req.profile,
                         as_of=as_of, buckets=buckets, unavailable=unavailable)
