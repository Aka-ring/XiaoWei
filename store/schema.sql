-- store/schema.sql (ARCH V2.2 §7.4-7.6 + §9 ServingTables)
-- P0: sqlite3 CLI directly executable. Only增不改 via as_of versioning.
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS events (
  event_id TEXT NOT NULL,
  mine_id TEXT NOT NULL DEFAULT 'pyhasalmi',
  time TEXT,
  x REAL, y REAL, z REAL,
  ml REAL, m0 REAL, e REAL, f0 REAL,
  signal_ref TEXT,
  profile TEXT NOT NULL,
  as_of TEXT NOT NULL,
  src_hash TEXT,
  PRIMARY KEY (event_id, as_of)
);
CREATE INDEX IF NOT EXISTS idx_events_mine ON events(mine_id);
CREATE INDEX IF NOT EXISTS idx_events_profile ON events(profile);

CREATE TABLE IF NOT EXISTS cells (
  event_id TEXT NOT NULL,
  formula_id TEXT NOT NULL,
  value REAL,
  value_text TEXT,
  unit TEXT,
  quality_flag TEXT NOT NULL CHECK (quality_flag IN ('OK_MEASURED','OK_ASSUMED','UNCALIBRATED','UNAVAILABLE')),
  method TEXT,
  assumption TEXT,
  formula_version TEXT NOT NULL DEFAULT 'v2.0',
  as_of TEXT NOT NULL,
  PRIMARY KEY (event_id, formula_id, as_of)
);
CREATE INDEX IF NOT EXISTS idx_cells_formula ON cells(formula_id);

CREATE TABLE IF NOT EXISTS windows (
  window_id TEXT NOT NULL,
  mine_id TEXT NOT NULL DEFAULT 'pyhasalmi',
  n INTEGER,
  span_days REAL,
  mc REAL,
  profile TEXT NOT NULL,
  as_of TEXT NOT NULL,
  PRIMARY KEY (window_id, as_of)
);

CREATE TABLE IF NOT EXISTS window_members (
  window_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  as_of TEXT NOT NULL,
  PRIMARY KEY (window_id, event_id, as_of)
);

-- RAG (§7.4)
CREATE TABLE IF NOT EXISTS rag_docs (
  doc_id TEXT PRIMARY KEY,
  mine_id TEXT NOT NULL,
  doc_type TEXT,
  lithology TEXT,
  title TEXT,
  body TEXT,
  source_ref TEXT,
  created_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS rag_fts USING fts5(title, body, content='rag_docs', content_rowid='rowid');
CREATE TRIGGER IF NOT EXISTS trg_rag_ai AFTER INSERT ON rag_docs BEGIN
  INSERT INTO rag_fts(rowid, title, body) VALUES (new.rowid, new.title, new.body);
END;

-- Audit / HITL (§7.5; V2.7: audit_log 增 as_of 列 + 事件索引, 版本语义与事实层对齐)
CREATE TABLE IF NOT EXISTS audit_log (
  audit_id TEXT PRIMARY KEY,
  event_id TEXT,
  profile TEXT,
  rule_version TEXT,
  as_of TEXT,
  d01_d08_json TEXT,
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_event ON audit_log(event_id, as_of DESC);
CREATE INDEX IF NOT EXISTS idx_audit_profile ON audit_log(profile, rule_version);

CREATE TABLE IF NOT EXISTS hitl_tasks (
  approval_id TEXT PRIMARY KEY,
  event_id TEXT,
  contract_hash TEXT,
  status TEXT NOT NULL CHECK (status IN ('PENDING','APPROVED','REJECTED','EXPIRED')),
  approved INTEGER,
  approver TEXT,
  decided_at TEXT
);

-- LLM harness (§7.6)
CREATE TABLE IF NOT EXISTS llm_traces (
  trace_id TEXT PRIMARY KEY,
  audit_id TEXT,
  slot TEXT,
  prompt_version TEXT,
  model TEXT,
  temp REAL,
  input_refs TEXT,
  output_json TEXT,
  verifier_result TEXT,
  seq INTEGER
);
CREATE INDEX IF NOT EXISTS idx_llm_traces_audit_seq ON llm_traces(audit_id, seq);

-- K3 action log (P1: dispatch后三Agent spec落盘, ARCH §4.3)
CREATE TABLE IF NOT EXISTS agent_action_log (
  contract_hash TEXT NOT NULL,
  approval_id TEXT NOT NULL,
  audit_id TEXT,
  agent TEXT NOT NULL CHECK (agent IN ('report','drone','3d')),
  spec_json TEXT,
  verifier_result TEXT,
  created_at TEXT,
  PRIMARY KEY (contract_hash, agent)
);
