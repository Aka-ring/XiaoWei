"""K2 rag: P0 SQLite FTS5 with mandatory mine_id filter + 中英双查 (ARCH §7.4)."""
from __future__ import annotations
import re
import sqlite3

# 中文关键词 -> 英文等价查询 (种子文档为中英双语, 但 FTS 对中文切分弱, 双查保召回)
_ZH_EN = {
    "爆破": "blast",
    "速度": "velocity",
    "支护": "support",
    "花岗": "felsic",
    "岩性": "lithology",
    "能量": "energy",
    "断层": "fault",
    "应力": "stress",
    "微震": "microseismic",
    "趋势": "rate",
}


def _variants(query: str) -> list[str]:
    qs = [query]
    for zh, en in _ZH_EN.items():
        if zh in query and en not in qs:
            qs.append(en)
    # ASCII 归一小写; 中文保留原形做 LIKE
    normed = []
    for q in qs:
        q = q.strip()
        if q and q not in normed:
            normed.append(q)
    return normed[:3]


def _sanitize_fts(q: str) -> str:
    # FTS5 特殊字符转空格, 保留中英数字; 词间 OR 提高多关键词召回 (mine_id 过滤保精度)
    q = re.sub(r"[\"'()*+\-/:;<=>?@\\^`|~(){}\[\]]", " ", q)
    toks = [t for t in re.split(r"\s+", q.strip()) if t]
    return " OR ".join(f'"{t}"' for t in toks) if toks else ""


def _like_fallback(con: sqlite3.Connection, query: str, mine_id: str, limit: int) -> list[dict]:
    like = f"%{query[:64]}%"
    rows = con.execute(
        "SELECT d.doc_id,d.title,d.body,d.source_ref,d.doc_type,d.lithology FROM rag_docs d "
        "WHERE d.mine_id=:m AND (d.title LIKE :q OR d.body LIKE :q) LIMIT :l",
        {"m": mine_id, "q": like, "l": limit}).fetchall()
    return [dict(r) for r in rows]


def _fts_search(con: sqlite3.Connection, query: str, mine_id: str, limit: int) -> list[dict]:
    rows = con.execute(
        "SELECT d.doc_id,d.title,d.body,d.source_ref,d.doc_type,d.lithology FROM rag_docs d "
        "JOIN rag_fts f ON f.rowid=d.rowid "
        "WHERE d.mine_id=:m AND rag_fts MATCH :q LIMIT :l",
        {"m": mine_id, "q": query, "l": limit}).fetchall()
    return [dict(r) for r in rows]


def search(db_path: str, query: str, mine_id: str, limit: int = 5) -> list[dict]:
    """中英双查 + LIKE 兜底, mine_id 硬过滤保留 (ARCH §9 DBRules).

    FTS 查询先 sanitize; 中文词追加英文等价变体; 各变体结果按 doc_id 去重保序.
    全失败则逐变体 LIKE, 命中附 _retrieval 说明.
    """
    assert mine_id, "mine_id required (ARCH §9 DBRules)"
    if not query or not query.strip():
        return []
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        seen: dict[str, dict] = {}
        for v in _variants(query):
            sq = _sanitize_fts(v)
            if not sq:
                continue
            try:
                for h in _fts_search(con, sq, mine_id, limit):
                    seen.setdefault(h["doc_id"], h)
            except Exception:
                continue
        if seen:
            return list(seen.values())[:limit]
        # 全变体 FTS 无命中/失败 -> LIKE 兜底
        for v in _variants(query):
            try:
                for h in _like_fallback(con, v, mine_id, limit):
                    h = dict(h)
                    h.setdefault("_retrieval", f"like_fallback: {v[:32]}")
                    seen.setdefault(h["doc_id"], h)
            except Exception:
                continue
        return list(seen.values())[:limit]
    finally:
        con.close()
