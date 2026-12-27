"""小微 Trace 平面写入 (ARCH2 §3.3 / §5.3): 只读审计四表全量落盘。

四表: audit_log, llm_traces, hitl_tasks, agent_action_log (store/schema.sql).
Span 命名沿用 K5 LangSmith 式层级: Xiaowei.Route / MCP.ToolCall / K1.Solve /
K2.D04-D06 / Verifier / D07 / K3.Contract / HITL / Dispatch.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import re

from store import paths as P
from store import serving as S

ROOT = Path(__file__).resolve().parents[1]
_SCHEMA_SQL = (ROOT / "store" / "schema.sql").read_text(encoding="utf-8")
# 兼容旧快照：CREATE INDEX 引用尚不存在的 as_of 列时跳过（随后 ALTER 补齐）
_SCHEMA_SQL = "\n".join(
    line for line in _SCHEMA_SQL.splitlines()
    if not ("idx_audit_event" in line and "as_of" in line)
    and "idx_llm_traces_audit_seq" not in line
)


def _jd(o) -> str:
    return json.dumps(o, ensure_ascii=False, default=str)


def audit_db_path() -> Path:
    return P.db_path("AUDIT_DB_PATH", "data/audit.db")


def hitl_db_path() -> Path:
    return P.db_path("HITL_DB_PATH", "data/hitl.db")


def new_audit_id() -> str:
    return "AUD-" + uuid.uuid4().hex[:8].upper()


def _ensure_hitl_audit_link(db_path: str | Path) -> None:
    """hitl.db 同时维护 min(audit_log) 视图所需的最小审计两表, 使 K5/MCP 能跨四表串 Trace."""
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("CREATE TABLE IF NOT EXISTS audit_log ("
                    "audit_id TEXT PRIMARY KEY, event_id TEXT, profile TEXT,"
                    " rule_version TEXT, as_of TEXT, d01_d08_json TEXT, created_at TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS llm_traces ("
                    "trace_id TEXT PRIMARY KEY, audit_id TEXT, slot TEXT,"
                    " prompt_version TEXT, model TEXT, temp REAL,"
                    " input_refs TEXT, output_json TEXT, verifier_result TEXT, seq INTEGER, created_at TEXT)")
        con.commit()
    finally:
        con.close()


def ensure_schema(db_path: str | Path) -> None:
    """幂等建审计四表 (兼容旧库 audit_log 无 as_of 列)."""
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    try:
        con.executescript(_SCHEMA_SQL)
        for table in ("audit_log", "hitl_tasks", "llm_traces", "agent_action_log"):
            cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            missing = {"audit_log": {"as_of", "created_at"},
                       "hitl_tasks": {"decided_at"},
                       "llm_traces": {"seq", "created_at"},
                       "agent_action_log": {"created_at"}}[table] - cols
            for col in missing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT" if col != "seq"
                            else f"ALTER TABLE {table} ADD COLUMN seq INTEGER")
        con.execute("CREATE INDEX IF NOT EXISTS idx_llm_traces_audit_seq ON llm_traces(audit_id, seq)")
        con.commit()
    finally:
        con.close()


def write_audit(audit_id: str, event_id: str, d01_d08: dict,
                db_path: str | Path | None = None) -> None:
    db = db_path or audit_db_path()
    ensure_schema(db)
    _ensure_hitl_audit_link(db)
    con = sqlite3.connect(str(db))
    try:
        con.execute(
            "INSERT OR REPLACE INTO audit_log"
            "(audit_id,event_id,profile,rule_version,as_of,d01_d08_json,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (audit_id, event_id, "pyhasalmi-v1", "pyhasalmi-v1",
             "2026-11-08T00:00:00+00:00", _jd(d01_d08),
             datetime.now(timezone.utc).isoformat()))
        con.commit()
    finally:
        con.close()


def write_span(audit_id: str, slot: str, payload: dict,
               prompt_version: str = "harness-v1", model: str = "harness",
               temp: float = 0.0, input_refs: str = "",
               verifier_result: str = "ok",
               db_path: str | Path | None = None) -> str:
    """向 llm_traces 写一条 Span; 返回 trace_id. 仅追加 seq/created_at 保证时序。"""
    db = db_path or audit_db_path()
    ensure_schema(db)
    _ensure_hitl_audit_link(db)
    tid = "TR-" + uuid.uuid4().hex[:8].upper()
    now = datetime.now(timezone.utc).isoformat()
    con = sqlite3.connect(str(db))
    try:
        seq = con.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM llm_traces").fetchone()[0]
        con.execute(
            "INSERT OR REPLACE INTO llm_traces"
            "(trace_id,audit_id,slot,prompt_version,model,temp,input_refs,output_json,verifier_result,seq,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (tid, audit_id, slot, prompt_version, model, temp,
             input_refs[:3000], _jd(payload), verifier_result, seq, now))
        con.commit()
    finally:
        con.close()
    return tid


def write_action(contract_hash: str, approval_id: str, audit_id: str,
                 agent: str, spec: dict, verifier_result: str,
                 db_path: str | Path | None = None) -> None:
    db = db_path or hitl_db_path()
    ensure_schema(db)
    _ensure_hitl_audit_link(db)
    con = sqlite3.connect(str(db))
    try:
        con.execute(
            "INSERT OR REPLACE INTO agent_action_log"
            "(contract_hash,approval_id,audit_id,agent,spec_json,verifier_result,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (contract_hash, approval_id, audit_id, agent,
             _jd(spec), verifier_result, datetime.now(timezone.utc).isoformat()))
        con.commit()
    finally:
        con.close()


def read_trace(audit_id: str | None = None, event_id: str | None = None,
               mine_id: str | None = None) -> dict:
    """K5 / MCP get_audit_trace 数据源 (只读, 不新建 audit_id)."""
    if not mine_id or mine_id != "pyhasalmi":
        raise ValueError("mine_id required (pyhasalmi only)")
    con = sqlite3.connect(str(audit_db_path()))
    con.row_factory = sqlite3.Row
    try:
        sql = "SELECT * FROM audit_log WHERE 1=1"
        args: list = []
        if audit_id:
            sql += " AND audit_id=?"
            args.append(audit_id)
        if event_id:
            sql += " AND event_id=?"
            args.append(event_id)
        sql += " ORDER BY (created_at IS NULL), created_at DESC LIMIT 50"
        audits = [dict(r) for r in con.execute(sql, args)]
        aids = [a["audit_id"] for a in audits]
        traces = []
        if aids:
            q = "SELECT * FROM llm_traces WHERE audit_id IN (%s) ORDER BY (seq IS NULL), seq, created_at, trace_id" \
                % ",".join("?" * len(aids))
            traces = [dict(r) for r in con.execute(q, aids)]
        else:
            q = "SELECT * FROM llm_traces WHERE audit_id=?" if audit_id else None
            if q:
                traces = [dict(r) for r in con.execute(q, (audit_id,))]
    finally:
        con.close()

    hcon = sqlite3.connect(str(hitl_db_path()))
    hcon.row_factory = sqlite3.Row
    try:
        if aids:
            extra = [a["audit_id"] for a in audits if a["created_at"] is None]
            if extra:
                # 兼容旧审计快照: audit_log 缺 created_at 时由 hitl.db 补齐
                for aid in extra:
                    row = hcon.execute("SELECT * FROM audit_log WHERE audit_id=?", (aid,)).fetchone()
                    if row:
                        d = dict(row)
                        audits = [d if a["audit_id"] == aid else a for a in audits]
                q = "SELECT * FROM llm_traces WHERE audit_id IN (%s) ORDER BY (seq IS NULL), seq, created_at, trace_id" \
                    % ",".join("?" * len(extra))
                existing = {t["trace_id"] for t in traces}
                for r in hcon.execute(q, extra):
                    if r["trace_id"] not in existing:
                        traces.append(dict(r))
        if event_id:
            tasks = [dict(r) for r in hcon.execute(
                "SELECT * FROM hitl_tasks WHERE event_id=? ORDER BY approval_id",
                (event_id,))]
        else:
            tasks = [dict(r) for r in hcon.execute(
                "SELECT * FROM hitl_tasks ORDER BY approval_id DESC LIMIT 50")]
        actions = []
        if aids:
            q = "SELECT * FROM agent_action_log WHERE audit_id IN (%s)" \
                % ",".join("?" * len(aids))
            actions = [dict(r) for r in hcon.execute(q, aids)]
        if event_id and not actions:
            # 按事件精确关联已物化合约与 HITL 任务, 不用 spec_json LIKE 模糊匹配
            q = ("SELECT a.* FROM agent_action_log a JOIN hitl_tasks h"
                 " ON h.contract_hash=a.contract_hash WHERE h.event_id=? LIMIT 50")
            actions = [dict(r) for r in hcon.execute(q, (event_id,))]
    finally:
        hcon.close()
    # 按 event_id 查询时补齐关联 contract 的审计 Traces (覆盖 K3.Dispatch 等 Span)
    if event_id and actions:
        extra_aids = list({a["audit_id"] for a in actions if a.get("audit_id")} - set(aids))
        if extra_aids:
            ac = sqlite3.connect(str(audit_db_path()))
            ac.row_factory = sqlite3.Row
            try:
                for aid in extra_aids:
                    row = ac.execute("SELECT * FROM audit_log WHERE audit_id=?", (aid,)).fetchone()
                    if row and not any(x["audit_id"] == aid for x in audits):
                        audits.append(dict(row))
                q = "SELECT * FROM llm_traces WHERE audit_id IN (%s) ORDER BY (seq IS NULL), seq, created_at, trace_id" \
                    % ",".join("?" * len(extra_aids))
                seen = {t["trace_id"] for t in traces}
                for r in ac.execute(q, extra_aids):
                    if r["trace_id"] not in seen:
                        traces.append(dict(r))
            finally:
                ac.close()
    return {"mine_id": mine_id, "audits": audits, "traces": traces,
            "tasks": tasks, "actions": actions}
