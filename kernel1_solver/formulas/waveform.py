"""K1 formulas: waveform W-* (ARCH §6.2 frozen, P0 subset)."""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path
from kernel1_solver.schemas import Cell

_WAVE_STATS_DEFAULT = Path(__file__).resolve().parents[2] / "data" / "processed" / "wave_stats.json"


def _unwrap(wave_stats: dict | None) -> dict:
    """Accept both flat {eid: stat} and wrapped {events: {eid: stat}} (compute_waveforms.py OUT)."""
    if not wave_stats:
        return {}
    if "events" in wave_stats and isinstance(wave_stats["events"], dict):
        return wave_stats["events"]
    return wave_stats


@lru_cache(maxsize=1)
def _load_default_wave_stats() -> dict:
    try:
        if _WAVE_STATS_DEFAULT.exists():
            return _unwrap(json.loads(_WAVE_STATS_DEFAULT.read_text(encoding="utf-8")))
    except Exception:
        pass
    return {}


def resolve_wave_stats(wave_stats: dict | None) -> dict:
    """Runtime join resolver: explicit dict > SolveRequest-passed > default file. Never touches event table."""
    if wave_stats:
        return _unwrap(wave_stats)
    cached = _load_default_wave_stats()
    return cached


def _stat_for(event: dict, wave_stats: dict | None) -> dict | None:
    evid = event.get("event_id", "")
    table = resolve_wave_stats(wave_stats)
    ws = table.get(evid)
    if isinstance(ws, dict):
        return ws
    return None


def w_snr(event: dict, wave_stats: dict | None) -> Cell:
    ws = _stat_for(event, wave_stats)
    if ws is not None and ws.get("snr") is not None:
        try:
            return Cell(value=float(ws["snr"]), unit="-", quality_flag="OK_MEASURED",
                        method="wave_stats.json runtime join", assumption=None,
                        formula_id="W-SNR")
        except Exception:
            pass
    snr = event.get("snr")
    if snr is not None:
        try:
            return Cell(value=float(snr), unit="-", quality_flag="OK_ASSUMED",
                        method="catalog.snr passthrough (no wave_stats join)",
                        assumption="catalog SNR assumed broadband", formula_id="W-SNR")
        except Exception:
            pass
    return Cell(value=None, unit="-", quality_flag="UNAVAILABLE",
                method="W-SNR", assumption=None, formula_id="W-SNR", reason="missing_waveform")


def _ppv_from_stat(ws: dict | None) -> float | None:
    if not isinstance(ws, dict):
        return None
    for k in ("ppv_counts", "ppv", "PPV", "ppv_counts_max"):
        if ws.get(k) is not None:
            try:
                return float(ws[k])
            except Exception:
                continue
    best = ws.get("best")
    if isinstance(best, dict):
        for k in ("ppv_counts", "ppv", "PPV", "ppv_counts_max"):
            if best.get(k) is not None:
                try:
                    return float(best[k])
                except Exception:
                    continue
    return None


def w_pga(event: dict, wave_stats: dict | None) -> Cell:
    ws = _stat_for(event, wave_stats)
    pv = _ppv_from_stat(ws)
    if pv is not None:
        return Cell(value=pv, unit="counts_UNCALIBRATED",
                    quality_flag="UNCALIBRATED",
                    method="wave_stats peak (no instrument correction, NOT mm/s)",
                    assumption="counts/gain only, PAZ not removed",
                    formula_id="W-PGA")
    ppv = event.get("ppv")
    if ppv is not None:
        try:
            return Cell(value=float(ppv), unit="counts_UNCALIBRATED",
                        quality_flag="UNCALIBRATED", method="catalog.ppv passthrough",
                        assumption="no instrument response correction", formula_id="W-PGA")
        except Exception:
            pass
    return Cell(value=None, unit="counts_UNCALIBRATED", quality_flag="UNAVAILABLE",
                method="W-PGA", assumption=None, formula_id="W-PGA", reason="missing_waveform")


def w_fdom(event: dict, wave_stats: dict | None) -> Cell:
    """W-FDOM: rFFT peak fE from compute_waveforms (f_dom_Hz), fallback catalog f0 marked ASSUMED."""
    ws = _stat_for(event, wave_stats)
    if isinstance(ws, dict):
        for k in ("f_dom_Hz", "f_dom", "fE_Hz", "fE"):
            if ws.get(k) is not None:
                try:
                    return Cell(value=float(ws[k]), unit="Hz", quality_flag="OK_MEASURED",
                                method="wave_stats.json runtime join rFFT peak ex-DC",
                                assumption=None, formula_id="W-FDOM")
                except Exception:
                    continue
        best = ws.get("best")
        if isinstance(best, dict):
            for k in ("f_dom_Hz", "f_dom", "fE_Hz", "fE"):
                if best.get(k) is not None:
                    try:
                        return Cell(value=float(best[k]), unit="Hz", quality_flag="OK_MEASURED",
                                    method="wave_stats.json runtime join rFFT peak ex-DC (best trace)",
                                    assumption=None, formula_id="W-FDOM")
                    except Exception:
                        continue
    f0 = event.get("f0")
    if f0 is not None:
        try:
            return Cell(value=float(f0), unit="Hz", quality_flag="OK_ASSUMED",
                        method="catalog.f0 passthrough as fE proxy (w-2 model fE~f0)",
                        assumption="catalog f0 assumed broadband; Brune r error cubic",
                        formula_id="W-FDOM")
        except Exception:
            pass
    return Cell(value=None, unit="Hz", quality_flag="UNAVAILABLE",
                method="W-FDOM", assumption=None, formula_id="W-FDOM", reason="missing_waveform")
