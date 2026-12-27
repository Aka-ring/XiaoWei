"""V2.7 服务层持久化测试: 指纹/缓存/物化口径 (ARCH §7.7).

红线:
- 等级只取 D07 纯代码, LLM 不参与
- 输入变了 cache_key 必须变 (不靠时间过期)
- diagnoses 命中即秒回, src_hash 不一致必须 miss
"""
from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from store import serving as S  # noqa: E402
from store import adapters as AD  # noqa: E402


def test_src_hash_changes_on_input_change():
    ev = {"event_id": "E1", "ML": 1.0}
    c1 = {"mu": 1.0}
    c2 = {"mu": 2.0}
    assert S.src_hash(ev, c1) != S.src_hash(ev, c2)


def test_cache_key_covers_all_dims():
    base = ("E1", "SRC", "pyhasalmi-v1", "rv1", "d05-v1", "mock")
    k0 = S.cache_key(*base)
    # 换任一维度 key 必变
    assert S.cache_key("E2", *base[1:]) != k0
    assert S.cache_key(base[0], "SRC2", *base[2:]) != k0
    assert S.cache_key(*base[:3], "rv2", *base[4:]) != k0
    assert S.cache_key(*base[:4], "d06-v1", *base[5:]) != k0
    assert S.cache_key(*base[:5], "deepseek") != k0


def test_event_level_roundtrip(tmp_path):
    db = tmp_path / "s.sqlite"
    S.ensure_schema(db)
    S.upsert_event_store(db, "E1", "pyhasalmi", "pyhasalmi-v1",
                         "2026-11-08T00:00:00+00:00",
                         {"event_id": "E1", "ML": 1.0, "x": 1.0, "y": 2.0}, {})
    ev, ctx = S.get_event(db, "E1")
    assert ev["event_id"] == "E1"
    S.save_event_level(db, "E1", "pyhasalmi", "pyhasalmi-v1", "rv1",
                       "v2.0", "MEDIUM", "r", 1.0, True, True,
                       "2026-11-08T00:00:00+00:00")
    lv = S.get_event_levels(db, "pyhasalmi", "pyhasalmi-v1", "rv1",
                            "2026-11-08T00:00:00+00:00", ["E1"])
    assert lv["E1"]["level"] == "MEDIUM"
    assert lv["E1"]["d01_pass"] is True


def test_diagnosis_lookup_requires_src_hash(tmp_path):
    db = tmp_path / "s.sqlite"
    S.ensure_schema(db)
    out = {"audit_id": "AUD-1", "level": "MEDIUM", "reason": "r",
           "report_zh": "zh", "slots": {}, "evidence": {},
           "audit": {"d01_d08_json": {"D07": "MEDIUM:r"}}}
    as_of = "2026-11-08T00:00:00+00:00"
    src = "SRC1"
    AD.persist_diagnosis(db, out, "E1", "pyhasalmi", "pyhasalmi-v1",
                         "rv1", "d05-v1", "mock", as_of, src)
    hit = AD.lookup_diagnosis(db, "E1", "pyhasalmi-v1", "rv1",
                              "d05-v1", "mock", as_of, src)
    assert hit is not None and hit["audit_id"] == "AUD-1"
    # 输入变了必须 miss
    miss = AD.lookup_diagnosis(db, "E1", "pyhasalmi-v1", "rv1",
                               "d05-v1", "mock", as_of, "SRC_OTHER")
    assert miss is None


def test_cache_self_heals(tmp_path):
    """老数据只有 diagnoses 行、缺 compute_cache 台账时, lookup 应自愈补台账."""
    db = tmp_path / "s.sqlite"
    S.ensure_schema(db)
    out = {"audit_id": "AUD-2", "level": "LOW", "reason": "r",
           "report_zh": "zh", "slots": {}, "evidence": {},
           "audit": {"d01_d08_json": {}}}
    as_of = "2026-11-08T00:00:00+00:00"
    src = "SRC2"
    diag_id = S.save_diagnosis(db, out, "E2", "pyhasalmi", "pyhasalmi-v1",
                               "rv1", "d05-v1", "mock", as_of, src)
    assert S.cache_get(db, S.cache_key("E2", src, "pyhasalmi-v1",
                                       "rv1", "d05-v1", "mock")) is None
    hit = AD.lookup_diagnosis(db, "E2", "pyhasalmi-v1", "rv1",
                              "d05-v1", "mock", as_of, src)
    assert hit is not None and hit["diag_id"] == diag_id
    key = S.cache_key("E2", src, "pyhasalmi-v1", "rv1", "d05-v1", "mock")
    assert S.cache_get(db, key)["result_ref"] == diag_id


def test_cache_invalidate_event(tmp_path):
    db = tmp_path / "s.sqlite"
    S.ensure_schema(db)
    S.cache_put(db, "K1", "E1", "pyhasalmi", "diagnose", "D1", "S1")
    assert S.cache_invalidate_event(db, "E1") == 1
    assert S.cache_get(db, "K1") is None
