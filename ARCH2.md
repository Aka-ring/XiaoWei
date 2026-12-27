# 数字总工 V4 · 小微垂直智能体架构（ARCH2）

> **版本**：V4.0 / ARCH2  
> **日期**：2026-12-27  
> **产品名**：小微（Pyhäsalmi 矿山垂直智能体）  
> **定位**：确定性优先 · 可审计 · 可解释 —— 面向芬兰 Pyhäsalmi 深部金属矿的「小微」智能体研判与处置 Demo  
> **继承**：`ARCH.md` V2.7 §6 理论冻结、§10 八条红线一字不动；本文件只定义 V4 产品形态、三大新模块（RAG / 知识库 / Harness）、MCP 服务与三页交互。  
> **工程**：`../小微-V4-Demo/`（独立新工程；旧仓 `数字总工 V4` 只读不改，作为代码与数据真源）。

---

## 0. 一句话与汇报故事

> **K1 提前算完、K2 提前解释完，小微不再「现场算数」，只在确定性内核与 MCP 工具之上做受约束的自然语言调度；每一次报告、无人机派发、3D 演进都有可回查的 Trace。**

明天导师演示主线（全链真调，不用假数据）：

1. 在 **K3 小微对话页**输入自然语言，例如「帮我详细诊断 `PYHASALMI_catalog_7059_seismic_events_00001`」「这个事件要不要派无人机」「把 W60_real 这 60 天的演进画出来」；
2. 小微意图路由 → MCP `tools/call` → 跳转对应功能子视图：
   - **诊断报告**：四段中文报告 + D01–D08 八步灯 + 三槽四段式 COT + verifier 章 + RAG 证据；
   - **无人机派发**：propose → contract(`bounds_digest`) → HITL 人工审批 → dispatch 验 `contract_hash`；
   - **3D 地质演进**：ECharts 散点按帧演进 + 帧数封顶 300 + `N<50` 短路；
3. 在 **K4 MCP 服务演示页**查看 MCP `tools/list`、真实 JSON-RPC 2.0 请求/响应报文与调用链；
4. 在 **K5 审计页**（LangSmith/Langfuse 式）沿 Trace 时间线逐 Span 核对输入、输出、数值 grounding、审批与动作日志。

---

## 1. 分层架构（K0–K5）

```mermaid
flowchart TB
  K0["K0 只读数据快照<br/>processed/*.jsonl + wave_stats + serving.sqlite + rag_fts5.sqlite"]
  K1["K1 确定性解算内核<br/>21 公式零 LLM<br/>executor.solve_event + window.py"]
  K2["K2 诊断解释内核<br/>D01-D08 + 三槽 COT + Verifier<br/>D07 纯代码定级"]
  PRE["预计算管线<br/>8113 K1+D07 全量<br/>锚点/Top-K K2 报告 + llm_traces"]
  KB["知识库模块<br/>knowledge_manifest.json<br/>目录/波形/地质/试验库/标定/案例/文献"]
  RAG["RAG 模块<br/>FTS5 + mine_id 硬过滤<br/>中英双查 + LIKE 兜底 + 引用溯源"]
  HARN["小微 Harness<br/>意图路由 + 四段式 COT + 双温<br/>grounding + 红线 + 降级 + traces"]
  MCP["K4 MCP Server<br/>JSON-RPC 2.0 stdio/SSE<br/>tools/list + tools/call + resources"]
  K3["K3 小微交互页<br/>自然语言 + 三功能子视图"]
  K5["K5 审计页<br/>Trace 时间线 + Span 详情 + 指标看板"]

  K0 --> K1 --> K2 --> PRE
  K0 --> KB --> RAG --> K2
  PRE --> MCP
  K3 --> HARN --> MCP
  MCP --> K2
  MCP --> K5
  HARN --> K5
  K5 -.只读审计.-> K0
```

### 1.1 各层边界与可见性

