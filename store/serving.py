"""Serving layer: 可重建的服务层物化表 (ARCH V2.7 §7.7).

与审计层 (store/schema.sql) 的分工:
  - 审计层: 只增不改, as_of 版本化, 记录"发生过什么"
  - 服务层: 同 as_of 语义, 可整体 DROP 重灌, 记录"现在是什么"

本模块只做三件事:
  1) 建表 (schema_serving.sql)
  2) 提供 cache_key 指纹 (输入变了自动失效, 不靠时间过期)
  3) 提供 event_levels / window_stats / diagnoses 的读写

红线继承 (ARCH §10):
  - 写入的全部是纯代码算出的结果 (D07 定级 / K1 window T-*), LLM 不参与定级
  - quality_flag 枚举与审计层一致, 缺参只记 UNAVAILABLE + reason
  - mine_id 必带, 禁跨矿
  - NaN/Inf 禁入
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "store" / "schema_serving.sql"

LEVELS = ("HIGH", "MEDIUM", "LOW", "UNKNOWN")
QUALITY_FLAGS = ("OK_MEASURED", "OK_ASSUMED", "UNCALIBRATED", "UNAVAILABLE")


# ── 路径 ──────────────────────────────────────────────────────────
def serving_db_path() -> Path:
    """服务层库路径: SERVING_DB_PATH 环境变量优先, 默认 data/serving.sqlite."""
    v = os.getenv("SERVING_DB_PATH", "data/serving.sqlite")
    p = Path(v)
    return p if p.is_absolute() else ROOT / p


def audit_db_path() -> Path:
    v = os.getenv("AUDIT_DB_PATH", "data/audit.db")
    p = Path(v)
    return p if p.is_absolute() else ROOT / p


def rag_db_path() -> Path:
    v = os.getenv("RAG_DB_PATH", "data/rag_fts5.sqlite")
    p = Path(v)
    return p if p.is_absolute() else ROOT / p


# ── 建表 ──────────────────────────────────────────────────────────
def ensure_schema(db_path: str | Path | None = None) -> Path:
    """幂等建服务层表. 返回库路径."""
    p = Path(db_path) if db_path else serving_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        con.commit()
    finally:
        con.close()
    return p


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _jd(o) -> str:
    return json.dumps(o, ensure_ascii=False, default=str)


# ── 指纹 ──────────────────────────────────────────────────────────
def src_hash(event: dict, ctx: dict) -> str:
    """事件+ctx 的输入指纹. 变了即缓存失效."""
    payload = json.dumps(
        {"event": event, "ctx": ctx}, ensure_ascii=False, sort_keys=True, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cache_key(event_id: str, src_hash_value: str, profile: str,
              rule_version: str, prompt_version: str, model: str) -> str:
    """缓存键: 任一输入维度变化即 miss.

    profile / rule_version / prompt_version / model 覆盖了
    "换阈值 / 换画像 / 换 prompt / 换模型" 四种失效场景.
    """
    raw = "|".join([event_id, src_hash_value, profile, rule_version,
                    prompt_version, model])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _finite(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    return None


# ── event_store / event_index 写入 ───────────────────────────────
def upsert_event_store(db_path: str | Path, event_id: str, mine_id: str,
                       profile: str, as_of: str, event: dict, ctx: dict) -> str:
    """写事件真值宽表 + 热列索引. 返回 src_hash."""
    h = src_hash(event, ctx)
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            "INSERT OR REPLACE INTO event_store"
            "(event_id,mine_id,profile,as_of,event_json,ctx_json,src_hash)"
            " VALUES(?,?,?,?,?,?,?)",
            (event_id, mine_id, profile, as_of, _jd(event), _jd(ctx), h))
        con.execute(
            "INSERT OR REPLACE INTO event_index"
            "(event_id,mine_id,profile,as_of,time,x,y,z,ml,m0,e,f0,n_stations,"
            " is_blast,e0_calibrated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, mine_id, profile, as_of,
             event.get("time"),
             _finite(event.get("x")), _finite(event.get("y")), _finite(event.get("z")),
             _finite(event.get("ML")), _finite(event.get("M0")),
             _finite(event.get("E_measured") if event.get("E_measured") is not None
                     else event.get("E")),
             _finite(event.get("f0")), _finite(event.get("n_stations")),
             1 if event.get("is_blast") else 0,
             1 if (ctx or {}).get("e0_calibrated") else 0)
        )
        con.commit()
    finally:
        con.close()
    return h


def get_event(db_path: str | Path, event_id: str, profile: str = "pyhasalmi-v1",
              as_of: str | None = None) -> tuple[dict, dict] | None:
    """读事件+ctx. 无 as_of 时取最新一版."""
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        if as_of:
            row = con.execute(
                "SELECT event_json,ctx_json FROM event_store"
                " WHERE event_id=? AND profile=? AND as_of=?",
                (event_id, profile, as_of)).fetchone()
        else:
            row = con.execute(
                "SELECT event_json,ctx_json FROM event_store"
                " WHERE event_id=? AND profile=? ORDER BY as_of DESC LIMIT 1",
                (event_id, profile)).fetchone()
        if row is None:
            return None
        return json.loads(row["event_json"]), json.loads(row["ctx_json"])
    finally:
        con.close()


# ── event_levels 读写 ─────────────────────────────────────────────
def save_event_level(db_path: str | Path, event_id: str, mine_id: str,
                     profile: str, rule_version: str, formula_version: str,
                     level: str, reason: str, isd: float | None,
                     d01_pass: bool, d02_pass: bool, as_of: str) -> None:
    assert level in LEVELS, f"bad level {level}"
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            "INSERT OR REPLACE INTO event_levels"
            "(event_id,mine_id,profile,rule_version,formula_version,level,reason,"
            " isd,d01_pass,d02_pass,as_of,computed_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, mine_id, profile, rule_version, formula_version, level,
             reason, isd, 1 if d01_pass else 0, 1 if d02_pass else 0,
             as_of, _now()))
        con.commit()
    finally:
        con.close()


def get_event_levels(db_path: str | Path, mine_id: str, profile: str,
                     rule_version: str, as_of: str,
                     event_ids: list[str] | None = None) -> dict[str, dict]:
    """读定级物化. 返回 {event_id: {...}}."""
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        sql = ("SELECT event_id,level,reason,isd,d01_pass,d02_pass FROM event_levels"
               " WHERE mine_id=? AND profile=? AND rule_version=? AND as_of=?")
        args: list = [mine_id, profile, rule_version, as_of]
        if event_ids is not None:
            if not event_ids:
                return {}
            sql += " AND event_id IN (%s)" % ",".join("?" * len(event_ids))
            args.extend(event_ids)
        out = {}
        for r in con.execute(sql, args):
            out[r["event_id"]] = {
                "level": r["level"], "reason": r["reason"], "isd": r["isd"],
                "d01_pass": bool(r["d01_pass"]), "d02_pass": bool(r["d02_pass"]),
            }
        return out
    finally:
        con.close()


# ── window_stats 读写 ─────────────────────────────────────────────
def save_window_stats(db_path: str | Path, window_id: str, mine_id: str,
                      profile: str, rule_version: str, as_of: str,
                      cells: dict[str, dict]) -> None:
    """cells: {formula_id: {value,value_text,unit,quality_flag,method,assumption,reason}}"""
    con = sqlite3.connect(str(db_path))
    try:
        for fid, c in cells.items():
            qf = c.get("quality_flag")
            assert qf in QUALITY_FLAGS, f"bad quality_flag {qf}"
            con.execute(
                "INSERT OR REPLACE INTO window_stats"
                "(window_id,formula_id,mine_id,profile,rule_version,as_of,value,"
                " value_text,unit,quality_flag,method,assumption,reason,computed_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (window_id, fid, mine_id, profile, rule_version, as_of,
                 _finite(c.get("value")),
                 None if c.get("value") is None or isinstance(c.get("value"), (int, float))
                 else str(c.get("value")),
                 c.get("unit"), qf, c.get("method"), c.get("assumption"),
                 c.get("reason"), _now()))
        con.commit()
    finally:
        con.close()


def get_window_stats(db_path: str | Path, window_id: str, mine_id: str,
                     profile: str, rule_version: str, as_of: str) -> dict[str, dict]:
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT formula_id,value,value_text,unit,quality_flag,method,assumption,reason"
            " FROM window_stats WHERE window_id=? AND mine_id=? AND profile=?"
            " AND rule_version=? AND as_of=?",
            (window_id, mine_id, profile, rule_version, as_of)).fetchall()
        return {
            r["formula_id"]: {
                "value": r["value"], "value_text": r["value_text"], "unit": r["unit"],
                "quality_flag": r["quality_flag"], "method": r["method"],
                "assumption": r["assumption"], "reason": r["reason"],
            }
            for r in rows
        }
    finally:
        con.close()


# ── diagnoses 读写 ───────────────────────────────────────────────
def save_diagnosis(db_path: str | Path, diag: dict, event_id: str,
                   mine_id: str, profile: str, rule_version: str,
                   prompt_version: str, model: str, as_of: str,
                   src_hash_value: str, llm_cost_ms: int | None = None) -> str:
    """写诊断报告物化. 返回 diag_id."""
    diag_id = "DIAG-" + uuid.uuid4().hex[:12].upper()
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            "INSERT OR REPLACE INTO diagnoses"
            "(diag_id,audit_id,event_id,mine_id,profile,rule_version,prompt_version,"
            " model,as_of,src_hash,level,reason,report_zh,slots_json,evidence_json,"
            " d01_d08_json,llm_cost_ms,computed_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (diag_id, diag.get("audit_id", ""), event_id, mine_id, profile,
             rule_version, prompt_version, model, as_of, src_hash_value,
             diag.get("level", "UNKNOWN"), diag.get("reason", ""),
             diag.get("report_zh", ""),
             _jd(diag.get("slots", {})), _jd(diag.get("evidence", {})),
             _jd(diag.get("audit", {}).get("d01_d08_json", {})),
             llm_cost_ms, _now()))
        con.commit()
    finally:
        con.close()
    return diag_id


def get_diagnosis(db_path: str | Path, event_id: str, profile: str,
                  rule_version: str, prompt_version: str, model: str,
                  as_of: str) -> dict | None:
    """按 (event,profile,rule,prompt,model,as_of) 取诊断物化."""
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        r = con.execute(
            "SELECT * FROM diagnoses WHERE event_id=? AND profile=? AND rule_version=?"
            " AND prompt_version=? AND model=? AND as_of=?",
            (event_id, profile, rule_version, prompt_version, model, as_of)
        ).fetchone()
        if r is None:
            return None
        return _row_to_diagnosis(r)
    finally:
        con.close()


def get_diagnosis_by_id(db_path: str | Path, diag_id: str) -> dict | None:
    """按 diag_id 取诊断物化 (供 compute_cache 台账稳定引用)."""
    if not diag_id:
        return None
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        r = con.execute(
            "SELECT * FROM diagnoses WHERE diag_id=?", (diag_id,)).fetchone()
        if r is None:
            return None
        return _row_to_diagnosis(r)
    finally:
        con.close()


def _row_to_diagnosis(r) -> dict:
    return {
        "diag_id": r["diag_id"], "audit_id": r["audit_id"],
        "event_id": r["event_id"], "mine_id": r["mine_id"],
        "profile": r["profile"],
        "rule_version": r["rule_version"], "prompt_version": r["prompt_version"],
        "model": r["model"], "as_of": r["as_of"],
        "src_hash": r["src_hash"],
        "level": r["level"], "reason": r["reason"],
        "report_zh": r["report_zh"],
        "slots": json.loads(r["slots_json"]),
        "evidence": json.loads(r["evidence_json"]),
        "d01_d08_json": json.loads(r["d01_d08_json"]),
        "llm_cost_ms": r["llm_cost_ms"],
    }


# ── compute_cache 读写 ───────────────────────────────────────────
def cache_get(db_path: str | Path, key: str) -> dict | None:
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        r = con.execute(
            "SELECT cache_key,event_id,result_kind,result_ref,src_hash,created_at"
            " FROM compute_cache WHERE cache_key=?", (key,)).fetchone()
        if r is None:
            return None
        con.execute("UPDATE compute_cache SET hits=hits+1 WHERE cache_key=?", (key,))
        con.commit()
        return dict(r)
    finally:
        con.close()


def cache_put(db_path: str | Path, key: str, event_id: str, mine_id: str,
              result_kind: str, result_ref: str, src_hash_value: str) -> None:
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            "INSERT OR REPLACE INTO compute_cache"
            "(cache_key,event_id,mine_id,result_kind,result_ref,src_hash,created_at,hits)"
            " VALUES(?,?,?,?,?,?,?,0)",
            (key, event_id, mine_id, result_kind, result_ref, src_hash_value, _now()))
        con.commit()
    finally:
        con.close()


def cache_invalidate_event(db_path: str | Path, event_id: str) -> int:
    """作废某事件全部缓存 (输入变了时调用)."""
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.execute("DELETE FROM compute_cache WHERE event_id=?", (event_id,))
        con.commit()
        return cur.rowcount
    finally:
        con.close()
