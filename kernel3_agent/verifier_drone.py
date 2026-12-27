"""K3 verifier_drone: FlightProposal pydantic + geofence + payload whitelist (ARCH §4.2, P1)."""
from __future__ import annotations
from pydantic import BaseModel, Field


class FlightProposal(BaseModel):
    event_id: str
    action: str = Field(pattern="^(inspect_high|review_medium)$")
    model: str = "M300"
    waypoints: list[list[float]] = Field(default_factory=list)
    altitude_m: float = 50.0
    payload: str = "camera"
    geofence_ok: bool = True
    bounds_ok: bool = True


PAYLOAD_WHITELIST = {"camera", "lidar-lite", "gas-sniffer"}
ALT_MAX_M = 120.0


def _in_fence(waypoints: list[list[float]], fence: list[list[float]] | None) -> bool:
    if not fence:
        return True
    xs = [p[0] for p in fence]
    ys = [p[1] for p in fence]
    for wp in waypoints or []:
        if not (min(xs) <= wp[0] <= max(xs) and min(ys) <= wp[1] <= max(ys)):
            return False
    return True


def verify_drone(prop: dict, level: str, bounds: dict | None = None) -> tuple[bool, str]:
    if level in ("LOW", "UNKNOWN"):
        if prop.get("action", "none") == "none":
            return True, "k3-drone pass (no action)"
        return False, "k3-drone: LOW/UNKNOWN must be none"
    try:
        fp = FlightProposal(**prop)
    except Exception as e:
        return False, f"k3-drone: schema fail {e}"
    bounds = bounds or {}
    fence = bounds.get("geofence_xy")
    if not _in_fence(fp.waypoints, fence):
        return False, "k3-drone: waypoint outside geofence"
    whitelist = set(bounds.get("payload_whitelist", PAYLOAD_WHITELIST))
    if fp.payload not in whitelist:
        return False, f"k3-drone: payload {fp.payload} not whitelisted"
    alt_max = float(bounds.get("alt_max_m", ALT_MAX_M))
    if fp.altitude_m > alt_max:
        return False, f"k3-drone: altitude {fp.altitude_m} over {alt_max}"
    if not fp.geofence_ok or not fp.bounds_ok:
        return False, "k3-drone: geofence/bounds flag false"
    return True, "k3-drone pass"
