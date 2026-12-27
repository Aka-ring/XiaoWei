"""K2 sop: hardcoded D01-D08 state machine (ARCH §3.2, pure code except D04/D05/D06 slots)."""
from __future__ import annotations
from kernel1_solver.schemas import EventSolution

def d01_gate(sol: EventSolution) -> tuple[bool, str]:
    w = sol.buckets.get("W", {})
    snr = w.get("W-SNR")
    if snr is None or snr.quality_flag == "UNAVAILABLE":
        return False, "D01 blocked: W-SNR UNAVAILABLE"
    e = sol.buckets.get("E", {})
    m0 = e.get("E-M0")
    ee = e.get("E-E")
    if m0 is None or m0.quality_flag == "UNAVAILABLE":
        return False, "D01 blocked: E-M0 UNAVAILABLE"
    # E may be missing -> downstream stress goes unknown but D01 passes with warning
    if ee is None or ee.quality_flag == "UNAVAILABLE":
        return True, "D01 pass with missing_E: stress buckets unknown"
    return True, "D01 pass"

def d02_baseline(ctx: dict, expected_network: str = "EPOS-PYHASALMI") -> tuple[bool, str]:
    if ctx.get("network_version", expected_network) != expected_network:
        return False, "D02 baseline mismatch: T-EI/T-B downgraded UNCALIBRATED"
    if ctx.get("mu") is None:
        return False, "D02 mu missing: E-SIGA/E-VA unavailable"
    return True, "D02 pass"

def d03_forward(sol: EventSolution) -> dict:
    """D03 pure转发: W+E 全桶原样复述, 缺参原样保留 UNAVAILABLE. LLM 禁止改写数值."""
    out: dict = {"event_id": sol.event_id, "buckets": {}}
    for bucket, cells in sol.buckets.items():
        out["buckets"][bucket] = {
            fid: {"value": c.value, "unit": c.unit,
                  "quality_flag": c.quality_flag, "reason": c.reason}
            for fid, c in cells.items()
        }
    return out


def d04a_stress_summary(sol: EventSolution, t_ei_med: float | None = None,
                          t_ei_flag: str | None = None,
                          stress_pct: float | None = None) -> dict:
    """D04a 纯代码摘要: E-SIGA + T-EI 中位 + 应力分位, 解释槽位由 LLM 填充, 不定级."""
    e = sol.buckets.get("E", {})
    siga = e.get("E-SIGA")
    return {
        "E-SIGA": {"value": siga.value if siga else None,
                   "flag": siga.quality_flag if siga else "UNAVAILABLE"},
        "T-EI": {"value": t_ei_med, "flag": t_ei_flag or "UNAVAILABLE"},
        "stress_percentile": stress_pct,
    }


def d04b_regime_summary(sol: EventSolution) -> dict:
    """D04b 震级-能量体制: E-DME 定性, 缺 E -> unknown, 仅解释参考 (P0)."""
    e = sol.buckets.get("E", {})
    dme = e.get("E-DME")
    me = e.get("E-ME")
    mw = e.get("E-MW")
    return {
        "E-DME": {"value": dme.value if dme else None,
                  "flag": dme.quality_flag if dme else "UNAVAILABLE"},
        "E-ME": {"value": me.value if me else None,
                 "flag": me.quality_flag if me else "UNAVAILABLE"},
        "E-MW": {"value": mw.value if mw else None,
                 "flag": mw.quality_flag if mw else "UNAVAILABLE"},
        "note": "ΔM>0.3 高频富集定性, 本矿重标前仅解释参考" if dme and dme.value is not None
                else "缺 E -> unknown",
    }


def d04c_scale_summary(sol: EventSolution) -> dict:
    """D04c 破裂尺度: E-DSIG + E-VA 相对比较, f0 越界 -> UNCALIBRATED, 仅解释参考."""
    e = sol.buckets.get("E", {})
    dsig = e.get("E-DSIG")
    va = e.get("E-VA")

    def _pack(c):
        return {"value": c.value if c else None,
                "flag": c.quality_flag if c else "UNAVAILABLE"}
    return {"E-DSIG": _pack(dsig), "E-VA": _pack(va),
            "note": "Brune 模型相对比较, 须与 SIGA 配对, 永不单独立级"}


def d05a_static_input(sol: EventSolution) -> dict:
    """D05a 静载水平输入组装 (纯代码): L-STATIC 主力, 缺则 D05 整步 unknown."""
    l = sol.buckets.get("L", {})
    s = l.get("L-STATIC")
    return {
        "L-STATIC": {"value": s.value if s else None,
                     "flag": s.quality_flag if s else "UNAVAILABLE"},
        "unknown": s is None or s.quality_flag == "UNAVAILABLE",
    }


