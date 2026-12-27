"""RAG 模块 (ARCH2 §3.1): FTS5 + mine_id 硬过滤 + 中英双查 + LIKE 兜底 + 引用溯源。

在 K2 rag.search 之上补齐:
  - RAG_BACKEND 契约 (仅 fts5)
  - ensure_mine() 显式拒绝空 mine_id / 跨矿
  - search_with_provenance() 输出 doc_id 与 supporting/contradicting 证据集
  - eval_recall() 中英双语召回评测
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from kernel2_diag import rag as K2_RAG
from kernel2_diag.sop import d06_evidence_pack
from store import serving as S

ROOT = Path(__file__).resolve().parents[1]
MINE_ID = "pyhasalmi"
BACKEND = os.getenv("RAG_BACKEND", "fts5")


def ensure_mine(mine_id: str | None) -> str:
    if not mine_id or mine_id != MINE_ID:
        raise ValueError(f"mine_id required and must be {MINE_ID} (cross-mine forbidden)")
    return mine_id


def rag_db_path() -> Path:
    return S.rag_db_path()


def search(query: str, mine_id: str | None, limit: int = 5) -> list[dict]:
    """硬过滤 mine_id; 空/跨矿直接拒绝 (与 K2/ARCH §9 DBRules 一致)."""
    if BACKEND != "fts5":
        raise ValueError(f"unsupported RAG_BACKEND={BACKEND}")
    ensure_mine(mine_id)
    return K2_RAG.search(str(rag_db_path()), query, mine_id, limit)


def search_with_provenance(query: str, mine_id: str | None, limit: int = 5) -> dict:
    """返回 hits + D06 supporting/contradicting 证据集, doc_id 全量可回溯。"""
    hits = search(query, mine_id, limit)
    pack = d06_evidence_pack(hits)
    # D06 证据条目保留 doc_id 可回溯 + mine_id 单矿标签 (不更改 K2 语义)
    for group in ("supporting", "contradicting"):
        for item in pack[group]:
            item["mine_id"] = mine_id
    return {
        "mine_id": mine_id, "query": query, "backend": BACKEND,
        "hits": hits,
        "doc_ids": [h["doc_id"] for h in hits],
        "supporting": pack["supporting"],
        "contradicting": pack["contradicting"],
        "evidence_nonempty": bool(pack["supporting"] or pack["contradicting"]),
    }


EVAL_QUERIES = {
    "zh": ["爆破", "支护", "岩性", "能量趋势", "速度模型"],
    "en": ["blast", "support", "lithology", "energy", "velocity"],
}


def eval_recall(k: int = 5) -> dict:
    """中英双语召回评测: 每组每问至少命中 1 篇同矿文档. 越权用例必拒."""
    out: dict = {"k": k, "zh": {}, "en": {}, "cross_mine_rejected": False}
    for lang, queries in EVAL_QUERIES.items():
        for q in queries:
            hits = search(q, MINE_ID, k)
            out[lang][q] = {"count": len(hits),
                            "doc_ids": [h["doc_id"] for h in hits],
                            "recall_at_k": 1.0 if hits else 0.0}
    try:
        search("blast", "other_mine", k)
    except ValueError:
        out["cross_mine_rejected"] = True
    out["mine_id_required"] = _rejects_empty()
    out["recall_at_k_mean"] = (
        sum(v["recall_at_k"] for v in out["zh"].values())
        + sum(v["recall_at_k"] for v in out["en"].values())
    ) / (len(EVAL_QUERIES["zh"]) + len(EVAL_QUERIES["en"]))
    return out


def _rejects_empty() -> bool:
    try:
        search("blast", None, 5)
        return False
    except ValueError:
        return True


if __name__ == "__main__":
    import json
    print(json.dumps(eval_recall(), ensure_ascii=False, indent=2))
