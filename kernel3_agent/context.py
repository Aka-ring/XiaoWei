"""K3 context: read-only K3Context assembly (ARCH §4.4, P1).

DiagReport + SolutionTable + D06 evidence -> frozen K3Context.
Only references numbers/level/evidence, never writes back to SolutionTable.
"""
from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field


class K3Context(BaseModel):
    model_config = {"frozen": True}
    event_id: str
    level: str
    reason: str = ""
    trend: dict[str, Any] = Field(default_factory=dict)
    mech: dict[str, Any] = Field(default_factory=dict)
    geo: dict[str, Any] = Field(default_factory=dict)
    report_zh: str = ""
    audit_id: str = ""
    rule_version: str = "pyhasalmi-v1"
    mine_id: str = "pyhasalmi"


def _val(c) -> Any:
    return c.value if c is not None else None


def _flag(c) -> str:
    return c.quality_flag if c is not None else "UNAVAILABLE"


def build(sol, diag: dict, t_summary: dict | None = None,
          mine_id: str = "pyhasalmi") -> K3Context:
    """Assemble read-only context from EventSolution + diagnose_event output."""
    t_summary = t_summary or {}
    buckets = getattr(sol, "buckets", {}) or {}
    E = buckets.get("E", {})
    L = buckets.get("L", {})
    W = buckets.get("W", {})
    T = buckets.get("T", {})

    def _t(key: str, default=None):
        # prefer explicit t_summary (window-level), fallback to event T bucket
        if key in t_summary:
            return t_summary[key]
        c = T.get(key)
        return _val(c) if c is not None else default

    def _tf(key: str):
        fkey = f"{key}_flag"
        if fkey in t_summary:
            return t_summary[fkey]
        c = T.get(key)
        return _flag(c) if c is not None else "UNAVAILABLE"

    trend = {
        "T-B": _t("T-B"),
        "T-B_flag": _tf("T-B"),
        "T-EI": _t("T-EI"),
        "T-EI_flag": _tf("T-EI"),
        "DME": _val(E.get("E-DME")),
        "DME_flag": _flag(E.get("E-DME")) if E.get("E-DME") is not None else "UNAVAILABLE",
    }
    mech = {
        "s": _val(L.get("L-STATIC")),
        "s_flag": _flag(L.get("L-STATIC")) if L.get("L-STATIC") is not None else "UNAVAILABLE",
        "e": _val(L.get("L-DYN")),
        "e_flag": _flag(L.get("L-DYN")) if L.get("L-DYN") is not None else "UNAVAILABLE",
        "Isd": _val(L.get("L-SD")),
        "Isd_flag": _flag(L.get("L-SD")) if L.get("L-SD") is not None else "UNAVAILABLE",
        "RETAIN": _val(L.get("L-RETAIN")),
        "RETAIN_flag": _flag(L.get("L-RETAIN")) if L.get("L-RETAIN") is not None else "UNAVAILABLE",
        "SIGA": _val(E.get("E-SIGA")),
        "SIGA_flag": _flag(E.get("E-SIGA")) if E.get("E-SIGA") is not None else "UNAVAILABLE",
        "DSIG": _val(E.get("E-DSIG")),
        "VA": _val(E.get("E-VA")),
        "W-SNR": _val(W.get("W-SNR")),
    }
    ev = (diag.get("evidence") or {}) if isinstance(diag, dict) else {}
    geo = {
        "supporting": ev.get("supporting", []),
        "contradicting": ev.get("contradicting", []),
    }
    return K3Context(
        event_id=str(getattr(sol, "event_id", diag.get("event_id", ""))),
        level=str(diag.get("level", "UNKNOWN")),
        reason=str(diag.get("reason", "")),
        trend=trend,
        mech=mech,
        geo=geo,
        report_zh=str(diag.get("report_zh", "")),
        audit_id=str(diag.get("audit_id", "")),
        rule_version=str(diag.get("rule_version", "pyhasalmi-v1")),
        mine_id=mine_id,
    )
