"""M1 门禁: 内核封装 + 全量预计算真值 (ARCH2 §2.2 / §7)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
AS_OF = "2026-11-08T00:00:00+00:00"


def _manifest() -> dict:
    return json.loads((ROOT / "precomputed" / "manifest.json").read_text(encoding="utf-8"))


def test_kernel_snapshot_21_formulas_and_red_lines():
    snap = json.loads((ROOT / "precomputed" / "kernel_snapshot.json").read_text(encoding="utf-8"))
    assert snap["mine_id"] == "pyhasalmi"
    assert snap["formula_count"] == 21
    assert len(snap["formulas"]) == 21
    assert snap["sop_chain"] == ["D01", "D02", "D03", "D04a", "D04b", "D04c",
                                 "D05a", "D05b", "D05c", "D06", "D07", "D08"]
    assert "K1 零 LLM" in snap["red_lines"]
    assert "D07 纯代码定级" in snap["red_lines"]


def test_precomputed_truth_values_8113_anchor_windows():
    m = _manifest()
    t = m["truth"]
    assert t["event_levels"] == 8113
    assert t["level_counts"] == {"MEDIUM": 8040, "LOW": 73}
    assert m["report_count"] >= 1

    anchor = t["anchor"]
    assert anchor["level"] == "MEDIUM"
    assert round(anchor["isd"], 2) == 89.51
    assert "UNCALIBRATED" in anchor["reason"] and "HIGH forbidden" in anchor["reason"]

    w60 = t["window_stats"]["W60_real"]
    assert round(w60["T-B"]["value"], 4) == 0.9988
    assert round(w60["T-EI"]["value"], 4) == -0.2415
    assert w60["T-EI"]["quality_flag"] == "UNCALIBRATED"
    assert round(w60["T-BEN"]["value"], 1) == 153647.9
    assert round(w60["T-RATE"]["value"], 1) == 46.6

    w20 = t["window_stats"]["W20_real"]
    for fid in ("T-B", "T-EI", "T-BEN", "T-RATE"):
        assert w20[fid]["quality_flag"] == "UNAVAILABLE"
        assert w20[fid]["reason"] == "N_lt_50"


def test_anchor_precomputed_report_verified_and_d07_consistent():
    r = json.loads((ROOT / "precomputed" / "reports" / f"{ANCHOR}.json").read_text(encoding="utf-8"))
    assert r["event_id"] == ANCHOR and r["level"] == "MEDIUM"
    assert r["verified"] is True
    assert set(r["slots"]) == {"D04", "D05", "D06"}
    assert all(s["ok"] for s in r["slots"].values())
    assert r["d01_d08"]["D07"].startswith("MEDIUM:")
    assert "LLM 未参与" in r["report_zh"]
    assert r["slots"]["D04"]["output"]["cited"][0]["formula_id"].startswith("E-")
    assert r["slots"]["D05"]["output"]["cited"][0]["formula_id"] == "L-SD"


def test_snapshot_hashes_match_files():
    import hashlib
    m = _manifest()
    for rel, digest in m["sources"].items():
        p = ROOT / "precomputed" / rel if rel.endswith(".json") else ROOT / "data" / rel
        assert p.exists(), rel
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, rel


def test_serving_db_matches_manifest_counts():
    m = _manifest()
    con = sqlite3.connect(str(ROOT / "data" / "serving.sqlite"))
    try:
        assert con.execute("SELECT COUNT(*) FROM event_levels").fetchone()[0] == 8113
        w60 = [r[0] for r in con.execute(
            "SELECT event_id FROM serving_window_members WHERE window_id='W60_real'")]
        counts = dict(con.execute(
            "SELECT level,COUNT(*) FROM event_levels WHERE event_id IN (%s) GROUP BY level"
            % ",".join("?" * len(w60)), w60))
        assert counts == {"MEDIUM": 2796, "LOW": 25}
    finally:
        con.close()
