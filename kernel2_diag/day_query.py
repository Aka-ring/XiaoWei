"""只读日尺度服务层查询 (基于 data/serving.sqlite 真值, 不修改任何冻结快照)."""
from __future__ import annotations

import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "serving.sqlite"
MINE_ID = "pyhasalmi"
PROFILE = "pyhasalmi-v1"


def day_summary(day: str) -> dict | None:
    """按自然日 YYYY-MM-DD 聚合 8113 条真值: 等级/爆破/震级能量/分时趋势/事件清单。"""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT i.event_id,i.time,i.x,i.y,i.z,i.ml,i.m0,i.e,i.f0,i.n_stations,"
            "i.is_blast,i.e0_calibrated,l.level,l.reason,l.isd"
            " FROM event_index i JOIN event_levels l"
            " ON l.event_id=i.event_id AND l.mine_id=i.mine_id AND l.profile=i.profile"
            " WHERE i.mine_id=? AND i.profile=? AND substr(i.time,1,10)=?"
            " ORDER BY i.time", (MINE_ID, PROFILE, day)).fetchall()
    finally:
        con.close()
    if not rows:
        return None
    levels = Counter(r["level"] for r in rows)
    hours = Counter(str(r["time"])[11:13] for r in rows)
    blasts = sum(1 for r in rows if r["is_blast"])
    xs = [r["x"] for r in rows if r["x"] is not None]
    ys = [r["y"] for r in rows if r["y"] is not None]
    zs = [r["z"] for r in rows if r["z"] is not None]
    mls = [r["ml"] for r in rows if r["ml"] is not None]
    es = [r["e"] for r in rows if r["e"] is not None]
    top = sorted(rows, key=lambda r: -(r["ml"] if r["ml"] is not None else -99))[:8]
    return {
        "mine_id": MINE_ID, "date": day, "event_count": len(rows),
        "levels": dict(levels), "high_count": levels.get("HIGH", 0),
        "medium_count": levels.get("MEDIUM", 0), "low_count": levels.get("LOW", 0),
        "blast_count": blasts, "natural_count": len(rows) - blasts,
        "ml_max": max(mls) if mls else None,
        "ml_mean": round(sum(mls) / len(mls), 4) if mls else None,
        "energy_total": round(sum(es), 2) if es else None,
        "coordinates": {
            "x_range": [round(min(xs), 1), round(max(xs), 1)] if xs else None,
            "y_range": [round(min(ys), 1), round(max(ys), 1)] if ys else None,
            "z_range": [round(min(zs), 1), round(max(zs), 1)] if zs else None,
        },
        "hourly": [{"hour": f"{h:02d}:00", "count": hours.get(f"{h:02d}", 0)} for h in range(24)],
        "top_events": [{
            "event_id": r["event_id"], "time": str(r["time"])[:19],
            "ml": r["ml"], "level": r["level"], "is_blast": bool(r["is_blast"]),
            "reason": r["reason"],
        } for r in top],
        "events": [{
            "event_id": r["event_id"], "time": str(r["time"])[:19],
            "ml": r["ml"], "level": r["level"], "is_blast": bool(r["is_blast"]),
        } for r in rows],
        "note": "等级只取 D07 纯代码定级；e0 未标定时封顶 MEDIUM、禁 HIGH；数值来自只读服务层快照",
    }


def available_days() -> list[str]:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return [r[0] for r in con.execute(
            "SELECT DISTINCT substr(time,1,10) FROM event_index"
            " WHERE mine_id=? AND profile=? ORDER BY 1", (MINE_ID, PROFILE))]
    finally:
        con.close()
