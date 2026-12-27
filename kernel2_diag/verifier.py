"""K2 verifier gate (ARCH §3.5.5): pydantic + red_lines + numeric consistency."""
from __future__ import annotations
from pydantic import BaseModel, Field
from kernel1_solver.schemas import EventSolution
from kernel2_diag import red_lines as RL


class SlotOutput(BaseModel):
    slot: str = Field(pattern="^(D04|D05|D06)$")
    observation: str
    basis: str  # must contain formula_id
    explanation: str
    uncertainty: str
    cited: list[dict] = Field(default_factory=list)


def verify(solution: EventSolution, out: SlotOutput) -> tuple[bool, str]:
    ok, msg = RL.check_no_level_set(out.model_dump())
    if not ok:
        return False, msg
    ok, msg = RL.check_no_provider_error(out.model_dump())
    if not ok:
        return False, msg
    # basis must mention a formula_id present in table
    fids = set()
    for b in solution.buckets.values():
        fids.update(b.keys())
    if not any(fid in out.basis for fid in fids):
        return False, "verifier: basis must reference a SolutionTable formula_id"
    ok, msg = RL.check_output_refs(solution, out.cited)
    if not ok:
        return False, f"verifier: {msg}"
    return True, "verifier pass"
