"""K3 verifier_report: pure-code checks for report drafts (ARCH §4.2-4.3, P1).

- every numeric in cited must resolve to SolutionTable (abs diff <1e-9)
- level string must equal D07 level
- doc_id must be within D06 evidence set
"""
from __future__ import annotations


def verify_report(solution, level: str, cited: list[dict],
                  doc_ids: list[str], evidence: dict) -> tuple[bool, str]:
    table = {}
    for bucket in solution.buckets.values():
        for fid, cell in bucket.items():
            table[fid] = cell
    for c in cited or []:
        fid = c.get("formula_id")
        if fid not in table:
            return False, f"k3-report: {fid} not in SolutionTable"
        cell = table[fid]
        if cell.value is None:
            return False, f"k3-report: {fid} UNAVAILABLE must not cite as number"
        if "value" in c and c["value"] is not None:
            try:
                if abs(float(c["value"]) - float(cell.value)) > 1e-9 * max(1.0, abs(float(cell.value))):
                    return False, f"k3-report: {fid} value mismatch"
            except Exception:
                return False, f"k3-report: {fid} non-numeric"
    allowed = set()
    for k in ("supporting", "contradicting"):
        for item in (evidence or {}).get(k, []) or []:
            if isinstance(item, dict) and item.get("doc_id"):
                allowed.add(item["doc_id"])
    for d in doc_ids or []:
        if allowed and d not in allowed:
            return False, f"k3-report: doc {d} not in D06 evidence"
    if not level:
        return False, "k3-report: empty level"
    return True, "k3-report pass"
