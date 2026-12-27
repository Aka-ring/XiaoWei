# D06 explain slot (ARCH §3.5.1 + dual-temp). Hypothesis fan-out 0.7x3 + converge vote on text only.
## INPUT
- event_id: {{event_id}}
- RAG hits (mine_id={{mine_id}} filtered): {{hits}}
- L/T summary: {{summary}}

## OUTPUT (four sections, supporting/contradicting lists, no threshold migration)
1. 观察: Top-K 命中 doc_id + 异同点.
2. 依据: RAG doc source_ref, 不迁移阈值.
3. 解释: 地质类比 (高温发散 3 份后收敛投票, 只收敛文本).
4. 不确定性: 无命中则输出"无相似案例".