| 层 | 角色 | 对用户可见？ | 确定性 | 备注 |
|---|---|---|---|---|
| K0 | Pyhäsalmi 只读数据快照 | 否 | 100% | 不含 561M `.mseed` 原始波形，含已计算的 `wave_stats.json`（2722 事件） |
| K1 | 21 条冻结公式（`W-*/E-*/L-*/T-*`） | 否（封装内核） | 100%，零 LLM | 复用 `kernel1_solver/registry.py`、`executor.solve_event` |
| K2 | D01–D08 硬编码诊断链 | 否（封装内核） | D01/D02/D03/D07/D08 纯代码；D04/D05/D06 受约束解释 | 复用 `kernel2_diag/report.py:diagnose_event` |
| Harness | 小微意图路由 + 受约束对话 | 间接（通过 K3 对话） | 路由纯代码，解释受 Verifier 约束 | 新增 `harness/` 包 |
| K3 | 小微智能体交互页 + 三子视图 | **是（页 1）** | 动作由 contract/HITL 纯代码门控 | 新增前端 |
| K4 | 真实 MCP 服务与演示页 | **是（页 2）** | 协议层纯代码 | 新增 `mcp_server/` 包 |
| K5 | Trace 审计平面 | **是（页 3）** | 只读 | 新增前端 |

### 1.2 继承的八条红线（ARCH.md §10，不可协商）

1. 解算零 LLM：K1 纯 Python；LLM 禁选公式、禁改阈值、禁补缺值、禁定等级（D07 纯代码）。
2. 缺参只记 `UNAVAILABLE + 原因`，禁默认值、禁 NaN/Inf；`event` 一字节不动；`wave_stats.json` 单源运行时 join。
3. 未标定不出颜色等级：`L-SD UNCALIBRATED → 封顶 MEDIUM 且禁 HIGH`；主力 `UNAVAILABLE → 最高 LOW`；`HIGH` 须已标定 + `approved=true`。
4. 禁跨矿：`mine_id=pyhasalmi` 硬过滤，RAG 无 `mine_id` 直接拒绝；阈值不迁移。
5. K3 无审批禁发外部动作；`LOW/UNKNOWN → none`；`MEDIUM+UNCALIBRATED` 视同 HIGH；dispatch 必比对 `contract_hash`。
6. P0 不做：全矿三维孪生、真机调度、多模态视频、神经符号；不引入 ReAct 自主规划。
7. 数据只增不改，新 `as_of` 插新版本；检索与定级 SQL 必带 `mine_id`。
8. COT 数值必须回查 `SolutionTable`（`event_id + formula_id`，`abs < 1e-9`），`verifier_result` 不过不进 D07。

---

## 2. 数据基线与预计算（K0 + M1）

### 2.1 冻结输入

- Pyhäsalmi，DOI `10.25171/InstGeoph_PAS_ISEPOS-2017-015`，窗口 2010-10-01 ~ 2011-03-31，EPSG:7423。
- 8113 事件（7059 天然 + 908 爆破 + 73 macroevent + 73 对应），`event` 逐行冻结；增强表 `pyhasalmi_events_augmented.jsonl` 只长 `ctx`；`mu=33.075GPa OK_MEASURED`，其余 `OK_ASSUMED`。
- `wave_stats.json`：2649 `.mseed` → 2722 事件命中，STEIM1/2 解码 `xn_fail=0/105073`，PPV 单位为 `counts_UNCALIBRATED`（禁冒充 mm/s）。
- 窗口：`W60_real`（2821 天然，60d，Mc=-1.0），`W20_real`（20 事件，`N<50` 整桶 `UNAVAILABLE`）。

### 2.2 预计算产物（上线前离线跑完，随镜像只读打包）

