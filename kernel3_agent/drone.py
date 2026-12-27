"""P0 mock drone (ARCH §4.3: LOW default no trigger, HIGH needs approval)."""
def plan_patrol(event_id: str, level: str, approved: bool = False) -> dict:
    if level in ("LOW", "UNKNOWN"):
        return {"event_id": event_id, "action": "none", "reason": "LOW/UNKNOWN default no drone"}
    if level == "HIGH" and not approved:
        return {"event_id": event_id, "action": "blocked", "reason": "HIGH needs approved=true"}
    return {"event_id": event_id, "action": f"patrol_{level.lower()}", "approved": approved}
