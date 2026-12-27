#!/usr/bin/env python3
"""Serving layer backfill: JSONL -> 服务层物化表 (ARCH V2.7 §7.7).

跑法:
    .venv/bin/python scripts/backfill_serving.py

做什么 (三步):
  1) event_store / event_index : 事件真值宽表 + 热列索引 (替代前端 JSONL 全扫)
  2) event_levels              : D07 纯代码定级物化 (零 LLM, 8113 事件约 65 秒)
  3) window_stats              : 窗口级 T-* 统计物化 (走 K1 window 公式)

红线 (ARCH §10):
  - 只跑纯代码 (solve_event + d01/d02/d07 + window 公式), 不调 LLM
  - 等级只取 D07, LLM 不参与
  - 缺参只记 UNAVAILABLE + reason, 不填默认值
  - mine_id 固定单矿, 禁跨矿
  - 服务层可整体重建: 可重复执行, 幂等覆盖

只增不改语义: 同 (id, profile, as_of) 覆盖写; 换 as_of 即新版本, 旧版本保留.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from store import serving as S  # noqa: E402

DEFAULT_AS_OF = "2026-11-08T00:00:00+00:00"
MINE_ID = "pyhasalmi"
PROFILE = "pyhasalmi-v1"


def _rule() -> dict:
    import yaml
    p = ROOT / "config" / "thresholds" / f"{PROFILE}.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def step1_events(db, jsonl: Path, as_of: str) -> int:
    """事件真值宽表 + 热列索引."""
    n = 0
    with jsonl.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            ev = row.get("event") or {}
            ctx = row.get("ctx") or {}
            eid = str(ev.get("event_id", ""))
            if not eid:
                continue
            S.upsert_event_store(db, eid, MINE_ID, PROFILE, as_of, ev, ctx)
            n += 1
            if n % 1000 == 0:
                print(f"  events: {n}", flush=True)
    return n


def step2_levels(db, jsonl: Path, as_of: str, rule: dict) -> dict:
    """D07 纯代码定级物化. 不调 LLM."""
    from kernel1_solver.schemas import Ctx, SolveRequest
    from kernel1_solver.executor import solve_event
    from kernel2_diag.sop import d01_gate, d02_baseline, d07_level

    rule_version = rule.get("rule_version", PROFILE)
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
    n = 0
    skipped = 0
    with jsonl.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            ev = row.get("event") or {}
            ctxd = row.get("ctx") or {}
            eid = str(ev.get("event_id", ""))
            if not eid:
                continue
            try:
                req = SolveRequest(event=ev, ctx=Ctx(**ctxd), profile=PROFILE, as_of=as_of)
                sol = solve_event(req)
            except Exception:
                skipped += 1
                continue
            ok1, _ = d01_gate(sol)
            ok2, _ = d02_baseline(ctxd)
            level, reason = d07_level(sol, rule)
            sd = sol.buckets.get("L", {}).get("L-SD")
            isd = sd.value if sd is not None and isinstance(sd.value, (int, float)) else None
            S.save_event_level(db, eid, MINE_ID, PROFILE, rule_version,
                               sol.formula_version, level, reason, isd,
                               ok1, ok2, as_of)
            counts[level] = counts.get(level, 0) + 1
            n += 1
            if n % 1000 == 0:
                print(f"  levels: {n} {counts}", flush=True)
    return {"levels": n, "skipped": skipped, "counts": counts}


def step3_windows(db, as_of: str, rule: dict) -> dict:
    """窗口元数据 + 成员 + T-* 统计物化."""
    from kernel1_solver.formulas import window as W

    rule_version = rule.get("rule_version", PROFILE)
    wins_path = ROOT / "data" / "processed" / "windows_real.json"
    wins = json.loads(wins_path.read_text(encoding="utf-8"))

    con = sqlite3.connect(str(db))
    try:
        con.executescript(S.SCHEMA.read_text(encoding="utf-8"))
        for wid, ww in wins.items():
            con.execute(
                "INSERT OR REPLACE INTO serving_windows"
                "(window_id,mine_id,profile,n,span_days,mc,span_json,as_of)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (wid, MINE_ID, PROFILE,
                 int(ww.get("N_nat", len(ww.get("event_ids", [])))),
                 float(ww.get("span_days") or 0), float(ww.get("Mc", -1.0)),
                 json.dumps(ww.get("span") or [], ensure_ascii=False), as_of))
            ids = ww.get("event_ids") or []
            con.executemany(
                "INSERT OR REPLACE INTO serving_window_members(window_id,event_id,as_of)"
                " VALUES(?,?,?)", [(wid, e, as_of) for e in ids])
        con.commit()
    finally:
        con.close()

    out = {}
    for wid, ww in wins.items():
        ids = ww.get("event_ids") or []
        span_days = float(ww.get("span_days") or 0)
        mc = float(ww.get("Mc", -1.0))
        con = sqlite3.connect(str(db))
        con.row_factory = sqlite3.Row
        try:
            if ids:
                q = ("SELECT ml,m0,e,time FROM event_index WHERE mine_id=? AND profile=?"
                     " AND as_of=? AND event_id IN (%s)" % ",".join("?" * len(ids)))
                rows = con.execute(q, [MINE_ID, PROFILE, as_of, *ids]).fetchall()
            else:
                rows = []
        finally:
            con.close()

        mags: list[float] = []
        pairs: list[tuple[float, float]] = []
        times_e: list[tuple[str, float]] = []
        e_sum = 0.0
        for r in rows:
            if r["ml"] is not None:
                mags.append(float(r["ml"]))
            m0, e = r["m0"], r["e"]
            if m0 is not None and e is not None and m0 > 0 and e > 0:
                pairs.append((m0, e))
            if r["time"] and e is not None:
                times_e.append((str(r["time"]), e))
                e_sum += e

        cells = {
            "T-B": W.t_b(mags, mc, span_days),
            "T-EI": W.t_ei(pairs, span_days),
            "T-BEN": W.t_ben(times_e, span_days),
            "T-RATE": W.t_rate(len(times_e), e_sum, span_days),
        }
        payload = {
            k: {"value": c.value,
                "value_text": None if isinstance(c.value, (int, float)) or c.value is None
                else str(c.value),
                "unit": c.unit, "quality_flag": c.quality_flag,
                "method": c.method, "assumption": c.assumption, "reason": c.reason}
            for k, c in cells.items()
        }
        S.save_window_stats(db, wid, MINE_ID, PROFILE, rule_version, as_of, payload)
        out[wid] = {k: (v["quality_flag"], v["value"]) for k, v in payload.items()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill serving layer tables")
    ap.add_argument("--db", default=None, help="serving db path (default SERVING_DB_PATH or data/serving.sqlite)")
    ap.add_argument("--jsonl", default=str(ROOT / "data" / "processed" / "pyhasalmi_events_augmented.jsonl"))
    ap.add_argument("--as-of", default=DEFAULT_AS_OF)
    ap.add_argument("--skip-levels", action="store_true")
    args = ap.parse_args()

    db = S.ensure_schema(args.db)
    jsonl = Path(args.jsonl)
    if not jsonl.exists():
        print(f"FATAL: 事件源不存在 {jsonl}", file=sys.stderr)
        return 2
    rule = _rule()

    print(f"[1/3] event_store + event_index -> {db}")
    t0 = time.time()
    n = step1_events(db, jsonl, args.as_of)
    print(f"  done: {n} events in {time.time() - t0:.1f}s")

    if not args.skip_levels:
        print("[2/3] event_levels (D07 纯代码, 零 LLM)")
        t0 = time.time()
        res = step2_levels(db, jsonl, args.as_of, rule)
        print(f"  done: {res} in {time.time() - t0:.1f}s")
    else:
        print("[2/3] event_levels 跳过")

    print("[3/3] window_stats (K1 window 公式)")
    t0 = time.time()
    wins = step3_windows(db, args.as_of, rule)
    print(f"  done: {json.dumps(wins, ensure_ascii=False)} in {time.time() - t0:.1f}s")

    con = sqlite3.connect(str(db))
    try:
        for t in ("event_store", "event_index", "event_levels",
                  "serving_windows", "serving_window_members", "window_stats"):
            c = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:24} {c}")
    finally:
        con.close()
    print("BACKFILL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
