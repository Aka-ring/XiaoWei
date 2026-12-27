"""小微 K3 智能体受约束推理层: 基于 K1/K2 确定性真值，用 DeepSeek 做综合研判与自然语言讲解。

红线:
  - 不参与 D07 定级、不选公式、不改阈值、不编造新数值;
  - 所有事实先由 MCP 工具取回只读快照, LLM 只在该事实范围内推理;
  - 生成文本经数值/等级/日期一致性门检查, 不通过则回退确定性模板。
"""
from __future__ import annotations

import json
import os
import re

from harness import cache as C

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

SYS_ZH = (
    "你是「小微」，Pyhäsalmi 地下金属矿的微震垂类智能助手，面向总工与技术汇报。"
    "你基于已由确定性物理内核（K1 21 公式、K2 D01–D08 / D07 纯代码定级）算出的只读真值做综合研判与讲解。"
    "严格红线：禁止修改或重新判定 level/等级颜色，禁止选择公式或迁移阈值，"
    "禁止编造任何不在『已核验事实』中的新数字、日期、事件编号、地点或结论；"
    "对 UNCALIBRATED / OK_ASSUMED 缺口必须诚实披露，高危须提示 HITL 人工审批与 contract_hash 门控。"
    "语言专业、简洁、有条理（要点 ≤ 5 条），使用简体中文，不要输出 JSON 或 markdown 标题。"
)

_QUANT_KEYS = (
    "event_count", "blast_count", "natural_count", "high_count", "medium_count",
    "low_count", "ml_max", "ml_mean", "energy_total", "available_days",
    "event_total", "drillholes", "lithology_intervals", "blast_targets",
    "frame_cap_3d", "window_event_count", "mid_count", "n_holes", "n_intervals",
)


def _facts_text(facts: dict) -> str:
    """把派生量一并展开为字面数值, 避免 LLM 正确计算出的派生数字被误判为幻觉。"""
    blob = json.dumps(facts, ensure_ascii=False, default=str)
    v = facts.get("velocity") or {}
    if isinstance(v, dict):
        vp, vs, rho = v.get("vp_ms"), v.get("vs_ms"), v.get("rho_kgm3")
        if vp and vs and rho:
            mu = rho * vs * vs
            blob += f"\n派生量: mu={mu:.6g} Pa = {mu / 1e9:.6g} GPa"
        if v.get("Depth_km") and v.get("Vp_kms"):
            blob += (f"\n深度与速度: {v['Depth_km']} km, "
                     f"Vp={v['Vp_kms']} km/s, Vs={v.get('Vs_kms')} km/s")
    return blob


