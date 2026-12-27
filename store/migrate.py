"""store/migrate.py: JSONL -> SQLite one-shot import, sha256 check, append-only as_of."""
from __future__ import annotations
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "store" / "schema.sql"

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_audit_schema(db_path: str | Path) -> dict:
    """V2.7 P2: 存量 audit.db 原地升级 (幂等, 不删数据).

    - audit_log 缺 as_of 列则 ALTER ADD COLUMN (旧库 V2.6 无此列)
    - 补 idx_audit_event / idx_audit_profile 索引
    - d01_d08_json 保持原样 (去嵌套只约束新写入; 旧行由前端 unwrapSteps 兼容读)
    返回 {"added_as_of": bool}.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        cols = [r[1] for r in con.execute("PRAGMA table_info(audit_log)")]
        added = False
        if "as_of" not in cols:
            con.execute("ALTER TABLE audit_log ADD COLUMN as_of TEXT")
            added = True
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_event"
            " ON audit_log(event_id, as_of DESC)")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_profile"
            " ON audit_log(profile, rule_version)")
        con.commit()
        return {"added_as_of": added}
    finally:
        con.close()

def save_cells(db_path: str | Path, sol, as_of: str | None = None) -> int:
    """Persist EventSolution.buckets -> cells (ARCH §7.2). Rejects NaN/Inf, append-only via as_of."""
    import math
    from kernel1_solver.schemas import EventSolution as _ES
    assert isinstance(sol, _ES), "save_cells needs EventSolution"
    as_of = as_of or sol.as_of
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        n = 0
        for bucket_cells in sol.buckets.values():
            for fid, cell in bucket_cells.items():
                v = cell.value
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    raise ValueError(f"NaN/Inf forbidden in cells: {fid}")
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    fv, tv = float(v), None
                else:
                    fv, tv = None, None if v is None else str(v)
                con.execute(
                    "INSERT OR REPLACE INTO cells(event_id,formula_id,value,value_text,unit,"
                    "quality_flag,method,assumption,formula_version,as_of)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (sol.event_id, fid, fv, tv, cell.unit, cell.quality_flag,
                     cell.method, cell.assumption, cell.formula_version, as_of))
                n += 1
        con.commit()
        return n
    finally:
        con.close()


def load_cells(db_path: str | Path, event_id: str, as_of: str) -> dict:
    """Read back cells for replay check (event_id + formula_id + as_of)."""
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT formula_id,value,value_text,quality_flag FROM cells"
            " WHERE event_id=? AND as_of=?", (event_id, as_of)).fetchall()
        return {r["formula_id"]: dict(r) for r in rows}
    finally:
        con.close()


def save_windows(db_path: str | Path, windows_json: dict, as_of: str,
                 profile: str = "pyhasalmi-v1", mine_id: str = "pyhasalmi") -> int:
    """Persist windows_real.json -> windows + window_members (ARCH §7.2). Append-only via as_of."""
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        n = 0
        for wid, ww in windows_json.items():
            n_evts = int(ww.get("N_nat", len(ww.get("event_ids", []))))
            span = float(ww.get("span_days", 60 if "60" in wid else 0.01))
            mc = float(ww.get("Mc", -1.0))
            con.execute(
                "INSERT OR REPLACE INTO windows(window_id,mine_id,n,span_days,mc,profile,as_of)"
                " VALUES(?,?,?,?,?,?,?)",
                (wid, mine_id, n_evts, span, mc, profile, as_of))
            for eid in ww.get("event_ids", []):
                con.execute(
                    "INSERT OR IGNORE INTO window_members(window_id,event_id,as_of)"
                    " VALUES(?,?,?)", (wid, eid, as_of))
                n += 1
        con.commit()
        return n
    finally:
        con.close()


def migrate(db_path: str | Path, events_jsonl: str | Path, as_of: str,
            profile: str = "pyhasalmi-v1", mine_id: str = "pyhasalmi") -> dict:
    db_path, events_jsonl = Path(db_path), Path(events_jsonl)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    src_hash = sha256_file(events_jsonl)
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        n = 0
        with open(events_jsonl, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                ev, ctx = row.get("event", {}), row.get("ctx", {})
                con.execute(
                    "INSERT OR IGNORE INTO events(event_id,mine_id,time,x,y,z,ml,m0,e,f0,signal_ref,profile,as_of,src_hash)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ev.get("event_id"), mine_id, ev.get("time"), ev.get("x"), ev.get("y"), ev.get("z"),
                     ev.get("ML"), ev.get("M0"), ev.get("E_measured", ev.get("E")),
                     ev.get("f0"), ev.get("signal_ref"), profile, as_of, src_hash))
                n += 1
        con.commit()
        cnt = con.execute("SELECT COUNT(*) FROM events WHERE as_of=?", (as_of,)).fetchone()[0]
        return {"imported_lines": n, "rows_as_of": cnt, "as_of": as_of, "src_sha256": src_hash}
    finally:
        con.close()
