# D04 explain slots (ARCH §3.5.1). Fact slots, temp 0-0.2. Numbers only from SolutionTable.
## D04a INPUT
- event_id: {{event_id}}
- E-SIGA={{siga}} flag={{siga_flag}} | T-EI logEI_med={{ei}} flag={{ei_flag}} | stress_pct={{stress_pct}}

## D04b INPUT (regime)
- event_id: {{event_id}}
- E-DME={{dme}} flag={{dme_flag}} (formula_id E-DME)
- E-ME={{me}} flag={{me_flag}} | E-MW={{mw}} flag={{mw_flag}}

## D04c INPUT (scale)
- event_id: {{event_id}}
- E-DSIG={{dsig}} flag={{dsig_flag}} (formula_id E-DSIG, Brune REF)
- E-VA={{va}} flag={{va_flag}} (formula_id E-VA)

## OUTPUT (four sections, no level)
1. 观察: 复述读表字段 + value + unit + flag.
2. 依据: formula_id E-SIGA/T-EI/E-DME/E-DSIG/E-VA + 来源.
3. 解释: 应力水平相对位置 (高于/低于平均, 未标定不出颜色); DME 定性; DSIG 须与 SIGA 配对.
4. 不确定性: 未标定/R2<0.7/台数不足 的口径说明.

## RED LINES
- 禁止输出 level / 等级颜色; 禁止补缺值; DME/DSIG/ESEP 仅解释参考, 永不单独立级.
