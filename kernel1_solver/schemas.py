"""K1 schemas: SolveRequest / Cell / EventSolution / WindowSolution (ARCH §9, Pydantic v2)."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field

QualityFlag = Literal["OK_MEASURED", "OK_ASSUMED", "UNCALIBRATED", "UNAVAILABLE"]
FORMULA_VERSION = "v2.0"


class Ctx(BaseModel):
    mu: float | None = None
    vs: float | None = None
    rho: float | None = None
    sigma_static: float | None = None
    sigma_c: float | None = None
    e0: float | None = None
    e0_calibrated: bool = False  # P0 placeholder cap: False -> L-SD UNCALIBRATED, D07 max MEDIUM
    lithology: str | None = None
    network_version: str = "EPOS-PYHASALMI"


class SolveRequest(BaseModel):
    event: dict[str, Any]
    ctx: Ctx = Field(default_factory=Ctx)
    profile: str = "pyhasalmi-v1"
    wave_stats_ref: str | None = None
    as_of: str | None = None


class Cell(BaseModel):
    value: float | str | None = None
    unit: str | None = None
    quality_flag: QualityFlag
    method: str | None = None
    assumption: str | None = None
    formula_id: str
    formula_version: str = FORMULA_VERSION
    reason: str | None = None


class EventSolution(BaseModel):
    event_id: str
    profile: str
    formula_version: str = FORMULA_VERSION
    as_of: str
    buckets: dict[str, dict[str, Cell]]
    unavailable: list[dict[str, str]] = Field(default_factory=list)


class WindowSolution(BaseModel):
    window_id: str
    profile: str
    formula_version: str = FORMULA_VERSION
    as_of: str
    buckets: dict[str, dict[str, Cell]]
    unavailable: list[dict[str, str]] = Field(default_factory=list)
