"""K3 agent: deterministic action mapping Propose -> Contract -> HITL -> Dispatch -> Verifier (ARCH §4)."""
from __future__ import annotations
import hashlib
import json

def propose(event_id: str, level: str, flag: str | None = None) -> dict | None:
    """P1: MEDIUM+UNCALIBRATED 视同 HIGH 管控分支 (ARCH §4.3)."""
    if level == "HIGH":
        action = "inspect_high"
    elif level == "MEDIUM":
        # 未标定视同 HIGH: 走 inspect_high 管控分支, 仍需审批才可 dispatch
        if flag == "UNCALIBRATED":
            action = "inspect_high"
        else:
            action = "review_medium"
    else:
        return None  # LOW/UNKNOWN default: no drone
    out = {"event_id": event_id, "action": action, "level": level}
    if flag is not None:
        out["flag"] = flag
    return out

def contract(proposal: dict, rule_version: str = "pyhasalmi-v1",
             bounds_digest: str = "") -> dict:
    payload = dict(proposal)
    payload["rule_version"] = rule_version
    if bounds_digest:
        payload["bounds_digest"] = bounds_digest
    raw = json.dumps(payload, sort_keys=True).encode()
    full = hashlib.sha256(raw).hexdigest()
    out = {**proposal, "rule_version": rule_version,
           "contract_hash": full, "contract_short": full[:16]}
    if bounds_digest:
        out["bounds_digest"] = bounds_digest
    return out
