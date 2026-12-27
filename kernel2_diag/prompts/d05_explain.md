# D05 slots template (ARCH §3.5.1 four-part COT). LLM fills explanation only; numbers come from SolutionTable.
# slots: D05a/D05b/D05c | prompt_version: d05-v1 | temp policy: fact 0-0.2

## D05a INPUT (static)
- event_id: {{event_id}}
- L-STATIC s={{s_value}} unit=- flag={{s_flag}} (formula_id L-STATIC)
- unknown={{unknown}} (缺则 D05 整步 unknown)

## D05b INPUT (superposition)
- event_id: {{event_id}}
- L-STATIC s={{s_value}} unit=- flag={{s_flag}} (formula_id L-STATIC)
- L-DYN e={{e_value}} unit=J/m3 flag={{e_flag}} (formula_id L-DYN)
- L-SD I_sd={{sd_value}} unit=- flag={{sd_flag}} (formula_id L-SD)
- ctx.e0={{e0}} assumption={{e0_src}}

## D05c INPUT (retain)
- event_id: {{event_id}}
- L-RETAIN={{retain_value}} flag={{retain_flag}} (formula_id L-RETAIN, 试件级对照禁直套)

## OUTPUT (strict four sections, no level, no threshold change)
1. 观察 (observation): 复述上表字段 + value + unit + flag, 不增数字.
2. 依据 (basis): 引用 formula_id L-SD + L-STATIC + 来源 DOI/literature, 不改阈值.
3. 解释 (explanation): 解释静载水位 × 动扰石头的物理含义, 可提 e/e0 放大敏感性.
4. 不确定性 (uncertainty): 若 flag=UNCALIBRATED/OK_ASSUMED, 说明 e0 未标定 + 不出颜色等级.

## RED LINES
- 禁止输出 level / 等级颜色; 禁止补缺值; 禁止引用不在 SolutionTable 的数值.
- cited[] 必须为 [{formula_id, value}] 且与 SolutionTable 一致, 否则 Verifier 打回.
