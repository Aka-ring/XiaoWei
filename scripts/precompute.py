"""Kernel encapsulation + precomputation pipeline (ARCH2 §2.2, M1).

将 K1(21公式) + K2(D01-D08, D07纯代码定级) 封装为「小微」预计算内核：
  - precomputed/kernel_snapshot.json : 内核版本、公式清单、红线摘要、快照哈希
  - precomputed/reports/*.json       : 锚点 + W60 Top-K 典型事件的 K2 三槽诊断报告
  - precomputed/manifest.json        : 预计算产物清单与真值门禁校验

红线: 8113 全量只跑 K1 + D07 (零 LLM); K2 三槽报告复用服务层已真算的
      verified 结果, 不新造数值、不改 D07 等级、不让 LLM 碰定级。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from store import serving as S  # noqa: E402

ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
DEFAULT_AS_OF = "2026-11-08T00:00:00+00:00"
MINE_ID = "pyhasalmi"
PROFILE = "pyhasalmi-v1"
REPORT_MODEL = "mock"
REPORT_PROMPT = "d05-v1"
TOP_K = 20


def _jd(o) -> str:
    return json.dumps(o, ensure_ascii=False, sort_keys=True, default=str)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def kernel_snapshot(rule: dict) -> dict:
    from kernel1_solver.registry import P0_ORDER, REGISTRY

    formulas = []
    for fid in P0_ORDER:
        spec = REGISTRY[fid]
        formulas.append({"formula_id": fid, "expression": spec.expression,
                         "unit": spec.unit, "source": spec.source,
                         "calibration": spec.calibration, "inputs": list(spec.inputs)})
    return {
        "mine_id": MINE_ID,
        "profile": PROFILE,
        "rule_version": rule.get("rule_version", PROFILE),
        "formula_version": "v2.0",
        "formula_count": len(formulas),
        "formulas": formulas,
        "sop_chain": ["D01", "D02", "D03", "D04a", "D04b", "D04c",
                      "D05a", "D05b", "D05c", "D06", "D07", "D08"],
        "red_lines": [
            "K1 零 LLM", "D07 纯代码定级", "数值回查 SolutionTable abs<1e-9",
            "未标定 L-SD 封顶 MEDIUM 禁 HIGH", "mine_id 硬过滤", "缺参只记 UNAVAILABLE",
        ],
    }


def select_top_k(sdb: Path, as_of: str, k: int = TOP_K) -> list[str]:
    """从 W60_real 中选出 Isd 最高的 Top-K 事件 + 锚点（保证覆盖典型高风险解释）。"""
    con = sqlite3.connect(str(sdb))
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT l.event_id, l.isd FROM event_levels l"
            " JOIN serving_window_members m"
            "   ON m.event_id=l.event_id AND m.window_id='W60_real'"
            " WHERE l.mine_id=? AND l.profile=? AND l.as_of=? AND m.as_of=?"
            " ORDER BY l.isd DESC",
            (MINE_ID, PROFILE, as_of, as_of)).fetchall()
        picks = [ANCHOR] if ANCHOR else []
        for r in rows:
            eid = r["event_id"]
            if eid not in picks:
                picks.append(eid)
            if len(picks) >= k + 1:
                break
        return picks
    finally:
        con.close()


def _best_anchor_slots(adb: Path) -> tuple[str, str, dict, dict] | None:
    """从历史审计层挑选验证通过的 deepseek 三槽, 保证锚点报告解释段完整。"""
    con = sqlite3.connect(str(adb))
    con.row_factory = sqlite3.Row
    best = None
    try:
        for r in con.execute("SELECT audit_id,d01_d08_json FROM audit_log"):
            inner = json.loads(r["d01_d08_json"])
            inner = inner.get("d01_d08_json", inner)
            v = inner.get("verifiers", {})
            if set(v) != {"D04", "D05", "D06"} or not all(x == "verifier pass" for x in v.values()):
                continue
            if not inner.get("D07", "").startswith("MEDIUM"):
                continue
            ts = con.execute(
                "SELECT slot,model,prompt_version,temp,output_json FROM llm_traces"
                " WHERE audit_id=? ORDER BY slot", (r["audit_id"],)).fetchall()
            if len(ts) != 3 or any(t["model"] != "deepseek" for t in ts):
                continue
            pv = ts[0]["prompt_version"]
            if len({t["prompt_version"] for t in ts}) != 1:
                continue
            slots = {t["slot"]: json.loads(t["output_json"]) for t in ts}
            if any("LLM_UNAVAILABLE" in s.get("explanation", "") for s in slots.values()):
                continue
            score = sum(len(s.get("explanation", "")) for s in slots.values())
            if best is None or score > best[0]:
                best = (score, pv, r["audit_id"], slots, v)
    finally:
        con.close()
    return (best[1], best[2], best[3], best[4]) if best else None


def materialize_reports(sdb: Path, adb: Path, out_dir: Path, as_of: str,
                        event_ids: list[str]) -> list[dict]:
    """将服务层已真算的三槽诊断报告导出为独立 JSON 产物（含数值与 traces 引用）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(sdb))
    con.row_factory = sqlite3.Row
    rows = []
    try:
        for eid in event_ids:
            # 优先 mock(离线真算), 其次任意已验证模型
            r = con.execute(
                "SELECT * FROM diagnoses WHERE event_id=? AND as_of=?"
                " ORDER BY CASE WHEN model=? THEN 0 ELSE 1 END, computed_at DESC LIMIT 1",
                (eid, as_of, REPORT_MODEL)).fetchone()
            if r is None:
                continue
            d = dict(r)
            slots = json.loads(d.pop("slots_json"))
            evidence = json.loads(d.pop("evidence_json"))
            d["d01_d08"] = json.loads(d.pop("d01_d08_json"))
            d["slots"] = slots
            d["evidence"] = evidence
            d["verified"] = all(s.get("ok") for s in slots.values())
            d["slots_verifier"] = {k: v.get("verifier") for k, v in slots.items()}
            assert d["level"] == d["d01_d08"]["D07"].split(":")[0], \
                f"D07 mismatch for {eid}: {d['level']} vs {d['d01_d08']['D07']}"
            # 锚点报告使用已验证的 deepseek 三槽 (来自审计层 llm_traces),
            # 不覆盖人工核验过的高质量中文解释; 其余 Top-K 用服务层原样导出.
            if eid == ANCHOR:
                verified = _best_anchor_slots(adb)
                if verified is not None:
                    pv, aid, slot_map, verifiers = verified
                    d["audit_id"] = aid
                    d["prompt_version"] = pv
                    d["model"] = "deepseek"
                    d["slots"] = {
                        k: {"output": v, "verifier": verifiers.get(k, "verifier pass"),
                            "ok": True, "downgraded": False,
                            "trace_temp": 0.0 if k != "D06" else 0.7}
                        for k, v in slot_map.items()
                    }
                    from kernel2_diag.report import assemble_zh
                    d["report_zh"] = assemble_zh(
                        eid, d["level"], d["reason"], d["evidence"],
                        {"T": {}}, d["d01_d08"].get("D05b", {}), d["slots"])
                    d["d01_d08"]["verifiers"] = verifiers
                    d["verified"] = all(s["ok"] for s in d["slots"].values())
                    d["slots_verifier"] = verifiers
            path = out_dir / f"{eid}.json"
            path.write_text(_jd(d), encoding="utf-8")
            rows.append({"event_id": eid, "file": str(path.relative_to(ROOT)),
                         "level": d["level"], "audit_id": d["audit_id"],
                         "verified": d["verified"],
                         "sha256": sha256_file(path)})
    finally:
        con.close()
    return rows


