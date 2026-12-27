"""K2 report: multi-slot diagnose chain D01-D08 + DiagReport assembly (ARCH §3.2).

Pure-code assembly; LLM text only enters explanation section; level only from D07.
"""
from __future__ import annotations
import uuid
from kernel1_solver.schemas import EventSolution
from kernel2_diag import sop as SOP
from kernel2_diag.provider import generate, FACT_TEMP, HYP_TEMP, LLM_UNAVAILABLE
from kernel2_diag.verifier import SlotOutput, verify


def _num(c) -> str:
    if c is None or c.value is None:
        return "缺参"
    v = c.value
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v)[:80]


def _slot_text(slot: str, prompt: str, temp: float, n: int = 1) -> tuple[str, bool]:
    """Return (text, downgraded). Downgrade path returns LLM_UNAVAILABLE marker text."""
    texts = generate(slot, prompt, temp=temp, n=n)
    t = texts[0] if texts else ""
    return t, LLM_UNAVAILABLE in t


def _make_slot(sol: EventSolution, slot: str, observation: str, basis: str,
               explanation: str, uncertainty: str,
               cited: list[dict]) -> tuple[SlotOutput, bool, str]:
    out = SlotOutput(slot=slot, observation=observation, basis=basis,
                     explanation=explanation, uncertainty=uncertainty, cited=cited)
    ok, msg = verify(sol, out)
    return out, ok, msg


