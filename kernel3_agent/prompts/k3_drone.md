# K3-DRONE template (ARCH §4.3 Harness, P1). prompt_version: k3-drone-v1 | hyp temp 0.7
# LLM 只出 FlightProposal 草案, dispatch 永为纯代码 + verifier_drone 门控.

## INPUT (K3Context 只读)
- event_id: {{event_id}} level: {{level}} reason: {{reason}}
- mech: s={{s}} e={{e}} Isd={{Isd}} SIGA={{SIGA}} DSIG={{DSIG}}
- x/y/z: {{xyz}} (来自 events 表, 不编造坐标)
- geo supporting(支护/岩性): {{supporting_ids}}
- bounds: geofence_xy={{fence}} alt_max_m={{alt_max}} payload_whitelist={{whitelist}}

## OUTPUT (strict four sections + FlightProposal JSON)
1. 观察: 复述 level + 坐标 + mech flag.
2. 依据: formula_id 或 doc_id(支护/岩性 supporting).
3. 解释: FlightProposal{机型, 航线点位, 高度, 载荷, 禁飞检查} 草案 JSON.
4. 不确定性: 围栏外推/气象未知/载荷限制声明.
- LOW/UNKNOWN 必须 action=none; MEDIUM+UNCALIBRATED 视同 HIGH 管控分支.

## RED LINES
- 禁止直调电机/下发任务; 航点必须在 geofence 内; 载荷必须在白名单内; 高度 <= alt_max.
