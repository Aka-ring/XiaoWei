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
    # 解释段只允许引用 SolutionTable 中真实存在的数值; 阻断 LLM 编造/复制错值
    import re
    allowed = set()
    for bucket in solution.buckets.values():
        for cell in bucket.values():
            if isinstance(cell.value, (int, float)):
                v = float(cell.value)
                allowed.add(f"{v:.6g}")
                if abs(v) >= 1e6:
                    allowed.add(f"{v:.4g}")
                if v == int(v):
                    allowed.add(str(int(v)))
                allowed.add(f"{abs(v):.6g}")
    # 允许格式序号/常见统计停顿, 但不允许任意新十进制数
    allowed |= {str(i) for i in range(10)}
    for token in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", out.explanation):
        if token not in allowed and token.lstrip("0") not in allowed:
            return False, f"verifier: ungrounded numeric {token} in explanation"
    return True, "verifier pass"
