"""M2 门禁: 知识库清单 + RAG 中英双查/越权拒绝/引用溯源 (ARCH2 §3.1-3.2)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from knowledge import manifest as KB
from knowledge import rag as RAG
from kernel2_diag.sop import d06_evidence_pack

ROOT = Path(__file__).resolve().parents[1]


def test_knowledge_manifest_build_and_verify():
    m = KB.build()
    assert m["mine_id"] == "pyhasalmi"
    assert m["doc_count"] >= 15
    assert m["rag_indexed_count"] == 7
    v = KB.verify()
    assert v["ok"] is True
    assert v["doc_count"] == m["doc_count"]
    data = json.loads(KB.MANIFEST_PATH.read_text(encoding="utf-8"))
    for e in data["entries"]:
        assert set(("doc_id", "mine_id", "source_ref", "quality_flag",
                    "as_of", "sha256", "rag_indexed")).issubset(e)


def test_knowledge_manifest_detects_tampering(tmp_path):
    src = KB.MANIFEST_PATH.read_text(encoding="utf-8")
    changed = json.loads(src)
    changed["entries"][0]["sha256"] = "0" * 64
    p = tmp_path / "tampered.json"
    p.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(AssertionError):
        KB.verify(p)


def test_rag_mine_id_mandatory_and_cross_mine_rejected():
    with pytest.raises(ValueError):
        RAG.search("blast", None)
    with pytest.raises(ValueError):
        RAG.search("blast", "")
    with pytest.raises(ValueError):
        RAG.search("blast", "some_other_mine")
    assert RAG.ensure_mine("pyhasalmi") == "pyhasalmi"


def test_rag_zh_en_recall_and_provenance():
    ev = RAG.eval_recall()
    assert ev["recall_at_k_mean"] == 1.0
    assert ev["mine_id_required"] and ev["cross_mine_rejected"]
    for term in ("支护", "爆破", "岩性", "能量", "速度"):
        assert len(RAG.search(term, "pyhasalmi", 5)) >= 1
    for term in ("support", "blast", "lithology", "energy", "velocity"):
        assert len(RAG.search(term, "pyhasalmi", 5)) >= 1

    prov = RAG.search_with_provenance("长英质围岩支护", "pyhasalmi")
    assert prov["evidence_nonempty"] is True
    assert prov["supporting"]
    assert set(prov["doc_ids"]).issubset({h["doc_id"] for h in prov["hits"]})
    assert all(d["mine_id"] == "pyhasalmi" for d in prov["supporting"] + prov["contradicting"])


def test_rag_doc_ids_flow_into_d06_evidence():
    hits = RAG.search("blast velocity support", "pyhasalmi", 6)
    pack = d06_evidence_pack(hits)
    assert pack["n_hits"] == len(hits)
    assert {d["doc_id"] for d in pack["supporting"] + pack["contradicting"]} <= \
        {h["doc_id"] for h in hits}
