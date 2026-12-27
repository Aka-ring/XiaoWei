"""K2 red_lines: LLM forbidden behaviors (ARCH §10.1, §3.5)."""
from __future__ import annotations
from kernel1_solver.schemas import EventSolution

FORBIDDEN = ["select_formula", "change_threshold", "fill_missing", "set_level"]

def check_output_refs(solution: EventSolution, cited: list[dict]) -> tuple[bool, str]:
    """Grounding: every cited numeric must resolve to event_id+formula_id in SolutionTable."""
    table = {}
    for bucket in solution.buckets.values():
        for fid, cell in bucket.items():
            table[fid] = cell
    for c in cited:
        fid = c.get("formula_id")
        if fid not in table:
            return False, f"grounding fail: {fid} not in SolutionTable"
        cell = table[fid]
        if cell.value is None:
            return False, f"grounding fail: {fid} is UNAVAILABLE/None, must not cite as number"
        if "value" in c and c["value"] is not None:
            try:
                if abs(float(c["value"]) - float(cell.value)) > 1e-9 * max(1.0, abs(float(cell.value))):
                    return False, f"grounding fail: {fid} value mismatch"
            except Exception:
                return False, f"grounding fail: {fid} non-numeric"
    return True, "grounding pass"

def check_no_level_set(llm_json: dict) -> tuple[bool, str]:
    if "level" in llm_json:
        return False, "redline: LLM must not set level (D07 pure code)"
    return True, "redline level pass"


def check_no_provider_error(llm_json: dict) -> tuple[bool, str]:
    """Reject raw provider error text leaking into report (ARCH §10.8).

    Downgraded LLM_UNAVAILABLE marker is allowed (explicit downgrade path),
    but legacy 'provider-error' / traceback English must never enter report.
    """
    blob = " ".join(str(llm_json.get(k, "")) for k in
                    ("observation", "basis", "explanation", "uncertainty"))
    if "provider-error" in blob:
        return False, "redline: provider-error text must not enter report (downgrade to LLM_UNAVAILABLE)"
    return True, "redline provider pass"
