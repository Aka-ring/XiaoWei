"""K2 升级回归: provider 降级 / verifier 拒收 / 多槽真值断言 / 四段报告 (ARCH §3.5)."""
from __future__ import annotations
import json
import os
import sqlite3
from pathlib import Path

import pytest
import yaml

from kernel1_solver.schemas import SolveRequest
from kernel1_solver.executor import solve_event
from kernel2_diag import red_lines as RL
from kernel2_diag.provider import generate, LLM_UNAVAILABLE
from kernel2_diag.report import diagnose_event
from kernel2_diag.rag import search
from kernel2_diag.sop import (d01_gate, d04a_stress_summary, d04b_regime_summary,
                              d04c_scale_summary, d05a_static_input,
                              d05b_slot_input, d05c_retain_input,
                              d06_evidence_pack, d07_level)
from kernel2_diag.verifier import SlotOutput, verify

ROOT = Path(__file__).resolve().parents[1]
ANCHOR_ID = "PYHASALMI_catalog_7059_seismic_events_00001"


def _anchor():
    for line in open(ROOT / "data/processed/pyhasalmi_events_augmented.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["event"]["event_id"] == ANCHOR_ID:
            return r
    raise AssertionError("anchor not found")


def _sol():
    r = _anchor()
    return solve_event(SolveRequest(event=r["event"], ctx=r["ctx"], profile="pyhasalmi-v1")), r


def _rule():
    return yaml.safe_load(open(ROOT / "config/thresholds/pyhasalmi-v1.yaml", encoding="utf-8"))


# ── provider 降级 ────────────────────────────────────────────────
def test_provider_retries_once_then_downgrades(monkeypatch):
    """失败重试 1 次后降级 LLM_UNAVAILABLE, 不出现 provider-error 裸串."""
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    calls = {"n": 0}

    import kernel2_diag.provider as P

    def _boom(*a, **k):
        calls["n"] += 1
        raise RuntimeError("Connection error")

    monkeypatch.setattr(P, "_call_once", _boom)
    out = generate("D05", "prompt", temp=0.0, n=1)
    assert calls["n"] == 2, "must retry exactly once"
    assert LLM_UNAVAILABLE in out[0]
    assert "provider-error" not in out[0]


def test_mock_provider_is_deterministic_offline(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    a = generate("D05", "same prompt", temp=0.0, n=1)
    b = generate("D05", "same prompt", temp=0.0, n=1)
    assert a == b and a and "mock" in a[0]


# ── verifier 拒收 ───────────────────────────────────────────────
def test_verifier_rejects_provider_error_text():
    sol, _ = _sol()
    bad = SlotOutput(slot="D05", observation="o", basis="L-SD + Li 2019",
                     explanation="[D05 provider-error] Connection error",
                     uncertainty="u",
                     cited=[{"formula_id": "L-SD", "value": sol.buckets["L"]["L-SD"].value}])
    ok, msg = verify(sol, bad)
    assert not ok and "provider-error" in msg


def test_verifier_rejects_numeric_mismatch_and_level():
    sol, _ = _sol()
    sd = sol.buckets["L"]["L-SD"]
    mismatch = SlotOutput(slot="D05", observation="o", basis="L-SD",
                          explanation="e", uncertainty="u",
                          cited=[{"formula_id": "L-SD", "value": float(sd.value) + 999}])
    ok, msg = verify(sol, mismatch)
    assert not ok and "grounding fail" in msg
    lvl = SlotOutput(slot="D05", observation="o", basis="L-SD", explanation="e",
                     uncertainty="u", cited=[], level="HIGH")
    # SlotOutput 不接受 level 字段 -> pydantic 忽略多余; 红线直接查 dict
    ok2, msg2 = RL.check_no_level_set({"level": "HIGH"})
    assert not ok2


# ── 多槽装配真值断言 ────────────────────────────────────────────
def test_multi_slot_assembly_uses_real_table_values():
    sol, _ = _sol()
    E, L = sol.buckets["E"], sol.buckets["L"]
    d04a = d04a_stress_summary(sol, t_ei_med=0.2, t_ei_flag="UNCALIBRATED", stress_pct=0.72)
    assert d04a["E-SIGA"]["value"] == E["E-SIGA"].value
    assert d04a["E-SIGA"]["flag"] == E["E-SIGA"].quality_flag
    assert d04a["T-EI"]["value"] == 0.2 and d04a["stress_percentile"] == 0.72

    d04b = d04b_regime_summary(sol)
    assert d04b["E-DME"]["value"] == E["E-DME"].value
    d04c = d04c_scale_summary(sol)
    assert d04c["E-DSIG"]["value"] == E["E-DSIG"].value
    assert d04c["E-VA"]["value"] == E["E-VA"].value

    d05a = d05a_static_input(sol)
    assert d05a["L-STATIC"]["value"] == L["L-STATIC"].value
    assert d05a["unknown"] is False
    d05b = d05b_slot_input(sol)
    assert d05b["L-SD"]["value"] == L["L-SD"].value
    assert d05b["L-SD"]["flag"] == L["L-SD"].quality_flag
    d05c = d05c_retain_input(sol)
    assert d05c["L-RETAIN"]["value"] == L["L-RETAIN"].value


def test_d06_evidence_pack_splits_supporting_contradicting():
    hits = [
        {"doc_id": "d1", "doc_type": "geology", "title": "velocity model", "source_ref": "s1"},
        {"doc_id": "d2", "doc_type": "case", "title": "Blast vs natural discriminator",
         "source_ref": "s2"},
    ]
    pack = d06_evidence_pack(hits)
    assert pack["n_hits"] == 2
    assert [s["doc_id"] for s in pack["supporting"]] == ["d1"]
    assert [c["doc_id"] for c in pack["contradicting"]] == ["d2"]
    assert d06_evidence_pack([])["note"] == "无相似案例"


# ── 四段报告 + 等级只取 D07 ─────────────────────────────────────
def test_diagnose_event_report_and_level_from_d07(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    sol, r = _sol()
    rule = _rule()
    out = diagnose_event(sol, r["ctx"], rule, rag_hits=[], prompt_version="d05-v1")
    level_d07, reason_d07 = d07_level(sol, rule)
    assert out["level"] == level_d07 == "MEDIUM"
    assert out["reason"] == reason_d07
    # 三槽齐备
    assert set(out["slots"]) == {"D04", "D05", "D06"}
    for name, s in out["slots"].items():
        assert s["verifier"] == "verifier pass", (name, s["verifier"])
        # cited 必须命中解算表数值
        for c in s["output"]["cited"]:
            cell = None
            for b in sol.buckets.values():
                if c["formula_id"] in b:
                    cell = b[c["formula_id"]]
            assert cell is not None and abs(float(cell.value) - float(c["value"])) < 1e-6
    # 报告四段 + 采场取芯标定清单
    rep = out["report_zh"]
    for seg in ("一、地质背景", "二、趋势研判", "三、机理分析", "四、等级结论",
                "五、院士理论标定清单"):
        assert seg in rep, seg
    for item in ("σ_static", "σ_c", "PPV_c", "e0", "CEF", "WET_P"):
        assert item in rep, item
    assert "MEDIUM" in rep and "D07 纯代码定级" in rep
    # 审计链含 D04a/b/c D05a/b/c D06 D07
    steps = out["audit"]["d01_d08_json"]
    for k in ("D04a", "D04b", "D04c", "D05a", "D05b", "D05c", "D06", "D07"):
        assert k in steps, k
    assert len(out["traces"]) == 3
    assert all(t["prompt_version"] == "d05-v1" for t in out["traces"])


def test_report_degrades_without_llm(monkeypatch):
    """provider 失败 -> 报告仍出四段, 不含 provider-error, 等级不变."""
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    import kernel2_diag.provider as P
    monkeypatch.setattr(P, "_call_once",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    sol, r = _sol()
    rule = _rule()
    out = diagnose_event(sol, r["ctx"], rule, rag_hits=[])
    assert out["level"] == "MEDIUM"
    assert "provider-error" not in out["report_zh"]
    assert "LLM_UNAVAILABLE" in out["report_zh"]
    for s in out["slots"].values():
        assert s["verifier"] == "verifier pass"
        assert s["downgraded"] is True


# ── RAG 中英双查 ────────────────────────────────────────────────
def test_rag_bilingual_query_and_mine_filter(tmp_path):
    from store.seed_fts5 import seed, docs_p0_minimal
    db = str(tmp_path / "rag.sqlite")
    con = sqlite3.connect(db)
    con.executescript(open(ROOT / "store/schema.sql", encoding="utf-8").read())
    seed(db, docs_p0_minimal())
    con.commit()
    con.close()
    zh = search(db, "爆破 判别", "pyhasalmi", 5)
    assert zh, "Chinese query must hit"
    en = search(db, "velocity model", "pyhasalmi", 5)
    assert en, "English query must hit"
    assert all(h["doc_id"].startswith("pyhasalmi-") for h in zh + en)
    # mine_id 硬过滤: 别的矿查不到
    assert search(db, "爆破 判别", "othermine", 5) == []
    # 种子文档双语
    titles = " ".join(h["title"] for h in search(db, "felsic", "pyhasalmi", 10))
    assert any("一" <= ch <= "鿿" for ch in titles)
