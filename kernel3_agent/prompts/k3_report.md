# K3-REPORT template (ARCH §4.3 Harness, P1). prompt_version: k3-report-v1 | fact temp 0.0
# LLM 只出草案, 数值来自 K3Context, 等级只引用 D07, 不定级, 不写回解算表.

## INPUT (K3Context 只读)
- event_id: {{event_id}}
- level(D07): {{level}} reason: {{reason}}
- mech: s={{s}}({{s_flag}}) e={{e}}({{e_flag}}) Isd={{Isd}}({{Isd_flag}}) SIGA={{SIGA}} DSIG={{DSIG}} VA={{VA}}
- trend: T-B={{T-B}}({{T-B_flag}}) T-EI={{T-EI}}({{T-EI_flag}}) DME={{DME}}
- geo: supporting={{supporting_ids}} contradicting={{contradicting_ids}}
- report_zh 全文只做文风引用, 不改数值.

## OUTPUT (strict four sections, no level change)
1. 观察: 复述 level + mech/trend 字段 + flag, 不增数字.
2. 依据: 引用 formula_id(L-SD/L-STATIC/E-SIGA/T-B/T-EI) 或 doc_id(D06 集合内).
3. 解释: 矿方版行文 + 待办 JSON(支护复查/加密监测/复评窗口).
4. 不确定性: UNCALIBRATED/OK_ASSUMED 必须声明标定缺口.

## RED LINES
- level 字符串必须 == D07, 禁改等级; 数值必须回查 SolutionTable; doc_id 必须在 D06 内.
- cited[] 为 [{formula_id, value}], verifier_report 逐个 abs<1e-9 回查.