def d05b_slot_input(sol: EventSolution, e0_src: str = "ctx.e0 background-median") -> dict:
    """D05b 单槽输入组装 (纯代码): 数值全部来自 SolutionTable, 模板见 prompts/d05_explain.md."""
    l = sol.buckets.get("L", {})
    s = l.get("L-STATIC")
    dyn = l.get("L-DYN")
    sd = l.get("L-SD")

    def _v(c):
        return c.value if c is not None else None

    def _f(c):
        return c.quality_flag if c is not None else "UNAVAILABLE"

    return {
        "event_id": sol.event_id,
        "L-STATIC": {"value": _v(s), "flag": _f(s)},
        "L-DYN": {"value": _v(dyn), "flag": _f(dyn)},
        "L-SD": {"value": _v(sd), "flag": _f(sd)},
        "e0_src": e0_src,
    }


def d05c_retain_input(sol: EventSolution) -> dict:
    """D05c 储能倾向输入组装 (纯代码): L-RETAIN 查表对照, 无库不降级 D05b."""
    l = sol.buckets.get("L", {})
    r = l.get("L-RETAIN")
    return {
        "L-RETAIN": {"value": r.value if r else None,
                     "flag": r.quality_flag if r else "UNAVAILABLE",
                     "reason": (r.reason or r.assumption) if r else "no_lab_db"},
        "note": "试件级对照, 禁直套事件; 无库 -> 无对照, 不降级 D05b",
    }


def d06_evidence_pack(hits: list[dict]) -> dict:
    """D06 地质交叉证据组装 (纯代码): supporting/contradicting, 不迁移阈值.

    输入为 rag.search 原始 hits (mine_id 已过滤); 无命中 -> 无相似案例.
    supporting: doc_type in (geology, support, note); contradicting: case 且标题含 blast/discriminator.
    """
    supporting, contradicting = [], []
    for h in hits or []:
        item = {"doc_id": h.get("doc_id"), "title": h.get("title"),
                "source_ref": h.get("source_ref"),
                "lithology": h.get("lithology")}
        dt = (h.get("doc_type") or "").lower()
        title = (h.get("title") or "").lower()
        if dt == "case" and ("blast" in title or "discriminator" in title):
            contradicting.append(item)
        else:
            supporting.append(item)
    return {"supporting": supporting, "contradicting": contradicting,
            "n_hits": len(hits or []),
            "note": "仅解释证据, 不做公式选择, 不迁移阈值" if hits else "无相似案例"}


def d07_level(solution: EventSolution, rule: dict) -> tuple[str, str]:
    """Pure-code D07 lookup. LLM never enters. Returns (level, reason).

    ARCH §10.3 caps: L-SD UNAVAILABLE -> max LOW; UNCALIBRATED -> max MEDIUM,
    HIGH forbidden. HIGH additionally requires calibrated e0 (ctx.e0_calibrated=true)
    + approved=true (HITL). P0 thresholds are placeholders; do not retune here.
    """
    l = solution.buckets.get("L", {})
    sd = l.get("L-SD")
    #主力 unavailable -> 最高 LOW
    if sd is None or sd.quality_flag == "UNAVAILABLE":
        return "LOW", "D07: L-SD unavailable -> cap LOW"
    if sd.quality_flag == "UNCALIBRATED":
        return "MEDIUM", "D07: L-SD UNCALIBRATED (e0 uncalibrated) -> cap MEDIUM, HIGH forbidden"
    assert isinstance(sd.value, (int, float))
    th = rule.get("L_SD", {})
    high = th.get("HIGH", 1.0)
    med = th.get("MEDIUM", 0.5)
    if sd.value >= high:
        # HIGH still requires calibrated e0 + approval upstream; here return HIGH candidate
        return "HIGH", f"D07: I_sd={sd.value:.2f} >= HIGH {high} (needs calibrated e0 + approval)"
    if sd.value >= med:
        return "MEDIUM", f"D07: I_sd={sd.value:.2f} >= MED {med}"
    return "LOW", f"D07: I_sd={sd.value:.2f} < MED {med}"

def d08_audit(audit_id: str, event_id: str, profile: str, rule_version: str, steps: dict) -> dict:
    return {"audit_id": audit_id, "event_id": event_id, "profile": profile,
            "rule_version": rule_version, "d01_d08_json": steps}
