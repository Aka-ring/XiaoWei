"""K3 verifier_3d: coordinates replay + frame cap (ARCH §4.2, P1)."""
from __future__ import annotations


def verify_3d(spec: dict, event_ids: list[str], events_table: dict,
              frame_cap: int = 300, n_min: int = 50) -> tuple[bool, str]:
    """events_table: {event_id: {x,y,z,ml}} read-model snapshot."""
    if len(event_ids) < n_min:
        if spec.get("mode") == "unknown-short":
            return True, "k3-3d pass (N<50 short-circuit)"
        return False, f"k3-3d: N={len(event_ids)}<50 must short-circuit unknown"
    frames = spec.get("frames", 0)
    try:
        if int(frames) > frame_cap:
            return False, f"k3-3d: frames {frames} over cap {frame_cap}"
    except Exception:
        return False, "k3-3d: bad frames"
    for eid in (spec.get("ids", []) or [])[:20]:
        if eid not in events_table:
            return False, f"k3-3d: {eid} not in events table"
    return True, "k3-3d pass"
