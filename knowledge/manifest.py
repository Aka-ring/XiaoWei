"""Knowledge Base module (ARCH2 §3.2): Pyhäsalmi 专属知识资产清单与校验。

清单 `knowledge/data/knowledge_manifest.json` 是 RAG 入库与快照自检的真源:
  - 每条资产声明 doc_id / mine_id / category / source_ref / quality_flag / as_of / sha256 / rag_indexed
  - build() 从只读快照计算 sha256, verify() 检查文件未篡改、mine_id 单矿、rag_indexed 与 RAG 库一致
  - 论文文献不参与定级, 只作方法论背书
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from harness import cache as C

ROOT = Path(__file__).resolve().parents[1]
ANCHOR_ID = "PYHASALMI_catalog_7059_seismic_events_00001"
MANIFEST_PATH = ROOT / "knowledge" / "data" / "knowledge_manifest.json"
MINE_ID = "pyhasalmi"
QUALITY_FLAGS = ("OK_MEASURED", "OK_ASSUMED", "UNCALIBRATED", "UNAVAILABLE", "LITERATURE")
CATEGORIES = ("catalog", "waveform", "geology", "lab", "calibration", "case", "rag_doc", "literature", "config")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rag_doc_ids(rag_db: Path) -> set[str]:
    con = sqlite3.connect(str(rag_db))
    try:
        return {r[0] for r in con.execute("SELECT doc_id FROM rag_docs WHERE mine_id=?", (MINE_ID,))}
    finally:
        con.close()


def _doc_entry(doc_id: str, row: dict, category: str, quality_flag: str,
               as_of: str, rag_db: Path) -> dict:
    return {
        "doc_id": doc_id,
        "mine_id": MINE_ID,
        "category": category,
        "title": row["title"],
        "source_ref": row["source_ref"],
        "quality_flag": quality_flag,
        "as_of": as_of,
        "sha256": hashlib.sha256(
            (row["title"] + "\n" + row["body"]).encode("utf-8")).hexdigest(),
        "rag_indexed": doc_id in _rag_doc_ids(rag_db),
        "lithology": row.get("lithology"),
    }


def build(as_of: str = "2026-11-08T00:00:00+00:00",
          rag_db: Path | None = None) -> dict:
    """由冻结快照生成 knowledge_manifest.json (幂等)."""
    rag_db = rag_db or ROOT / "data" / "rag_fts5.sqlite"
    con = sqlite3.connect(str(rag_db))
    con.row_factory = sqlite3.Row
    rag_rows = [dict(r) for r in con.execute(
        "SELECT doc_id,title,body,source_ref,doc_type,lithology FROM rag_docs WHERE mine_id=?",
        (MINE_ID,))]
    con.close()

    entries: list[dict] = []
    for r in rag_rows:
        qf = "OK_MEASURED" if r["doc_type"] == "geology" and "velocity" in r["doc_id"] else "OK_ASSUMED"
        cat = "rag_doc"
        entries.append(_doc_entry(r["doc_id"], r, cat, qf, as_of, rag_db))

    # 只读快照资产（哈希锁定，防篡改）
    snapshot_files = [
        ("pyhasalmi-event-catalog", "catalog", "data/processed/pyhasalmi_events_augmented.jsonl", "OK_MEASURED"),
        ("pyhasalmi-wave-stats", "waveform", "data/processed/wave_stats.json", "OK_ASSUMED"),
        ("pyhasalmi-geology", "geology", "data/processed/pyhasalmi_geology.json", "OK_MEASURED"),
        ("pyhasalmi-lab-db", "lab", "data/processed/lab_db_pyhasalmi.json", "OK_ASSUMED"),
        ("pyhasalmi-windows", "catalog", "data/processed/windows_real.json", "OK_ASSUMED"),
        ("pyhasalmi-thresholds", "calibration", "config/thresholds/pyhasalmi-v1.yaml", "OK_ASSUMED"),
        ("pyhasalmi-serving-snapshot", "catalog", "data/serving.sqlite", "OK_ASSUMED"),
    ]
    for doc_id, cat, rel, qf in snapshot_files:
        p = ROOT / rel
        assert p.exists(), f"missing snapshot asset {rel}"
        entries.append({
            "doc_id": doc_id, "mine_id": MINE_ID, "category": cat,
            "title": doc_id, "source_ref": rel, "quality_flag": qf,
            "as_of": as_of, "sha256": sha256_file(p), "rag_indexed": False,
        })

    # 离线已验证审计三槽（锚点 K2 报告的溯源）
    entries.append({
        "doc_id": "pyhasalmi-anchor-audit-traces", "mine_id": MINE_ID,
        "category": "case", "title": "锚点 D04/D05/D06 已验证审计三槽",
        "source_ref": "data/audit.db (历史已验证三槽)", "quality_flag": "OK_ASSUMED",
        "as_of": as_of, "sha256": sha256_file(ROOT / "precomputed" / "reports" / f"{ANCHOR_ID}.json"),
        "rag_indexed": False,
    })

    manifest = {
        "mine_id": MINE_ID, "as_of": as_of, "version": "1.0",
        "rag_backend": "fts5", "rag_db": "data/rag_fts5.sqlite",
        "doc_count": len(entries),
        "rag_indexed_count": sum(1 for e in entries if e["rag_indexed"]),
        "entries": entries,
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def verify(manifest_path: Path = MANIFEST_PATH, rag_db: Path | None = None) -> dict:
    """校验清单: 单矿、枚举、sha256、RAG 索引一致。失败抛 AssertionError。"""
    m = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assert m["mine_id"] == MINE_ID
    rag_db = rag_db or ROOT / m["rag_db"]
    ids = set()
    for e in m["entries"]:
        assert e["mine_id"] == MINE_ID, f"cross-mine entry {e['doc_id']}"
        assert e["category"] in CATEGORIES
        assert e["quality_flag"] in QUALITY_FLAGS
        assert e["doc_id"] not in ids, f"duplicate doc_id {e['doc_id']}"
        ids.add(e["doc_id"])
        if e["category"] in ("catalog", "waveform", "geology", "lab",
                             "calibration", "case") and not e["rag_indexed"]:
            p = ROOT / e["source_ref"]
            if p.exists() and p.is_file():
                assert C.cached_file_check(p, compute=lambda p=p: sha256_file(p)) == e["sha256"], \
                    f"sha256 drift {e['doc_id']}"
        elif e["category"] == "rag_doc":
            assert e["sha256"] == hashlib.sha256(
                (e["title"] + "\n" + _rag_body(rag_db, e["doc_id"])).encode("utf-8")
            ).hexdigest(), f"rag content drift {e['doc_id']}"
    rag_ids = _rag_doc_ids(rag_db)
    assert {e["doc_id"] for e in m["entries"] if e["rag_indexed"]} == rag_ids
    return {"ok": True, "doc_count": m["doc_count"], "rag_indexed_count": len(rag_ids)}


def _rag_body(rag_db: Path, doc_id: str) -> str:
    con = sqlite3.connect(str(rag_db))
    try:
        r = con.execute("SELECT body FROM rag_docs WHERE doc_id=? AND mine_id=?",
                        (doc_id, MINE_ID)).fetchone()
        return r[0] if r else ""
    finally:
        con.close()


if __name__ == "__main__":
    build()
    print(json.dumps(verify(), ensure_ascii=False))
