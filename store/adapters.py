"""Serving adapters: 把服务层物化表接到 K1/K2 内核上 (ARCH V2.7 §7.7).

职责边界:
  - store/serving.py  只管表与读写 (不知道 K1/K2)
  - 本模块            只管"内核结果 -> 服务层"的编排 (不知道 SQL 细节)

红线: 写入服务层的等级只来自 D07 纯代码, LLM 不参与定级.
"""
from __future__ import annotations

import time

from store import serving as S


def rule_version_of(rule: dict, default: str = "pyhasalmi-v1") -> str:
    return (rule or {}).get("rule_version") or default


def model_of() -> str:
    """当前生效的 LLM provider 名 (mock / deepseek / openai_compat)."""
    import os
    return os.getenv("LLM_PROVIDER", "mock")


def profile_of(inp_profile: str | None, default: str = "pyhasalmi-v1") -> str:
    return inp_profile or default


def as_of_of(req_as_of: str | None) -> str:
    """解算 as_of. 缺省用固定服务层版本号, 保证同一批物化可复用."""
    return req_as_of or "2026-11-08T00:00:00+00:00"


# ── 事件级定级物化 (零 LLM) ─────────────────────────────────────
def persist_event_level(db, sol, level: str, reason: str,
                        d01_pass: bool, d02_pass: bool, mine_id: str,
                        profile: str, rule_version: str, as_of: str) -> None:
    sd = sol.buckets.get("L", {}).get("L-SD")
    isd = sd.value if sd is not None and isinstance(sd.value, (int, float)) else None
    S.save_event_level(db, sol.event_id, mine_id, profile, rule_version,
                       sol.formula_version, level, reason, isd,
                       d01_pass, d02_pass, as_of)


def persist_event(db, event: dict, ctx: dict, mine_id: str,
                  profile: str, as_of: str) -> str:
    """写事件真值宽表 + 索引. 返回 src_hash."""
    eid = str(event.get("event_id", ""))
    return S.upsert_event_store(db, eid, mine_id, profile, as_of, event, ctx)


# ── 诊断报告物化 + 幂等缓存 ─────────────────────────────────────
def lookup_diagnosis(db, event_id: str, profile: str, rule_version: str,
                     prompt_version: str, model: str, as_of: str,
                     src_hash_value: str) -> dict | None:
    """按输入指纹查已物化的诊断报告.

    命中条件: event_id + profile + rule_version + prompt_version + model + as_of
    且 src_hash 一致 (输入变了即 miss, 不靠时间过期).

    V2.7 P1: 先查 compute_cache 台账 (cache_key 命中即稳定引用 audit_id),
    台账 miss 但 diagnoses 有行则回填台账后返回 (自愈).
    """
    key = S.cache_key(event_id, src_hash_value, profile, rule_version,
                      prompt_version, model)
    try:
        hit = S.cache_get(db, key)
    except Exception:
        hit = None
    if hit is not None:
        if src_hash_value and hit.get("src_hash") != src_hash_value:
            return None
        ref = hit.get("result_ref") or ""
        row = None
        try:
            row = S.get_diagnosis_by_id(db, ref)
        except AttributeError:
            row = None
        if row is None:
            row = S.get_diagnosis(db, event_id, profile, rule_version,
                                  prompt_version, model, as_of)
        if row is None:
            return None
        if src_hash_value and row.get("src_hash") != src_hash_value:
            return None
        return row
    row = S.get_diagnosis(db, event_id, profile, rule_version,
                          prompt_version, model, as_of)
    if row is None:
        return None
    if src_hash_value and row.get("src_hash") != src_hash_value:
        return None
    # 自愈: 诊断行存在但台账缺失 (老数据), 补写台账保证审计 ID 可稳定引用
    try:
        S.cache_put(db, key, event_id, row.get("mine_id") or "pyhasalmi",
                    "diagnose", row.get("diag_id") or "", src_hash_value)
    except Exception:
        pass
    return row


def persist_diagnosis(db, out: dict, event_id: str, mine_id: str,
                      profile: str, rule_version: str, prompt_version: str,
                      model: str, as_of: str, src_hash_value: str,
                      llm_cost_ms: int | None = None) -> str:
    """写诊断物化 + 幂等缓存条目. 返回 diag_id."""
    diag_id = S.save_diagnosis(db, out, event_id, mine_id, profile,
                               rule_version, prompt_version, model, as_of,
                               src_hash_value, llm_cost_ms)
    key = S.cache_key(event_id, src_hash_value, profile, rule_version,
                      prompt_version, model)
    S.cache_put(db, key, event_id, mine_id, "diagnose", diag_id, src_hash_value)
    return diag_id


def diagnosis_response(out: dict, cached: bool = False) -> dict:
    """统一诊断响应契约 (与前端 DiagnoseReport 对齐)."""
    slots = out.get("slots", {}) or {}
    d05 = slots.get("D05", {}) or {}
    return {
        "event_id": out.get("event_id", ""),
        "profile": out.get("profile", "pyhasalmi-v1"),
        "rule_version": out.get("rule_version", "pyhasalmi-v1"),
        "level": out.get("level", "UNKNOWN"),
        "reason": out.get("reason", ""),
        "d01": out.get("d01", ""),
        "d02": out.get("d02", ""),
        "verifier": d05.get("verifier", ""),
        "slot": d05.get("output", {}),
        "slots": slots,
        "report_zh": out.get("report_zh", ""),
        "evidence": out.get("evidence", {}),
        "audit_id": out.get("audit_id", ""),
        "cached": cached,
    }


def cached_to_out(row: dict) -> dict:
    """把服务层 diagnoses 行还原成内核 out 结构 (供 diagnosis_response 复用)."""
    return {
        "event_id": row.get("event_id", ""),
        "profile": row.get("profile", ""),
        "rule_version": row.get("rule_version", ""),
        "level": row.get("level", "UNKNOWN"),
        "reason": row.get("reason", ""),
        "d01": "",
        "d02": "",
        "slots": row.get("slots", {}) or {},
        "report_zh": row.get("report_zh", ""),
        "evidence": row.get("evidence", {}) or {},
        "audit_id": row.get("audit_id", ""),
    }


def timed(fn, *args, **kwargs):
    """计时执行, 返回 (result, elapsed_ms)."""
    t0 = time.perf_counter()
    r = fn(*args, **kwargs)
    return r, int((time.perf_counter() - t0) * 1000)