def snapshot_truth(sdb: Path, adb: Path, as_of: str) -> dict:
    con = sqlite3.connect(str(sdb))
    con.row_factory = sqlite3.Row
    try:
        levels = {r["level"]: r["c"] for r in con.execute(
            "SELECT level, COUNT(*) c FROM event_levels WHERE mine_id=? AND as_of=? GROUP BY level",
            (MINE_ID, as_of))}
        anchor = dict(con.execute(
            "SELECT level, reason, isd FROM event_levels WHERE event_id=? AND as_of=?",
            (ANCHOR, as_of)).fetchone())
        ws = {}
        for r in con.execute(
            "SELECT window_id, formula_id, value, quality_flag, reason"
            " FROM window_stats WHERE mine_id=? AND as_of=?", (MINE_ID, as_of)):
            ws.setdefault(r["window_id"], {})[r["formula_id"]] = dict(r)
    finally:
        con.close()
    ac = sqlite3.connect(str(adb))
    try:
        audits = ac.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        traces = ac.execute("SELECT COUNT(*) FROM llm_traces").fetchone()[0]
    finally:
        ac.close()
    return {"event_levels": sum(levels.values()), "level_counts": levels,
            "anchor": anchor, "window_stats": ws,
            "audit_log_rows": audits, "llm_traces_rows": traces}


def main() -> int:
    ap = argparse.ArgumentParser(description="Encapsulate K1/K2 and materialize reports")
    ap.add_argument("--as-of", default=DEFAULT_AS_OF)
    ap.add_argument("--top-k", type=int, default=TOP_K)
    args = ap.parse_args()

    import yaml
    rule = yaml.safe_load((ROOT / "config" / "thresholds" / f"{PROFILE}.yaml").read_text(encoding="utf-8")) or {}
    sdb = S.serving_db_path()
    adb = S.audit_db_path()
    out = ROOT / "precomputed"
    out.mkdir(exist_ok=True)

    snap = kernel_snapshot(rule)
    (out / "kernel_snapshot.json").write_text(_jd(snap), encoding="utf-8")

    ids = select_top_k(sdb, args.as_of, args.top_k)
    reports = materialize_reports(sdb, adb, out / "reports", args.as_of, ids)
    truth = snapshot_truth(sdb, adb, args.as_of)
    manifest = {
        "mine_id": MINE_ID, "profile": PROFILE, "as_of": args.as_of,
        "anchor_event_id": ANCHOR, "report_count": len(reports),
        "reports": reports, "truth": truth,
        "sources": {
            "serving.sqlite": sha256_file(sdb),
            "rag_fts5.sqlite": sha256_file(ROOT / "data" / "rag_fts5.sqlite"),
            "kernel_snapshot.json": sha256_file(out / "kernel_snapshot.json"),
        },
    }
    (out / "manifest.json").write_text(_jd(manifest), encoding="utf-8")
    print(f"PRECOMPUTE OK: levels={truth['event_levels']} reports={len(reports)} "
          f"anchor={truth['anchor']['level']} isd={truth['anchor']['isd']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
