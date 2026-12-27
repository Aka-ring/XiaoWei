"""K1 formulas: Li Xibing L-* (ARCH §6.2 frozen, P0 subset)."""
from __future__ import annotations
from kernel1_solver.schemas import Cell


def l_static(sigma_static: float | None, sigma_c: float | None) -> Cell:
    if sigma_static is None or sigma_c is None or sigma_c == 0:
        reason = "missing_sigma_static" if sigma_static is None else ("missing_sigma_c" if sigma_c is None else "bad_sigma_c")
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="L-STATIC",
                    formula_id="L-STATIC", reason=reason)
    return Cell(value=float(sigma_static) / float(sigma_c), unit="-", quality_flag="OK_ASSUMED",
                method="s=sigma_static/sigma_c", assumption="rho*g*h + lit-bounds UCS",
                formula_id="L-STATIC")


def l_dyn(e_val: float | None, va_val: float | None) -> Cell:
    if e_val is None or va_val is None or va_val == 0:
        return Cell(value=None, unit="J/m3", quality_flag="UNAVAILABLE", method="L-DYN",
                    formula_id="L-DYN", reason="missing_E" if e_val is None else "missing_VA")
    return Cell(value=float(e_val) / float(va_val), unit="J/m3", quality_flag="OK_ASSUMED",
                method="e=E/VA fallback (PPV uncalibrated)", assumption="PPV counts uncalibrated",
                formula_id="L-DYN")


def l_retain(lithology: str | None, lab_db: dict | list | None = None) -> Cell:
    """L-RETAIN 试验库对照: 按岩性查 k/CEF/WET_P/UCS, 输出对照记录, 不算事件级 CEF.

    lab_db 格式: list[dict{lithology, k, CEF_lab_kJm3, WET_P, UCS_MPa, quality, source}].
    缺 lithology/无库 -> UNAVAILABLE (no_lab_db / missing_lithology), 不降级 D05b.
    """
    import json as _json
    from functools import lru_cache as _lru
    from pathlib import Path as _Path

    table: dict = {}
    try:
        if isinstance(lab_db, dict):
            # {lithology: record} or {"records": [...]}
            if "records" in lab_db and isinstance(lab_db["records"], list):
                for _r in lab_db["records"]:
                    if isinstance(_r, dict) and _r.get("lithology"):
                        table[str(_r["lithology"])] = _r
            else:
                table = {str(k): v for k, v in lab_db.items() if isinstance(v, dict)}
        elif isinstance(lab_db, list):
            for _r in lab_db:
                if isinstance(_r, dict) and _r.get("lithology"):
                    table[str(_r["lithology"])] = _r
        if not table:
            _p = _Path(__file__).resolve().parents[2] / "data" / "processed" / "lab_db_pyhasalmi.json"
            if _p.exists():
                _raw = _json.loads(_p.read_text(encoding="utf-8"))
                if isinstance(_raw, list):
                    for _r in _raw:
                        if isinstance(_r, dict) and _r.get("lithology"):
                            table[str(_r["lithology"])] = _r
    except Exception:
        pass
    if not lithology:
        return Cell(value=None, unit="对照记录", quality_flag="UNAVAILABLE", method="L-RETAIN",
                    formula_id="L-RETAIN", reason="missing_lithology")
    if not table:
        return Cell(value=None, unit="对照记录", quality_flag="UNAVAILABLE", method="L-RETAIN",
                    formula_id="L-RETAIN", reason="no_lab_db")
    rec = table.get(str(lithology))
    if not isinstance(rec, dict):
        return Cell(value=None, unit="对照记录", quality_flag="UNAVAILABLE", method="L-RETAIN",
                    formula_id="L-RETAIN", reason="no_lab_db")
    try:
        txt = (f"{lithology} k={rec.get('k')} CEF_lab={rec.get('CEF_lab_kJm3')}kJ/m3 "
               f"WET_P={rec.get('WET_P')} UCS={rec.get('UCS_MPa')}")
        return Cell(value=txt, unit="对照记录", quality_flag="OK_ASSUMED",
                    method="lab_db lookup (Gong-Li 2018; Gong 2019)",
                    assumption=f"{rec.get('source', '')} | {rec.get('note', '')} | {rec.get('quality', 'OK_ASSUMED')}",
                    formula_id="L-RETAIN")
    except Exception:
        return Cell(value=None, unit="对照记录", quality_flag="UNAVAILABLE", method="L-RETAIN",
                    formula_id="L-RETAIN", reason="no_lab_db")


def l_sd(s_val: float | None, e_dens: float | None, e0: float | None,
         e0_calibrated: bool = False) -> Cell:
    if s_val is None or e_dens is None:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="L-SD",
                    formula_id="L-SD", reason="missing_STATIC_or_DYN")
    if e0 is None:
        return Cell(value=None, unit="-", quality_flag="UNCALIBRATED", method="L-SD",
                    assumption="e0 uncalibrated", formula_id="L-SD", reason="e0_uncalibrated")
    if not e0_calibrated:
        # P0 placeholder cap (ARCH §10.3): e0 present but not per-mine fitted
        # -> value computed for display, but UNCALIBRATED so D07 caps at MEDIUM, HIGH forbidden.
        v = float(s_val) * (1.0 + float(e_dens) / float(e0))
        return Cell(value=v, unit="-", quality_flag="UNCALIBRATED", method="I_sd=s*(1+e/e0)",
                    assumption="e0 background-median uncalibrated (e0_calibrated=false)",
                    formula_id="L-SD", reason="e0_uncalibrated")
    return Cell(value=float(s_val) * (1.0 + float(e_dens) / float(e0)), unit="-",
                quality_flag="OK_ASSUMED", method="I_sd=s*(1+e/e0)",
                assumption="e0 background-median", formula_id="L-SD")