def diagnose_event(sol: EventSolution, ctx: dict, rule: dict,
                   rag_hits: list[dict] | None = None,
                   t_summary: dict | None = None,
                   prompt_version: str = "d05b-v1",
                   model: str = "mock") -> dict:
    """Run D01-D08 multi-slot chain. Returns DiagReport dict."""
    t_summary = t_summary or {}
    ok1, msg1 = SOP.d01_gate(sol)
    ok2, msg2 = SOP.d02_baseline(dict(ctx))
    d03 = SOP.d03_forward(sol)
    d04a = SOP.d04a_stress_summary(
        sol, t_ei_med=t_summary.get("T-EI"), t_ei_flag=t_summary.get("T-EI_flag"),
        stress_pct=t_summary.get("stress_pct"))
    d04b = SOP.d04b_regime_summary(sol)
    d04c = SOP.d04c_scale_summary(sol)
    d05a = SOP.d05a_static_input(sol)
    e0_src = str(ctx.get("_src", {}).get("e0", "ctx.e0 background-median")) \
        if isinstance(ctx.get("_src"), dict) else "ctx.e0 background-median"
    d05b_in = SOP.d05b_slot_input(sol, e0_src=e0_src)
    d05c = SOP.d05c_retain_input(sol)
    d06 = SOP.d06_evidence_pack(rag_hits or [])

    slots: dict[str, dict] = {}
    traces: list[dict] = []

    def _run(slot: str, prompt: str, temp: float, basis: str, obs: str,
             unc: str, cited: list[dict]) -> None:
        text, downgraded = _slot_text(slot, prompt, temp)
        if downgraded:
            unc = unc + " | LLM 解释槽降级, 仅数值与依据有效" if unc else "LLM 解释槽降级"
        out, ok, msg = _make_slot(sol, slot, obs, basis, text, unc, cited)
        # verifier 打回 -> 强制降级: 清空 LLM 解释段, 保留确定性数值/依据, 重过 verify
        if not ok:
            out.explanation = (
                "【LLM 解释槽已降级】解释文本未通过 Verifier 红线/数值一致性校验，"
                "已清空；仅 observation、basis 与 cited 的 SolutionTable 数值有效，"
                "等级仍由 D07 纯代码给出。"
            )
            out, ok, msg = _make_slot(sol, slot, obs, basis, out.explanation, unc, cited)
            downgraded = True
        slots[slot] = {"output": out.model_dump(), "verifier": msg, "ok": ok,
                       "downgraded": downgraded}
        traces.append({"slot": slot, "prompt_version": prompt_version,
                       "model": model, "temp": temp,
                       "input_refs": prompt[:300], "output_json": out.model_dump_json(),
                       "verifier_result": msg})

    E, L = sol.buckets.get("E", {}), sol.buckets.get("L", {})
    sd = L.get("L-SD")

    def _cited(fid: str) -> list[dict]:
        c = (E.get(fid) or L.get(fid)
             or sol.buckets.get("W", {}).get(fid)
             or sol.buckets.get("T", {}).get(fid))
        if c is not None and isinstance(c.value, (int, float)):
            return [{"formula_id": fid, "value": c.value}]
        # 无数值但公式在表: 引用 L-STATIC 兜底
        s = L.get("L-STATIC")
        if s is not None and isinstance(s.value, (int, float)):
            return [{"formula_id": "L-STATIC", "value": s.value}]
        return []

    # 物理量/单位/公式/质量旗语义 + 文献锚点 (LLM 只读语义, 数值一律回查 SolutionTable)
    PHYSICS_HEADER = (
        "【物理语义锚点，禁止引入下表之外的新数字】\n"
        "质量旗语义：OK_MEASURED=实测已标定；OK_ASSUMED=代理/区间假定可用但未实测；"
        "UNCALIBRATED=有数值但基线或阈值未标定、只能解释不能定级；UNAVAILABLE=缺参。\n"
        "【3.解释】不少于300字，须按物理机理展开，禁止只复述质量旗。"
    )
    D04_SEMANTICS = (
        "E-SIGA: σa=μE/M0 视应力(Pa, Wyss-Brune 1968)，反映单位破裂面释放的能量密度；"
        "T-EI: E/Ē(M) 能量指数(van Aswegen-Butler 1993, Mendecki 1999)，R²<0.7 仅解释参考；"
        "E-DME: ΔM=Me-Mw 能量震级差(Choy-Boatwright 1995)，正值提示高频富集；"
        "E-DSIG: Δσ=7/16·M0/r³ 应力降(Brune 1970)，须与 SIGA 配对、永不单独立级；"
        "E-VA: VA=M0²/(2μE) 表观体积(m³, Mendecki 1999)。"
    )
    D05_SEMANTICS = (
        "L-STATIC: s=σ_static/σ_c 静载水平(无量纲, Li 2017 DOI 10.1016/j.jrmge.2017.04.004)，"
        "表示当前静应力相对岩芯单轴强度逼近临界的程度；"
        "L-DYN: e=E/VA 动扰能量密度(J/m³, 李夕兵 2014/2019 PPV/PPV_c 的未标定代理)，"
        "表示本次微震扰动强弱；"
        "L-SD: I_sd=s·(1+e/e0) 动静叠加指数(李夕兵等 2019)，e0 为本矿天然事件 E/VA 背景中位数，"
        "e/e0 表示动扰相对本矿背景水平的放大倍数；"
        "L-RETAIN: k/CEF/WET_P 为试件级储能对照(Gong-Li 2018; Gong 2019)，禁直套事件级 CEF。"
    )
    D06_SEMANTICS = (
        "RAG 命中仅为地质/支护/爆破判别解释证据，mine_id 已过滤；"
        "禁止据此选择公式或迁移阈值；须结合 Isd 的质量旗说明为何不能仅凭类比定性。"
    )

    # D04 事实槽 (低温)
    siga = E.get("E-SIGA")
    _run("D04",
         f"{PHYSICS_HEADER}\n{D04_SEMANTICS}\n"
         f"D04a event={sol.event_id} SIGA={d04a['E-SIGA']} TEI={d04a.get('T-EI')} "
         f"DME={d04b['E-DME']} DSIG={d04c['E-DSIG']} VA={d04c['E-VA']}",
         FACT_TEMP,
         "E-SIGA + T-EI + E-DME + E-DSIG + E-VA; Wyss-Brune 1968; Brune 1970; van Aswegen-Butler 1993",
         f"D03 {len(d03['buckets'])} buckets; {msg1}; {msg2}",
         f"E-SIGA {_num(siga)} flag={siga.quality_flag if siga else 'missing'}; "
         f"T-EI {d04a.get('T-EI')}; R2<0.7 仅解释参考",
         _cited("E-SIGA") or _cited("E-DME") or _cited("E-DSIG"))
    # D05 主力槽 (低温): 标定清单喂入, 要求解释为何不能定 HIGH
    _run("D05",
         f"{PHYSICS_HEADER}\n{D05_SEMANTICS}\n"
         f"【待采场取芯回实验室实测的标定缺口】{CALIBRATION_BACKLOG}\n"
         f"请在「3.解释」中说明：当前 L 桶哪些参数仍是 OK_ASSUMED/UNCALIBRATED，"
         f"为何即使 I_sd 数值很大也不能升级 HIGH（需哪些实测与审批）。\n"
         f"D05 event={sol.event_id} s={d05b_in['L-STATIC']} "
         f"e={d05b_in['L-DYN']} Isd={d05b_in['L-SD']} e0_src={e0_src} "
         f"retain={d05c['L-RETAIN']}",
         FACT_TEMP,
         "L-SD + L-STATIC + L-RETAIN + Li et al 2019; Li 2017; Gong-Li 2018",
         f"D05a static unknown={d05a['unknown']}; D05b Isd={d05b_in['L-SD']}",
         f"SD flag={sd.quality_flag if sd else 'missing'}; "
         "e0 未标定 -> 封顶 MEDIUM, HIGH 禁止; L-RETAIN 仅对照",
         _cited("L-SD"))
    # D06 地质槽 (高温发散, n=1 收敛: 文本只收敛解释段, 等级永不投票)
    hits_txt = "; ".join(
        f"{h.get('doc_id')}:{h.get('title')}" for h in (rag_hits or [])[:5]) or "无相似案例"
    _run("D06",
         f"{PHYSICS_HEADER}\n{D06_SEMANTICS}\n"
         f"D06 event={sol.event_id} hits=[{hits_txt}] Isd={d05b_in['L-SD']}",
         HYP_TEMP,
         "L-SD + L-STATIC + RAG supporting/contradicting; mine_id 过滤, 不迁移阈值",
         f"RAG {d06['n_hits']} hits; supporting {len(d06['supporting'])}, "
         f"contradicting {len(d06['contradicting'])}",
         d06["note"],
         _cited("L-SD") or _cited("L-STATIC"))

    level, reason = SOP.d07_level(sol, rule)
    if not ok1:
        level, reason = "UNKNOWN", f"D07 blocked: {msg1}"

    # 报告组装: 地质-趋势-机理-结论四段, 等级只取 D07
    geo = d06
    trend = {"T": t_summary, "DME": d04b["E-DME"], "T-EI_flag": d04a.get("T-EI", {}).get("flag")}
    mech = {"STATIC": d05b_in["L-STATIC"], "DYN": d05b_in["L-DYN"], "SD": d05b_in["L-SD"],
            "RETAIN": d05c["L-RETAIN"], "SIGA": d04a["E-SIGA"],
            "DSIG": d04c["E-DSIG"], "VA": d04c["E-VA"]}
    report_zh = assemble_zh(sol.event_id, level, reason, geo, trend, mech, slots)
    audit_id = "AUD-" + uuid.uuid4().hex[:8].upper()
    audit = SOP.d08_audit(audit_id, sol.event_id, sol.profile,
                          rule.get("rule_version", "pyhasalmi-v1"),
                          {"D01": msg1, "D02": msg2,
                           "D04a": d04a, "D04b": d04b, "D04c": d04c,
                           "D05a": d05a, "D05b": d05b_in, "D05c": d05c,
                           "D06": d06, "D07": f"{level}:{reason}",
                           "verifiers": {k: v["verifier"] for k, v in slots.items()}})
    return {"event_id": sol.event_id, "profile": sol.profile,
            "rule_version": rule.get("rule_version", "pyhasalmi-v1"),
            "level": level, "reason": reason,
            "d01": msg1, "d02": msg2, "slots": slots, "traces": traces,
            "evidence": {"supporting": geo["supporting"],
                         "contradicting": geo["contradicting"]},
            "trace_path": "", "audit_id": audit_id, "audit": audit,
            "report_zh": report_zh}


