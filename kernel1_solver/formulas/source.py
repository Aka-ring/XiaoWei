"""K1 formulas: source E-* (ARCH §6.2 frozen, P0 subset). Pure python, zero LLM."""
from __future__ import annotations
import math
from kernel1_solver.schemas import Cell


def e_m0(event: dict, mu: float | None) -> Cell:
    m0 = event.get("M0")
    pot = event.get("potency")
    if m0 is not None:
        try:
            return Cell(value=float(m0), unit="N.m", quality_flag="OK_MEASURED",
                        method="catalog.M0 direct (mu not needed)", assumption=None, formula_id="E-M0")
        except Exception:
            pass
    if pot is not None and mu is not None:
        return Cell(value=float(mu) * float(pot), unit="N.m", quality_flag="OK_ASSUMED",
                    method="M0=mu*P", assumption="potency*mu", formula_id="E-M0")
    return Cell(value=None, unit="N.m", quality_flag="UNAVAILABLE", method="E-M0",
                formula_id="E-M0", reason="missing_mu" if mu is None else "missing_P_M0")


def e_mw(m0_val: float | None) -> Cell:
    if m0_val is not None and m0_val > 0:
        mw = 2.0 / 3.0 * math.log10(m0_val) - 9.1
        return Cell(value=mw, unit="-", quality_flag="OK_MEASURED",
                    method="Mw=2/3*log10(M0)-9.1 (M0 in N.m)", formula_id="E-MW")
    return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-MW",
                formula_id="E-MW", reason="missing_M0")


def e_e(event: dict) -> Cell:
    # measured only: E_measured / E / Ep+Es. No empirical logE-M backfill.
    for k in ("E_measured", "E", "e"):
        if event.get(k) is not None:
            return Cell(value=float(event[k]), unit="J", quality_flag="OK_MEASURED",
                        method=f"catalog.{k} measured", formula_id="E-E")
    ep, es = event.get("Ep"), event.get("Es")
    if ep is not None and es is not None:
        return Cell(value=float(ep) + float(es), unit="J", quality_flag="OK_MEASURED",
                    method="E=Ep+Es spectral integral", formula_id="E-E")
    return Cell(value=None, unit="J", quality_flag="UNAVAILABLE", method="E-E",
                formula_id="E-E", reason="missing_E")


def e_p(event: dict, mu: float | None) -> Cell:
    """E-P 势 P (m3): 上游直给 potency；无则 P=M0/mu 反推但标记 OK_ASSUMED。"""
    pot = event.get("potency")
    if pot is not None:
        try:
            return Cell(value=float(pot), unit="m3", quality_flag="OK_MEASURED",
                        method="catalog.potency direct", assumption=None, formula_id="E-P")
        except Exception:
            pass
    m0 = event.get("M0")
    if m0 is not None and mu is not None:
        try:
            if float(mu) == 0:
                raise ValueError("bad mu")
            return Cell(value=float(m0) / float(mu), unit="m3", quality_flag="OK_ASSUMED",
                        method="P=M0/mu back-calc (no direct potency)", assumption="M0/mu reverse",
                        formula_id="E-P")
        except Exception:
            pass
    return Cell(value=None, unit="m3", quality_flag="UNAVAILABLE", method="E-P",
                formula_id="E-P", reason="missing_mu" if mu is None else "missing_P_M0")


def e_me(e_val: float | None) -> Cell:
    """E-ME 能量震级 Me=2/3*log10(E)-2.9 (E in J, Choy-Boatwright 1995)."""
    if e_val is not None:
        try:
            if float(e_val) > 0:
                me = 2.0 / 3.0 * math.log10(float(e_val)) - 2.9
                return Cell(value=me, unit="-", quality_flag="OK_MEASURED",
                            method="Me=2/3*log10(E)-2.9 (E in J)", formula_id="E-ME")
        except Exception:
            pass
    return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-ME",
                formula_id="E-ME", reason="missing_E")


def e_dme(me_val: float | None, mw_val: float | None) -> Cell:
    """E-DME 体制差 ΔM=Me-Mw (定性, 本矿重标前仅解释参考)."""
    if me_val is not None and mw_val is not None:
        try:
            return Cell(value=float(me_val) - float(mw_val), unit="-",
                        quality_flag="OK_ASSUMED",
                        method="dM=Me-Mw (Choy-Boatwright; Bormann-Di Giacomo)",
                        assumption="REF explain-only, needs per-mine recalibration",
                        formula_id="E-DME")
        except Exception:
            pass
    reason = "missing_E" if me_val is None else "missing_M0"
    return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-DME",
                formula_id="E-DME", reason=reason)


