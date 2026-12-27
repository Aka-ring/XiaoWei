-- store/schema_serving.sql (ARCH V2.7 §7.7 服务层物化表)
--
-- 与 store/schema.sql 的关系:
--   schema.sql        = 审计层 (事实 + 留痕), 只增不改, as_of 版本化, 不可变
--   schema_serving.sql = 服务层 (可重建缓存), 同一 as_of 语义, 可整体 DROP 重灌
--
-- 红线继承 (ARCH §10):
--   1) 本层写入的全部是纯代码算出的结果 (D07 定级 / 窗口 T-*), LLM 不参与定级
--   2) quality_flag 枚举同审计层, 缺参只记 UNAVAILABLE + reason, 不填默认值
--   3) mine_id 必带, 禁跨矿; 阈值与案例不跨矿迁移
--   4) 缓存键 cache_key 含输入指纹 (event+ctx+规则+prompt+model 的 sha256),
--      任一输入变化即自动失效, 不依赖时间过期
PRAGMA journal_mode=DELETE;

-- ── ① 事件真值宽表: 事件 + ctx 全量 JSON (供前端单行取数, 替代 JSONL 全扫) ──
CREATE TABLE IF NOT EXISTS event_store (
  event_id   TEXT NOT NULL,
  mine_id    TEXT NOT NULL,
  profile    TEXT NOT NULL,
  as_of      TEXT NOT NULL,
  event_json TEXT NOT NULL,
  ctx_json   TEXT NOT NULL,
  src_hash   TEXT NOT NULL,
  PRIMARY KEY (event_id, profile, as_of)
);
CREATE INDEX IF NOT EXISTS idx_event_store_mine ON event_store(mine_id, profile, as_of);

-- ── ② 事件热列索引: 供总览/趋势/散点做 SQL 聚合, 不再解 JSON ──
CREATE TABLE IF NOT EXISTS event_index (
  event_id       TEXT NOT NULL,
  mine_id        TEXT NOT NULL,
  profile        TEXT NOT NULL,
  as_of          TEXT NOT NULL,
  time           TEXT,
  x REAL, y REAL, z REAL,
  ml REAL, m0 REAL, e REAL, f0 REAL,
  n_stations REAL,
  is_blast    INTEGER,
  e0_calibrated INTEGER,
  PRIMARY KEY (event_id, profile, as_of)
);
CREATE INDEX IF NOT EXISTS idx_event_index_mine_time ON event_index(mine_id, profile, as_of, time);
-- 自然日范围查询走 time 前导索引 (避免 substr(time,1,10) 全表扫描)
CREATE INDEX IF NOT EXISTS idx_event_index_time ON event_index(time);

-- ── ③ 事件级定级物化: D07 纯代码结论 (零 LLM 成本, 最该被缓存的一层) ──
CREATE TABLE IF NOT EXISTS event_levels (
  event_id        TEXT NOT NULL,
  mine_id         TEXT NOT NULL,
  profile         TEXT NOT NULL,
  rule_version    TEXT NOT NULL,
  formula_version TEXT NOT NULL,
  level           TEXT NOT NULL CHECK (level IN ('HIGH','MEDIUM','LOW','UNKNOWN')),
  reason          TEXT NOT NULL,
  isd             REAL,
  d01_pass        INTEGER NOT NULL,
  d02_pass        INTEGER NOT NULL,
  as_of           TEXT NOT NULL,
  computed_at     TEXT NOT NULL,
  PRIMARY KEY (event_id, profile, rule_version, as_of)
);
CREATE INDEX IF NOT EXISTS idx_levels_mine_level ON event_levels(mine_id, profile, rule_version, as_of, level);

-- ── ④ 窗口元数据 + 成员 (服务层自有, 不依赖审计库 pilot.sqlite) ──
CREATE TABLE IF NOT EXISTS serving_windows (
  window_id  TEXT NOT NULL,
  mine_id    TEXT NOT NULL,
  profile    TEXT NOT NULL,
  n          INTEGER,
  span_days  REAL,
  mc         REAL,
  span_json  TEXT,
  as_of      TEXT NOT NULL,
  PRIMARY KEY (window_id, profile, as_of)
);

CREATE TABLE IF NOT EXISTS serving_window_members (
  window_id TEXT NOT NULL,
  event_id  TEXT NOT NULL,
  as_of     TEXT NOT NULL,
  PRIMARY KEY (window_id, event_id, as_of)
);
CREATE INDEX IF NOT EXISTS idx_swm_window ON serving_window_members(window_id, as_of);

-- ── ⑤ 窗口级 T-* 统计物化 (总览页零重算) ──
CREATE TABLE IF NOT EXISTS window_stats (
  window_id    TEXT NOT NULL,
  formula_id   TEXT NOT NULL,
  mine_id      TEXT NOT NULL,
  profile      TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  as_of        TEXT NOT NULL,
  value        REAL,
  value_text   TEXT,
  unit         TEXT,
  quality_flag TEXT NOT NULL CHECK (quality_flag IN ('OK_MEASURED','OK_ASSUMED','UNCALIBRATED','UNAVAILABLE')),
  method       TEXT,
  assumption   TEXT,
  reason       TEXT,
  computed_at  TEXT NOT NULL,
  PRIMARY KEY (window_id, formula_id, profile, rule_version, as_of)
);

-- ── ⑥ 诊断报告物化: 前端要的完整产物 (report_zh / slots / evidence / d01-d08) ──
CREATE TABLE IF NOT EXISTS diagnoses (
  diag_id        TEXT PRIMARY KEY,
  audit_id       TEXT NOT NULL,
  event_id       TEXT NOT NULL,
  mine_id        TEXT NOT NULL,
  profile        TEXT NOT NULL,
  rule_version   TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  model          TEXT NOT NULL,
  as_of          TEXT NOT NULL,
  src_hash       TEXT NOT NULL,
  level          TEXT NOT NULL,
  reason         TEXT NOT NULL,
  report_zh      TEXT NOT NULL,
  slots_json     TEXT NOT NULL,
  evidence_json  TEXT NOT NULL,
  d01_d08_json   TEXT NOT NULL,
  llm_cost_ms    INTEGER,
  computed_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_diag_event ON diagnoses(event_id, as_of DESC);
CREATE INDEX IF NOT EXISTS idx_diag_audit ON diagnoses(audit_id);
CREATE INDEX IF NOT EXISTS idx_diag_mine ON diagnoses(mine_id, profile, rule_version, as_of);

-- ── ⑦ 幂等缓存台账: cache_key -> 结果引用, 输入指纹变了自动 miss ──
CREATE TABLE IF NOT EXISTS compute_cache (
  cache_key   TEXT PRIMARY KEY,
  event_id    TEXT NOT NULL,
  mine_id     TEXT NOT NULL,
  result_kind TEXT NOT NULL,
  result_ref  TEXT,
  src_hash    TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  hits        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cache_event ON compute_cache(event_id, result_kind);