# 采场取芯→实验室标定清单 (纯代码披露, LLM/阈值不改; 质量旗未升至 OK_MEASURED 前 L-SD 不出 HIGH)
CALIBRATION_BACKLOG = (
    "五、院士理论标定清单（须采场取岩芯回实验室实测，替换 OK_ASSUMED 后方可升级 OK_MEASURED）："
    "① L-STATIC 静载：σ_static 实测地应力（套芯应力解除/水压致裂，替换 ρgh 代理）；"
    "σ_c 本矿各岩性岩芯单轴抗压 UCS（替换文献区间抽样，同时定 σ_c 离散与围压校正）。"
    "② L-DYN 动扰：本矿 PPV_c 与波形 PPV 标定（PAZ 去仪器响应后，使 e=PPV/PPV_c 替代 e=E/VA 代理）。"
    "③ L-SD 叠加：e0 按本矿历史岩爆/无岩爆样本 ROC 拟合，并拟合 MEDIUM/HIGH 阈值；"
    "e0_calibrated=false 时封顶 MEDIUM、HIGH 禁止。"
    "④ L-RETAIN 储能对照：本矿岩芯单轴/循环加卸载试验测 k、CEF=Ue−Ua、WET_P=Ue/Ud，"
    "替换 lab_db 文献值（试件级只作对照，禁直套事件级 CEF）。"
    "⑤ μ/ρ/Vs：采场岩芯波速与密度实测校核一维速度模型。"
    "未取得上述实测前，本报告 L 桶数值仅供趋势解释，不作岩爆定级依据。"
)