def _allowed_tokens(facts: dict) -> set[str]:
    """数值白名单只取结构化定量字段与事实键, 不把整段事件 ID/时间戳塞进白名单。"""
    allowed: set[str] = {str(i) for i in range(10)}
    numeric_tokens: set[str] = set()

    def _add(v):
        if isinstance(v, bool) or v is None:
            return
        if isinstance(v, (int, float)):
            numeric_tokens.add(str(v))
            numeric_tokens.add(f"{v:.6g}")
            if isinstance(v, int) or float(v).is_integer():
                numeric_tokens.add(str(int(v)))
        elif isinstance(v, str):
            allowed.update(re.findall(r"\d+(?:\.\d+)?", v))

    def _walk(obj):
        if isinstance(obj, dict):
            for k, val in obj.items():
                allowed.update(re.findall(r"\d+(?:\.\d+)?", str(k)))
                _add(val)
                _walk(val)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                _walk(item)
        else:
            # 兜底: 任意标量字面量中的数值也加入白名单, 但不递归扫描长文本段落
            if isinstance(obj, (int, float)):
                _add(obj)
            elif isinstance(obj, str) and len(obj) <= 64:
                allowed.update(re.findall(r"\d+(?:\.\d+)?", obj))

    # 只遍历结构化定量字段与小型嵌套字典, 排除长文本与完整事件清单
    core = {k: v for k, v in facts.items()
            if k not in ("events", "top_events", "report_zh_excerpt", "capabilities",
                         "sources", "note", "hourly")}
    _walk(core)
    _walk({k: facts[k] for k in _QUANT_KEYS if k in facts})
    # 报告正文/重点事件中的已核验定量值也纳入白名单, 避免误杀对事实的正确引用
    for key in ("report_zh_excerpt", "top_events", "capabilities", "note"):
        section = facts.get(key)
        if isinstance(section, str):
            allowed.update(re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", section))
        else:
            _walk(section)
    for k in ("hourly",):
        if isinstance(facts.get(k), list):
            for row in facts[k]:
                if isinstance(row, dict) and isinstance(row.get("count"), (int, float)):
                    _add(row["count"])
    # 小时与时分秒 (00..23 / 00..59) 属时间格式, 不视为编造数值
    allowed |= {str(i) for i in range(24)} | {f"{i:02d}" for i in range(60)}
    # 状态码/协议口径 (403 门控拒绝) 属平台规则, 由能力描述提供
    for key in ("capabilities", "rule"):
        section = facts.get(key)
        if isinstance(section, dict):
            allowed.update(re.findall(r"\d+(?:\.\d+)?", json.dumps(section, default=str)))
    # 允许同一数值的整数/小数/紧凑写法 (含 120.0 与 120)
    expanded = set(allowed)
    for tok in numeric_tokens:
        expanded.add(tok)
        try:
            v = float(tok)
            if abs(v) >= 1000:
                expanded.add(f"{v:.4g}")
            if v.is_integer():
                expanded.add(str(int(v)))
                expanded.add(f"{int(v)}.0")
        except ValueError:
            pass
    # 白名单中的全部十进制数及其绝对值/整数形式均视为已核验事实
    for tok in list(expanded):
        try:
            v = float(tok)
            expanded.add(f"{abs(v):.6g}")
            if abs(v) >= 1000:
                expanded.add(f"{abs(v):.4g}")
            if v.is_integer():
                expanded.add(str(int(v)))
                expanded.add(f"{int(v)}.0")
        except ValueError:
            pass
    return expanded


def _verify_grounded(text: str, facts: dict) -> tuple[bool, str]:
    """数值 + 等级 + 日期一致性门; 已核验事实之外的新数字或伪造等级一律拒绝。"""
    if not text or len(text.strip()) < 8:
        return False, "empty"
    allowed = _allowed_tokens(facts)
    bad = [t for t in re.findall(r"\d+(?:\.\d+)?", text)
           if t not in allowed and t.lstrip("0") not in allowed]
    if bad:
        return False, f"ungrounded numbers: {sorted(set(bad))[:5]}"

    # 等级门: 回答中出现的等级词不得超出事实给出的等级集合
    fact_levels = set(re.findall(r"\b(HIGH|MEDIUM|LOW|UNKNOWN)\b", json.dumps(facts, default=str)))
    if fact_levels:
        reply_levels = set(re.findall(r"\b(HIGH|MEDIUM|LOW|UNKNOWN)\b", text))
        extra = reply_levels - fact_levels
        if extra:
            return False, f"ungrounded level tokens: {sorted(extra)}"

    # 日期门: 回答中自然日必须存在于事实, 避免 LLM 虚构日期
    fact_dates = set(re.findall(r"20\d{2}-\d{2}-\d{2}", json.dumps(facts, default=str)))
    if fact_dates:
        reply_dates = set(re.findall(r"20\d{2}-\d{2}-\d{2}", text))
        if reply_dates - fact_dates:
            return False, f"ungrounded dates: {sorted(reply_dates - fact_dates)}"
    return True, "grounded-no-new-numbers"


@C.ttl_cache(180.0)
def _reason_cached(question: str, facts_json: str, kind: str) -> dict:
    return _reason_uncached(question, json.loads(facts_json), kind)


def reason(question: str, facts: dict, kind: str = "general") -> dict:
    """在已核验只读事实范围内让 DeepSeek 组织自然语言研判/讲解; 失败或越界则确定性降级。"""
    try:
        key = json.dumps(facts, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return _reason_uncached(question, facts, kind)
    return _reason_cached(question[:300], key, kind)


def _reason_uncached(question: str, facts: dict, kind: str = "general") -> dict:
    """实际调用 DeepSeek 并执行数值/等级/日期一致性门。"""
    try:
        from openai import OpenAI
        base = os.getenv("DEEPSEEK_BASE_URL")
        key = os.getenv("DEEPSEEK_API_KEY")
        model = os.getenv("DEEPSEEK_MODEL", "")
        if not (base and key and model):
            return {"text": "", "engine": "LLM_UNAVAILABLE", "verifier": "missing config"}
        cli = OpenAI(base_url=base, api_key=key, timeout=20.0)
        user = (
            f"【已核验事实（唯一可用数值与等级来源）】\n{_facts_text(facts)}\n\n"
            f"【用户问题】{question}\n\n"
            f"请基于以上事实，针对「{kind}」给出专业中文讲解与研判要点，不新增事实与数字；"
            "尽量引用已有时间与坐标区间，不要自行做减法、求和或四舍五入产生新数字。"
        )
        r = cli.chat.completions.create(
            model=model, temperature=0.2, max_tokens=900,
            messages=[{"role": "system", "content": SYS_ZH},
                      {"role": "user", "content": user}])
        text = (r.choices[0].message.content or "").strip()
        ok, msg = _verify_grounded(text, facts)
        if not ok:
            return {"text": "", "engine": "VERIFIER_REJECTED", "verifier": msg}
        return {"text": text, "engine": model, "verifier": msg}
    except Exception as e:
        return {"text": "", "engine": "LLM_UNAVAILABLE", "verifier": f"{type(e).__name__}"}