| 产物 | 范围 | 关键真值（门禁） |
|---|---|---|
| `serving.sqlite:event_store / event_index / event_levels` | 8113 全量 K1 + D07 | `event_levels=8113`；W60 MEDIUM=2796 / LOW=25 / HIGH=0 |
| `serving.sqlite:window_stats` | W60_real / W20_real | W60 `T-B=0.9988`、`T-EI=-0.2414 (R²=0.200 UNCALIBRATED)`、`T-BEN=153647.9`、`T-RATE=46.6`；W20 四格 `N_lt_50` |
| `precomputed/reports/*.json` | 锚点 `..._00001` + W60 Top-K 20 事件 K2 三槽报告 | 锚点 `L-SD=89.51 UNCALIBRATED / MEDIUM / HIGH forbidden`；三槽 `verifier pass` |
| `audit_snapshot.db` | 上述报告的 `audit_log + llm_traces` | 每报告 3 条 traces（D04/D05/D06），`prompt_version`/`model`/`temp` 全落盘 |

> 8113 全量只跑 K1 + D07（零 LLM，约 65 秒）；K2 三槽真链只预生成锚点与 Top-K，避免不必要的 LLM 调用成本。运行时若用户询问未预生成事件，小微按同一真链现算并双写，输入指纹 `src_hash` 命中即秒回。

---

## 3. 三大新模块规格

### 3.1 RAG 模块（`knowledge/rag.py`，底座 `kernel2_diag/rag.py`）

- **后端**：SQLite FTS5（`rag_fts` + `rag_docs`），零外部依赖；`mine_id` 列硬过滤，缺 `mine_id` 断言失败。
- **检索策略**：中文关键词 → 英文等价变体（10 词表 `ZH_EN`）+ FTS `OR` 拼接 + 按 `doc_id` 去重保序；FTS 全失败走 LIKE 兜底并标 `_retrieval`。
- **引用溯源**：命中 `doc_id` 经 `sop.d06_evidence_pack` 分为 `supporting` / `contradicting`，只允许解释证据，**禁选公式、禁迁移阈值**；报告草案 `doc_ids` 必须落在 D06 集合内（`verifier_report` 校验）。
- **评测指标**：`recall@6`（中英各一组种子问句）、`mine_id` 越权拒绝率 100%、`doc_id` 在报告中的可回溯率 100%。
- **契约**：`search(db_path, query, mine_id, limit=5) -> list[dict]`，返回 `doc_id/title/body/source_ref/doc_type/lithology`。

### 3.2 知识库模块（`knowledge/manifest.py` + `knowledge/data/knowledge_manifest.json`）

Pyhäsalmi 专属知识资产分层与版本化，作为 RAG 的入库真源：

| 类别 | 来源文件 | 质量旗 | 用途 |
|---|---|---|---|
| 目录与波形统计 | `pyhasalmi_events_augmented.jsonl`、`wave_stats.json` | `OK_MEASURED` | K1 解算输入 |
| 地质中间件 | `pyhasalmi_geology.json`（Vp5.5/Vs3.5、99 孔 10796 段、260 爆破靶点） | `OK_MEASURED` | `mu` 与岩性证据 |
| 试验库 | `lab_db_pyhasalmi.json`（4 岩性 k/CEF/WET_P/UCS） | `OK_ASSUMED` | `L-RETAIN` 对照，禁直套事件级 CEF |
| 标定清单 | `kernel2_diag/report.py:CALIBRATION_BACKLOG` | `OK_ASSUMED` | 披露 `e0_calibrated=false` 等缺口 |
| RAG 种子文档 | `rag_fts5.sqlite`（7 篇中英双语：地质/支护/爆破判别/大事件/事件率/岩性 UCS） | `OK_ASSUMED` | D06 解释证据 |
| 论文文献 | `literature/*.pdf`（MedGuard、Verifier Engineering、ReAct、Pyhäsalmi EPOS 等） | 文献参考 | 方法论背书，不参与定级 |

清单条目 schema：`{doc_id, mine_id, category, title, source_ref, quality_flag, as_of, sha256, rag_indexed}`。构建命令：`python scripts/build_knowledge.py`，产出清单 + 校验哈希 + RAG 索引自检（中英召回各 >=1）。

### 3.3 小微 Harness 框架（`harness/`）

> 原则：**确定性路由 + 受约束解释 + 结构性可审计**。不让 LLM 自由规划工具，不让 LLM 碰数值和等级。