def e_dsig(m0_val: float | None, f0_hz: float | None, vs: float | None,
           f0_src: str = "catalog.f0") -> Cell:
    """E-DSIG Brune 圆源应力降 Δσ=7/16*M0/r^3, r=0.32*vs/f0 (REF 仅佐证, f0^3 立方放大).

    门控: 缺 M0/vs/f0 -> UNAVAILABLE; f0 越界 (<=0 或 > Nyquist 代理) -> UNCALIBRATED.
    永不单独立级, 必须与 SIGA 配对 (ARCH §6.1.1).
    """
    if m0_val is None or not isinstance(m0_val, (int, float)) or m0_val <= 0:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-DSIG",
                    formula_id="E-DSIG", reason="missing_M0")
    if vs is None:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-DSIG",
                    formula_id="E-DSIG", reason="missing_vs")
    if f0_hz is None:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-DSIG",
                    formula_id="E-DSIG", reason="missing_f0")
    try:
        f0, v = float(f0_hz), float(vs)
        if not (f0 > 0 and v > 0):
            return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-DSIG",
                        formula_id="E-DSIG", reason="bad_f0_vs")
        # 频带边缘代理: f0 < 1Hz 或 > 3000Hz (fs=6000 Nyquist) 标 UNCALIBRATED
        r = 0.32 * v / f0
        dsig = 7.0 / 16.0 * float(m0_val) / (r ** 3)
        if f0 < 1.0 or f0 > 3000.0:
            return Cell(value=dsig, unit="Pa", quality_flag="UNCALIBRATED",
                        method=f"Brune 7/16*M0/r^3 r=0.32*vs/f0 ({f0_src})",
                        assumption="f0 at band edge, r^3 cubic error",
                        formula_id="E-DSIG", reason="f0_band_edge")
        return Cell(value=dsig, unit="Pa", quality_flag="OK_ASSUMED",
                    method=f"Brune 7/16*M0/r^3 r=0.32*vs/f0 ({f0_src})",
                    assumption="Brune circular REF, pair with SIGA, never standalone",
                    formula_id="E-DSIG")
    except Exception:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-DSIG",
                    formula_id="E-DSIG", reason="bad_f0_vs")


def e_esep(event: dict, n_stations_min: int = 6) -> Cell:
    """E-ESEP 机制比 Es/Ep: 台数<n_stations_min -> UNCALIBRATED 不独立级 (Morkel 2019)."""
    ep, es = event.get("Ep"), event.get("Es")
    if ep is None or es is None:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-ESEP",
                    formula_id="E-ESEP", reason="missing_Ep_Es")
    try:
        if float(ep) == 0:
            return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-ESEP",
                        formula_id="E-ESEP", reason="bad_Ep")
        ratio = float(es) / float(ep)
    except Exception:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="E-ESEP",
                    formula_id="E-ESEP", reason="bad_Ep_Es")
    n = event.get("n_stations")
    try:
        n_int = int(float(n)) if n is not None else 0
    except Exception:
        n_int = 0
    if n_int < n_stations_min:
        return Cell(value=ratio, unit="-", quality_flag="UNCALIBRATED",
                    method="Es/Ep (Gibowicz-Kijko; Morkel 2019)",
                    assumption=f"n_stations={n_int}<{n_stations_min}, processing-drift, explain-only",
                    formula_id="E-ESEP", reason="stations_lt_6")
    return Cell(value=ratio, unit="-", quality_flag="OK_ASSUMED",
                method="Es/Ep (Gibowicz-Kijko 1994; Morkel 2019)",
                assumption="REF explain-only, thresholds conflict, never standalone",
                formula_id="E-ESEP")


def e_siga(e_val: float | None, m0_val: float | None, mu: float | None) -> Cell:
    if e_val is None:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-SIGA",
                    formula_id="E-SIGA", reason="missing_E")
    if m0_val is None or m0_val <= 0:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-SIGA",
                    formula_id="E-SIGA", reason="missing_M0")
    if mu is None:
        return Cell(value=None, unit="Pa", quality_flag="UNAVAILABLE", method="E-SIGA",
                    formula_id="E-SIGA", reason="missing_mu")
    siga = float(mu) * float(e_val) / float(m0_val)
    flag = "OK_MEASURED" if mu is not None else "UNAVAILABLE"
    # mu from ctx is OK_MEASURED or OK_ASSUMED; propagate as ASSUMED to be honest
    return Cell(value=siga, unit="Pa", quality_flag="OK_ASSUMED",
                method="sigma_a=mu*E/M0", assumption="mu from ctx",
                formula_id="E-SIGA")


def e_va(m0_val: float | None, e_val: float | None, mu: float | None) -> Cell:
    if e_val is None:
        return Cell(value=None, unit="m3", quality_flag="UNAVAILABLE", method="E-VA",
                    formula_id="E-VA", reason="missing_E")
    if m0_val is None or m0_val <= 0 or mu is None:
        return Cell(value=None, unit="m3", quality_flag="UNAVAILABLE", method="E-VA",
                    formula_id="E-VA", reason="missing_mu" if mu is None else "missing_M0")
    va = float(m0_val) ** 2 / (2.0 * float(mu) * float(e_val))
    return Cell(value=va, unit="m3", quality_flag="OK_ASSUMED",
                method="VA=M0^2/(2*mu*E)", assumption="mu from ctx",
                formula_id="E-VA")