def assemble_zh(event_id: str, level: str, reason: str, geo: dict, trend: dict,
                mech: dict, slots: dict) -> str:
    """纯代码四段中文报告组装。LLM 文本只进解释段引用, 等级/数值由代码写定."""
    sup = "; ".join(f"{s.get('doc_id')}[{s.get('title')}]" for s in geo.get("supporting", [])[:4]) or "无相似案例"
    con = "; ".join(f"{c.get('doc_id')}[{c.get('title')}]" for c in geo.get("contradicting", [])[:4]) or "无矛盾案例"
    # 报告正文写入 LLM 完整四段(观察/依据/解释/不确定性), 不截断; 完整文本亦存于 slots 与 llm_traces
    def _seg(slot: str) -> str:
        return (slots.get(slot, {}).get("output", {}).get("explanation", "") or "").strip()
    d05_txt, d04_txt, d06_txt = _seg("D05"), _seg("D04"), _seg("D06")
    downgraded = any(v.get("downgraded") for v in slots.values())
    llm_note = "（LLM 解释槽部分降级, 以下解释段为模板兜底, 数值以解算表为准）" if downgraded else ""
    t = trend.get("T", {})
    lines = [
        f"事件 {event_id} 诊断报告{llm_note}",
        f"一、地质背景: supporting[{sup}] contradicting[{con}]。{d06_txt}",
        f"二、趋势研判: T-B={t.get('T-B')} T-EI={t.get('T-EI')}(flag={trend.get('T-EI_flag')}) "
        f"DME={trend.get('DME')}。{d04_txt}",
        f"三、机理分析: s={mech.get('STATIC')} e={mech.get('DYN')} Isd={mech.get('SD')} "
        f"retain={mech.get('RETAIN')} SIGA={mech.get('SIGA')} DSIG={mech.get('DSIG')} VA={mech.get('VA')}。"
        f"{d05_txt}",
        f"四、等级结论: {level} | {reason} (D07 纯代码定级, LLM 未参与)",
        CALIBRATION_BACKLOG,
    ]
    return "\n".join(lines)