1. **意图路由器（纯代码）** `harness/router.py`：
   - 正则 + 关键词 + 事件 ID/窗口 ID 抽取，输出 `{intent, event_id, window_id, tool, view, confidence}`。
   - 意图覆盖范围：`diagnose_report`（详细诊断报告）、`dispatch_drone`（是否派发无人机）、`generate_3d_evolution`（地质三维演进图）、`get_solution`（查解算表）、`rag_search`（查知识库）、`get_audit_trace`（查审计）、`window_summary`（时段微震概况）、`mcp_info`（按需求展开 MCP 服务）、`fallback_chat`（闲聊/澄清）。
   - 路由不命中或低置信度 → 澄清话术，不擅自调用工具。
2. **四段式 COT 与双温**：继承 `kernel2_diag/provider.py` 与 `prompts/*.md`：`观察 → 依据 → 解释 → 不确定性`；事实槽 `temp=0.0`，假设槽 `temp=0.7`；`prompt_version` 版本化落 `llm_traces`。
3. **Verifier 门**：`kernel2_diag/verifier.py`（Pydantic + `red_lines.py` + `cited` 数值 `abs<1e-9` 回查）+ `kernel3_agent/verifier_{report,drone,3d}.py`；不过则降级 `LLM_UNAVAILABLE` 中文模板，不带异常堆栈。
4. **动作门控**：`propose` 纯代码查表 → `contract` 含 `bounds_digest` → HITL `PENDING/APPROVED` → `dispatch` 比对 `contract_hash + bounds`；无审批 403。
5. **全量 Trace**：每一次小微对话、每一次 MCP 调用、每一次 verifier 结果都写 `audit_log / llm_traces / agent_action_log`，由 K5 展示。

---

## 4. K4 MCP 服务契约（`mcp_server/`）

### 4.1 传输与协议

- **真实 MCP**：JSON-RPC 2.0，方法 `initialize`、`tools/list`、`tools/call`、`resources/list`、`resources/read`、`ping`。
- **传输**：`stdio`（本地/CI/Claude Desktop 可接）+ `SSE`（云端 HTTP，FastAPI `/mcp/sse` 与 `/mcp/messages`）；SSE 同源于后端服务，BFF 只读展示报文。
- **鉴权与隔离**：云端 `MCP_API_KEY` Header；所有工具强制 `mine_id=pyhasalmi`，否则返回 `-32602 Invalid params`。

### 4.2 工具清单（每工具均有 JSON Schema + 测试）

| 工具名 | 入参（必填） | 出参 | 门控 |
|---|---|---|---|
| `diagnose_report` | `event_id`, `mine_id` | `level, reason, report_zh, slots, evidence, audit_id, cached` | D01 阻断 → UNKNOWN；数值回查 |
| `dispatch_drone` | `event_id, level, approval_id, contract_hash, mine_id` | `proposal, contract, dispatch, verifier` | 未 APPROVED / hash 不符 / 越界 → 403 |
| `generate_3d_evolution` | `window_id, event_ids, coords, mine_id` | `spec{mode,frames,ids,narration}, verifier, ok` | `N<50 → unknown-short` 不调 LLM；`frames<=300` |
| `get_solution` | `event_id`, `mine_id` | `EventSolution{(W,E,L) cells, unavailable}` | 零 LLM，读预计算/现算 |
| `window_summary` | `mine_id`, `window_id?` | `{kpi, cells, trend, todos}` | 复用服务层 D07 物化，零重算、零 LLM |
| `rag_search` | `query`, `mine_id`, `limit?` | `hits[{doc_id,title,source_ref,...}]` | 无 `mine_id` 拒绝 |
| `get_audit_trace` | `audit_id?`, `event_id?`, `mine_id` | `{audits, traces, tasks, actions}` | 只读，不产生新 `audit_id` |

### 4.3 MCP resources

