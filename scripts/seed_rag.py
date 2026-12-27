#!/usr/bin/env python3
"""Seed the dedicated RAG database (ARCH V2.7 §7.4).

Usage:
    .venv/bin/python scripts/seed_rag.py

Why a dedicated DB (V2.7 fixes P0 defect):
  - old RAG_DB_PATH default pointed at data/rag_fts5.sqlite, never seeded, 1-byte empty file
  - real rag_docs rows lived in data/pilot.sqlite (audit DB) - responsibilities mixed
  - result: /v1/diagnose D06 always 0 hits -> "no similar cases"

This script seeds geology + P0 minimal 6 docs into the RAG DB, decoupled from audit/serving.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from store import serving as S  # noqa: E402
from store.seed_fts5 import seed, docs_from_geology, docs_p0_minimal  # noqa: E402


def main() -> int:
    db = S.rag_db_path()
    db.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(str(db))
    try:
        con.executescript((ROOT / "store" / "schema.sql").read_text(encoding="utf-8"))
        con.commit()
    finally:
        con.close()

    n = seed(db, docs_from_geology(ROOT / "data" / "processed" / "pyhasalmi_geology.json"))
    n += seed(db, docs_p0_minimal())
    print(f"rag_docs seeded: {n} -> {db}")

    from kernel2_diag.rag import search
    zh = search(str(db), "爆破 判别", "pyhasalmi", 6)
    en = search(str(db), "velocity support felsic", "pyhasalmi", 6)
    print(f"  zh hits={len(zh)}  en hits={len(en)}")
    if not zh or not en:
        print("FATAL: RAG self-check failed", file=sys.stderr)
        return 1
    for h in (zh + en)[:6]:
        print(f"  - {h['doc_id']:32} {h['title'][:50]}")
    print("RAG SEED OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
