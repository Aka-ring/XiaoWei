# 小微 V4 · GitHub + Vercel + Render 部署（Python 原生，无 Docker）

## 仓库结构（单仓双服务）
- `frontend/`：Next.js 14，蓝白生产态单页工作台（K4/K5 仅按需内联，不进导航） → **Vercel**
- 根目录 Python 包：`app/`、`harness/`、`mcp_server/`、`knowledge/`、`kernel1_solver/`、`kernel2_diag/`、`kernel3_agent/`、`store/`、`precomputed/`、`data/` → **Render Web Service**

## 1. GitHub
将本工程推送到 GitHub 仓库（包含只读物化快照 `data/serving.sqlite`、`data/rag_fts5.sqlite`、`precomputed/`；`.gitignore` 已排除 `frontend/node_modules`、`.venv`、561M `.mseed` 原始波形）。Vercel 与 Render 均通过 GitHub 集成自动部署。

## 2. Vercel（前端）
- Framework Preset: Next.js，Root Directory: `frontend`
- Build Command: `npm run build`，Output: `.next`
- 环境变量：`BACKEND_BASE_URL` = Render 后端公网 URL（如 `https://xiaowei-api.onrender.com`）；
  `frontend/next.config.mjs` 将 `/bff/:path*` 代理到该地址。留空则默认本地 `http://127.0.0.1:8000`。

## 3. Render（后端，Python 原生，不用 Docker）
- New → Web Service → 连接 GitHub 仓库，Root Directory: `.`（仓库根）
- Runtime: **Python 3.11**
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.xiaowei:app --host 0.0.0.0 --port $PORT`
- 环境变量：
  | 变量 | 说明 |
  |---|---|
  | `PORT` | Render 自动注入 |
  | `MCP_API_KEY` | 可选；设置后 `/mcp/*` 需 `X-MCP-API-Key` |
  | `LLM_PROVIDER` | `mock`（默认离线确定性）或 `deepseek` |
  | `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL` | 仅解释槽，永不参与定级 |
  | `DATABASE_URL` | 可选，Render Postgres 承接审计四表 |

> 注意：Render 免费层休眠，首次访问会冷启动数秒；汇报前可先触发健康检查唤醒。

## 4. 只读快照与审计持久化（诚实边界）
- 只读快照随 GitHub 仓库进入 Render 部署包：`data/serving.sqlite`（8113 全量 D07 + 窗口统计）、`data/rag_fts5.sqlite`（7 篇双语种子）、`precomputed/reports/*.json`（锚点 + Top-K 已验证三槽报告）。
- 本地/演示单机：审计四表写 `data/audit.db` 与 `data/hitl.db`。
- Render 容器磁盘临时：生产用 `DATABASE_URL` 指向 Render Postgres 承接 `audit_log / llm_traces / hitl_tasks / agent_action_log`（表结构见 `store/schema.sql`）。当前代码默认 SQLite；未接 Postgres 时重启/ redeploy 会丢失本次演示新增的 Trace/HITL，只读物化快照不受影响。

## 5. 健康检查与线上冒烟
```bash
curl $BACKEND/v1/xiaowei/health     # pages: /k3 /k4 /k5, mcp_tools
curl $BACKEND/mcp/health            # tools / resources 计数
curl -X POST $BACKEND/mcp/rpc -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"diagnose_report","arguments":{"event_id":"PYHASALMI_catalog_7059_seismic_events_00001","mine_id":"pyhasalmi"}}}'
```