`mcp://pyhasalmi/knowledge/manifest`（知识库清单）、`mcp://pyhasalmi/config/thresholds`（只读阈值）、`mcp://pyhasalmi/anchors/00001`（锚点真值）。

---

## 5. 产品页面规格（生产态单页工作台，蓝白配色）

全局导航只展示「小微工作台」，不出现 K1–K5 编号；`/k4`、`/k5` 与 `/k3/*` 物理路由保留作按需调用与回归契约，但不进入主导航。视觉为蓝白生产配色（画布 `#f3f7ff`、卡片白、主蓝 `#1d4ed8`、正文 `#0f172a`），中文优先、等宽数字。

### 5.1 小微生产工作台（`/k3`，根路径 `/` 自动进入）

- **三栏布局**：左侧能力导航（诊断单个事件、分析时段微震、地质演进视图、无人机复核、MCP 服务与工具、审计与调用链）、中央对话流、右侧当前上下文与安全边界。
- **自然语言交互**：用户输入 → `harness/router.py` 纯代码意图路由 → MCP 工具 → 对话内结构化卡片：
  1. **诊断报告卡**：等级徽章、D01–D08 摘要、四段式 COT（D04/D05/D06 切换）、RAG 证据溯源。
  - **过程透明与多轮上下文**：每条回复附可折叠「小微推理过程」（识别意图 → 确定性工具 → 物理内核/物化快照 → Verifier 校验 → 风险门控 → 结论卡片，附真实耗时），请求时传入会话级 `context`（最近 `event_id / window_id / last_intent`），纯代码解析「它 / 这个事件 / 这段时间 / 继续」等指代并给出下一步追问建议；不让 LLM 规划工具、不编造数值。
  2. **时段微震卡**：窗口 KPI、T-* 窗口统计、趋势柱状图、优先待核查事件（`window_summary`，复用于 W60_real 等窗口）。
  3. **演进视图卡**：ECharts 平面投影 + 深度示意、帧滑杆/播放、N<50 短路提示、frames≤300。
  4. **危险主动弹窗**：诊断或时段研判命中 MEDIUM/HIGH 管控区间时弹出「是否派发无人机复核」，走 propose → contract → HITL 审批 → contract_hash 门控 → dispatch 回执；不自动派发。
- **按需展开**：仅当用户自然语言要求「MCP 服务 / 工具列表」或「审计 / Trace / 调用链」时，在对应消息下内联展开 MCP 控制台或 Trace 时间线/Span 面板（复用 K4Console / Audit 组件，无独立导航入口）。
- 首屏无脚手架文案（不展示快捷示例标题、功能子视图列表、锚点真值卡）。

### 5.2 按需 MCP 控制台（`K4Console`，仅自然语言触发）

`tools/list`（12 工具）、`resources/list`（3 资源）、JSON 参数 → 真实 `POST /mcp/rpc`，展示请求/响应报文、耗时、门控错误演示（缺 mine_id -32602、未审批 403、篡改 contract_hash 403、W20 短路）。

### 5.3 按需审计 Trace 面板（`Audit`，仅自然语言触发）

Trace 时间线、Span 详情、四段式 COT / Verifier / contract_hash、指标看板（Trace 数、Verifier 通过率、LLM 降级 Span、红线违例 0）与四表计数；阈值只读。

## 6. 云端双服务部署（GitHub + Vercel + Render，Python 原生无 Docker）

```mermaid
flowchart LR
  GH["GitHub 单仓"] --> Vercel["Vercel: Next.js (K3/K4/K5)"]
  GH --> Render["Render Web Service: Python 3.11 原生"]
  Vercel -->|"/bff → BACKEND_BASE_URL"| Render
  Render --> Snapshot["只读物化快照 (随仓: serving/rag/processed/precomputed)"]
  Render --> PG["Render Postgres (可选: audit_log, llm_traces, hitl_tasks, agent_action_log)"]
```

