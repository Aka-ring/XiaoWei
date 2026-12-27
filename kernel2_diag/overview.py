"""Overview summary: 真算总览 KPI / 待办 / 趋势 / 矿图散点（ARCH §5, P0 汇报口径）.

原则:
- 等级只取 D07 纯代码定级（kernel2_diag.sop.d07_level），LLM 不参与。
- D01/D02 门控口径与 P3 逐事件解算完全一致（同一 solve_event + d01_gate/d02_baseline）。
- 窗口统计走 K1 window 公式（T-B/T-EI/T-BEN/T-RATE），不抄前端冻结值。
- 数据源只读：data/processed/*.jsonl + data/processed/windows_real.json + data/hitl.db。
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PROC = BASE / "data" / "processed"
EVENTS_FILE = PROC / "pyhasalmi_events_augmented.jsonl"
WINDOWS_FILE = PROC / "windows_real.json"
RULE_FILE = BASE / "config" / "thresholds" / "pyhasalmi-v1.yaml"


def _rule() -> dict:
    try:
        import yaml
        return yaml.safe_load(RULE_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _window_meta() -> dict:
    try:
        return json.loads(WINDOWS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_events() -> list[dict]:
    """读增强事件表: [{event, ctx}]（只读，8113 行）"""
    rows: list[dict] = []
    if not EVENTS_FILE.exists():
        return rows
    with EVENTS_FILE.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def _hitl_done_events() -> set[str]:
    """已进审批流的事件（hitl.db）"""
    db = os.getenv("HITL_DB_PATH", "data/hitl.db")
    path = BASE / db if not os.path.isabs(db) else Path(db)
    out: set[str] = set()
    try:
        con = sqlite3.connect(str(path))
        for r in con.execute("SELECT DISTINCT event_id FROM hitl_tasks"):
            if r[0]:
                out.add(str(r[0]))
        con.close()
    except Exception:
        pass
    return out


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and math.isfinite(float(v)) else None


def _solve_all(rows: list[dict]) -> list[dict]:
    """逐事件跑 K1 + D07 定级（纯代码）。返回 [{event, ctx, level, reason, isd, d01, d02}]"""
    from kernel1_solver.schemas import Ctx, SolveRequest
    from kernel1_solver.executor import solve_event
    from kernel2_diag.sop import d01_gate, d02_baseline, d07_level

    rule = _rule()
    out: list[dict] = []
    for r in rows:
        ev = r.get("event") or {}
        ctxd = r.get("ctx") or {}
        try:
            req = SolveRequest(event=ev, ctx=Ctx(**ctxd), profile="pyhasalmi-v1")
            sol = solve_event(req)
        except Exception:
            continue
        ok1, _ = d01_gate(sol)
        ok2, _ = d02_baseline(ctxd)
        level, reason = d07_level(sol, rule)
        sd = sol.buckets.get("L", {}).get("L-SD")
        isd = sd.value if sd is not None and isinstance(sd.value, (int, float)) else None
        out.append({"event": ev, "ctx": ctxd, "level": level, "reason": reason,
                    "isd": isd, "d01": bool(ok1), "d02": bool(ok2)})
    return out


def _window_cells(solved: list[dict], span_days: float) -> dict:
    """窗口级 T-* 统计（走 K1 window 公式）"""
    from kernel1_solver.formulas import window as W

    mags: list[float] = []
    pairs: list[tuple[float, float]] = []
    times_e: list[tuple[str, float]] = []
    e_sum = 0.0
    e_n = 0
    for s in solved:
        ev = s["event"]
        ml = _num(ev.get("ML"))
        if ml is not None:
            mags.append(ml)
        m0 = _num(ev.get("M0"))
        e = _num(ev.get("E_measured"))
        if m0 is not None and e is not None and m0 > 0 and e > 0:
            pairs.append((m0, e))
        t = ev.get("time")
        if t and e is not None:
            times_e.append((str(t), e))
            e_sum += e
            e_n += 1
    mc = -1.0
    cells = {
        "T-B": W.t_b(mags, mc, span_days),
        "T-EI": W.t_ei(pairs, span_days),
        "T-BEN": W.t_ben(times_e, span_days),
        # T-RATE 与 T-BEN 同源口径: 用有 (time,E) 的条数 (W60=2796, 25 条无实测能量不计入)
        "T-RATE": W.t_rate(len(times_e), e_sum, span_days),
    }
    return {k: {"value": c.value, "unit": c.unit, "quality_flag": c.quality_flag,
                "method": c.method, "assumption": c.assumption,
                "formula_id": c.formula_id, "reason": c.reason}
            for k, c in cells.items()}


def _trend(solved: list[dict]) -> list[dict]:
    """每日事件数 + 能量（真值按 time 分日）"""
    by_day: dict[str, dict] = defaultdict(lambda: {"count": 0, "energy": 0.0})
    for s in solved:
        t = s["event"].get("time")
        if not t:
            continue
        day = str(t)[:10]
        d = by_day[day]
        d["count"] += 1
        e = _num(s["event"].get("E_measured"))
        if e is not None:
            d["energy"] += e
    out = []
    for day in sorted(by_day):
        d = by_day[day]
        out.append({"date": day, "count": d["count"], "energy": round(d["energy"])})
    return out


def _scatter(solved: list[dict], limit: int = 320) -> list[dict]:
    """矿图散点: x-y 平面, 大小=震级, 颜色=风险等级（按 D07 真实等级）"""
    rows = []
    for s in solved:
        ev = s["event"]
        x = _num(ev.get("x"))
        y = _num(ev.get("y"))
        if x is None or y is None:
            continue
        ml = _num(ev.get("ML"))
        lvl = s["level"]
        zh = {"HIGH": "高", "MEDIUM": "中", "LOW": "低", "UNKNOWN": "未知"}.get(lvl, "未知")
        rows.append({"x": round(x, 1), "y": round(y, 1),
                     "m": round(ml if ml is not None else 0.0, 3),
                     "level": zh, "event_id": ev.get("event_id", "")})
    # 取震级最高的 limit 个（总览要“最值得看”的），再按 ML 降序
    rows.sort(key=lambda r: -r["m"])
    return rows[:limit]


def _todos(solved: list[dict], done: set[str], limit: int = 10) -> list[dict]:
    """待办队列: MEDIUM/HIGH 且未进审批，按 Isd 降序（风险最高优先）"""
    pend = [s for s in solved if s["level"] in ("MEDIUM", "HIGH")
            and str(s["event"].get("event_id", "")) not in done]
    pend.sort(key=lambda s: -(s["isd"] if s["isd"] is not None else -1e18))
    out = []
    for s in pend[:limit]:
        ev = s["event"]
        cal = bool((s["ctx"] or {}).get("e0_calibrated", False))
        out.append({
            "event_id": ev.get("event_id", ""),
            "level": "高" if s["level"] == "HIGH" else "中",
            "as_calibrated": cal,
            "time": str(ev.get("time", ""))[:16].replace("T", " "),
            "reason": s["reason"],
        })
    return out


def _serving_summary(mine_id: str, window_id: str, meta: dict, ids: set,
                     span_days: float, span: list) -> dict | None:
    """从服务层 event_levels / serving_windows / window_stats 组装总览.

    命中条件: profile=pyhasalmi-v1 + rule_version 一致 + serving_windows 行存在
    + event_levels 覆盖全部窗口事件. 趋势/散点走 event_index SQL 聚合 (零 JSONL 扫描).

    口径与实时链一致: 等级只取 D07 物化, 散点取 ML 降序 Top320.
    命中失败返回 None, 由调用方回退实时解算.
    """
    try:
        from store import serving as _S
    except Exception:
        return None
    try:
        sdb = _S.ensure_schema()
        rule = _rule()
        profile = "pyhasalmi-v1"
        rule_version = rule.get("rule_version", profile)
        con = sqlite3.connect(str(sdb))
        con.row_factory = sqlite3.Row
        try:
            wrow = con.execute(
                "SELECT n,mc,span_json,as_of FROM serving_windows"
                " WHERE window_id=? AND mine_id=? AND profile=?"
                " ORDER BY as_of DESC LIMIT 1",
                (window_id, mine_id, profile)).fetchone()
            if wrow is None:
                return None
            as_of = wrow["as_of"]
            levels = _S.get_event_levels(sdb, mine_id, profile, rule_version, as_of,
                                         list(ids) if ids else None)
            if ids and len(levels) < len(ids):
                return None
            stats = _S.get_window_stats(sdb, window_id, mine_id, profile,
                                        rule_version, as_of)
            if not stats:
                return None
            # 趋势: SQL 按天聚合
            trend_rows = con.execute(
                "SELECT substr(time,1,10) d,COUNT(*) c,SUM(e) e FROM event_index"
                " WHERE mine_id=? AND profile=? AND as_of=? AND event_id IN"
                f" (SELECT event_id FROM serving_window_members WHERE window_id=?"
                " AND as_of=?) GROUP BY d ORDER BY d",
                (mine_id, profile, as_of, window_id, as_of)).fetchall()
            trend = [{"date": r["d"], "count": r["c"],
                      "energy": round(r["e"] or 0)} for r in trend_rows if r["d"]]
            # 散点: ML 降序 Top320
            if ids:
                q = ("SELECT event_id,x,y,ml FROM event_index WHERE mine_id=? AND profile=?"
                     " AND as_of=? AND event_id IN"
                     f" (SELECT event_id FROM serving_window_members WHERE window_id=?"
                     " AND as_of=?) AND x IS NOT NULL AND y IS NOT NULL"
                     " ORDER BY ml DESC LIMIT 320")
                scat_rows = con.execute(
                    q, (mine_id, profile, as_of, window_id, as_of)).fetchall()
            else:
                scat_rows = []
            # 待办: MEDIUM/HIGH (isd 降序, Top10), e0_calibrated 供角标
            pend_rows = con.execute(
                "SELECT l.event_id,l.level,l.reason,l.isd,i.e0_calibrated,i.time"
                " FROM event_levels l LEFT JOIN event_index i"
                " ON i.event_id=l.event_id AND i.profile=l.profile AND i.as_of=l.as_of"
                " WHERE l.mine_id=? AND l.profile=? AND l.rule_version=? AND l.as_of=?"
                " AND l.level IN ('MEDIUM','HIGH')"
                + (f" AND l.event_id IN (SELECT event_id FROM serving_window_members"
                   f" WHERE window_id=? AND as_of=?)" if ids else "")
                + " ORDER BY l.isd DESC NULLS LAST LIMIT 200",
                tuple([mine_id, profile, rule_version, as_of]
                      + ([window_id, as_of] if ids else []))).fetchall()
        finally:
            con.close()
    except Exception:
        return None

    done = _hitl_done_events()
    n = len(ids) if ids else len(levels)
    hi = sum(1 for v in levels.values() if v["level"] == "HIGH")
    mid = sum(1 for v in levels.values() if v["level"] == "MEDIUM")
    low = sum(1 for v in levels.values() if v["level"] == "LOW")
    unk = sum(1 for v in levels.values() if v["level"] == "UNKNOWN")
    d01_pass = sum(1 for v in levels.values() if v["d01_pass"])
    d02_pass = sum(1 for v in levels.values() if v["d01_pass"] and v["d02_pass"])
    zh = {"HIGH": "高", "MEDIUM": "中", "LOW": "低", "UNKNOWN": "未知"}
    scatter = [{"x": round(r["x"], 1), "y": round(r["y"], 1),
                "m": round(r["ml"] if r["ml"] is not None else 0.0, 3),
                "level": zh.get(levels.get(r["event_id"], {}).get("level", ""),
                                 "未知"),
                "event_id": r["event_id"]} for r in scat_rows]
    todos = []
    for r in pend_rows:
        if str(r["event_id"]) in done:
            continue
        todos.append({
            "event_id": r["event_id"],
            "level": "高" if r["level"] == "HIGH" else "中",
            "as_calibrated": bool(r["e0_calibrated"]),
            "time": str(r["time"] or "")[:16].replace("T", " "),
            "reason": r["reason"],
        })
        if len(todos) >= 10:
            break
    pending = sum(1 for v in levels if levels[v]["level"] in ("MEDIUM", "HIGH")
                  and str(v) not in done)
    cells = {fid: {"value": c.get("value"), "unit": c.get("unit"),
                   "quality_flag": c.get("quality_flag"),
                   "method": c.get("method"), "assumption": c.get("assumption"),
                   "formula_id": fid, "reason": c.get("reason")}
             for fid, c in stats.items()}
    return {
        "mine_id": mine_id,
        "window_id": window_id,
        "as_of": span[1] if len(span) > 1 else "",
        "span": span,
        "span_days": span_days,
        "rule_version": rule_version,
        "kpi": {
            "window_event_count": n,
            "high_count": hi,
            "mid_count": mid,
            "low_count": low,
            "unknown_count": unk,
            "pending_todo": pending,
            "pass_rate": round(d01_pass / n * 100, 2) if n else 0.0,
            "d01_pass": d01_pass,
            "d02_pass": d02_pass,
            "solved_total": len(levels),
            "scanned_total": n,
        },
        "cells": cells,
        "todos": todos,
        "trend": trend,
        "scatter": scatter,
        "hitl_done_events": len(done),
        "note": ("等级只取 D07 纯代码定级（LLM 未参与）；待办＝MEDIUM/HIGH 且未进审批；"
                 "KPI 全量真算，非冻结值；V2.7 服务层物化零重算"),
    }


def overview_summary(mine_id: str = "pyhasalmi", window_id: str = "W60_real") -> dict:
    """总览聚合: KPI + 待办 + 趋势 + 散点 + 窗口统计

    V2.7: 优先读服务层 event_levels / window_stats (零重算, 毫秒级);
    服务层未回填时回退实时解算 (口径与 P3 逐事件完全一致).
    """
    wins = _window_meta()
    meta = wins.get(window_id) or {}
    ids = set(meta.get("event_ids", []) or [])
    span_days = float(meta.get("span_days") or 0)
    span = meta.get("span") or ["", ""]

    served = _serving_summary(mine_id, window_id, meta, ids, span_days, span)
    if served is not None:
        return served

    rows = _load_events()
    if ids:
        rows = [r for r in rows if (r.get("event") or {}).get("event_id") in ids]
    solved = _solve_all(rows)

    done = _hitl_done_events()
    levels = defaultdict(int)
    for s in solved:
        levels[s["level"]] += 1
    n = len(solved)
    d01_pass = sum(1 for s in solved if s["d01"])
    d02_pass = sum(1 for s in solved if s["d01"] and s["d02"])
    todos = _todos(solved, done)
    pending = sum(1 for s in solved
                   if s["level"] in ("MEDIUM", "HIGH")
                   and str(s["event"].get("event_id", "")) not in done)

    cells = _window_cells(solved, span_days)
    return {
        "mine_id": mine_id,
        "window_id": window_id,
        "as_of": span[1] if len(span) > 1 else "",
        "span": span,
        "span_days": span_days,
        "rule_version": _rule().get("rule_version", "pyhasalmi-v1"),
        "kpi": {
            "window_event_count": n,
            "high_count": levels.get("HIGH", 0),
            "mid_count": levels.get("MEDIUM", 0),
            "low_count": levels.get("LOW", 0),
            "unknown_count": levels.get("UNKNOWN", 0),
            "pending_todo": pending,
            "pass_rate": round(d01_pass / n * 100, 2) if n else 0.0,
            "d01_pass": d01_pass,
            "d02_pass": d02_pass,
            "solved_total": n,
            "scanned_total": len(rows),
        },
        "cells": cells,
        "todos": todos,
        "trend": _trend(solved),
        "scatter": _scatter(solved),
        "hitl_done_events": len(done),
        "note": ("等级只取 D07 纯代码定级（LLM 未参与）；待办＝MEDIUM/HIGH 且未进审批；"
                 "KPI 全量真算，非冻结值"),
    }