- **前端**：Vercel，Root Directory `frontend`，`npm run build`；`BACKEND_BASE_URL` 指向 Render 后端，`/bff/:path*` 代理到后端；密钥不进前端。
- **后端**：Render Web Service（Python 3.11 原生，不用 Docker），Root Directory `.`；`pip install -r requirements.txt`，`uvicorn app.xiaowei:app --host 0.0.0.0 --port $PORT`，同源提供 `/v1/*` 与 `/mcp/rpc` / `/mcp/sse`；只读快照随 GitHub 仓库部署，环境变量 `MCP_API_KEY`、`DATABASE_URL`、`LLM_PROVIDER`、`DEEPSEEK_API_KEY`（或降级 `mock`）。
- **无状态化**：本地 SQLite 仅作只读快照；新审计/HITL/动作日志写 Render Postgres（同一 schema，M7 适配 `store/db.py` 抽象）。容器重启不丢审计；未迁移的临时内存状态不作依赖；未接 Postgres 时重启会丢新增 Trace/HITL，只读物化快照不受影响。
- **健康检查**：`GET /v1/xiaowei/health` 与 `GET /mcp/health`，返回生产路由 `/`、工具数（12）、资源数与快照状态。

---

## 7. 完成度核验矩阵（逐项门禁：一项达成才进下一项）

| 阶段 | 交付物 | 测试文件 | 关键断言 / 通过标准 |
|---|---|---|---|
| M0 | 新工程 + `ARCH2.md` + 44 项基线回归 | 继承 `tests/*.py` | 44 passed；旧仓无改动 |
| M1 | `scripts/precompute.py` + `precomputed/` | `tests/test_precompute.py` | `event_levels=8113`、锚点 `L-SD=89.51 UNCALIBRATED / MEDIUM`、W60 四项 T 真值、W20 `N_lt_50`、快照 sha256 固定 |
| M2 | `knowledge/manifest.py` + `knowledge/rag.py` | `tests/test_kb_rag.py` | manifest 哈希与入库一致、`mine_id` 必填、跨矿拒绝、中英召回各 >=1、D06 证据集非空 |
| M3 | `harness/router.py` + `mcp_server/`（stdio/SSE） | `tests/test_harness_mcp.py` | 全意图路由、`tools/list` 十工具、`tools/call` 真调、数值 `<1e-9`、无审批 403、hash 篡改 403 |
| M4 | K5 审计页 | `tests/test_k5_audit.py` + 前端单测 | Trace→Span 串通 `audit_id/trace_id/contract_hash`、指标与四表计数一致、阈值只读 |
| M5 | K3 小微页 + 三子视图 | `tests/test_k3_xiaowei.py` + Playwright E2E | 自然语言触发三功能正确跳转、报告等级==D07、HITL 门控、3D `frames<=300`、W20 短路 |
| M6 | K4 MCP 演示页 | `tests/test_k4_mcp_page.py` + E2E | 十工具可见、实调成功、四个错误演示返回真实拒绝报文、审计落盘 |
| M7 | 全链验收 + 云部署 | `tests/test_e2e_acceptance.py` | 全链 K3→K4→K5、部署冒烟 |
| M8 | 生产形态重构 | `tests/test_prod_agent_ui.py` | 100% 门禁：蓝白配色、对话卡片、主动无人机弹窗、按需 K4/K5、时段总结真值 |

---

## 8. 诚实声明与已知边界

- **无真实岩爆正样本**：Pyhäsalmi 无岩爆标签，W60 的 HIGH=0 源于 `e0_calibrated=false` 红线封顶，这是真值不是缺陷；汇报不声称「岩爆预测准确率」。
- **PPV 未去仪器响应**：`W-PGA` 单位为 `counts_UNCALIBRATED`，`L-DYN` 走 `e=E/VA` 代理；`e0` 为背景中位数假设，全部 `OK_ASSUMED` 一路披露到 D07。
- **3D 演进为平面投影 + 深度示意**，非真三维引擎；报告 PDF 为占位未落码。
- **小微不是自主规划 Agent**：不采用 ReAct 自主选工具，意图路由纯代码，所有数值和等级来自内核；这是安全关键域的刻意设计。
