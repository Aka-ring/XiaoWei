"""K3 drafts: LLM草案三槽 K3-REPORT/K3-DRONE/K3-3D (ARCH §4.3 P1).

复用 K2 provider.generate 降级语义: 失败回中文降级模板, 不进 dispatch.
FACT 0.0 / HYP 0.7, 全写 llm_traces.
"""
from __future__ import annotations
from kernel2_diag.provider import generate, FACT_TEMP, HYP_TEMP, LLM_UNAVAILABLE


def _one(slot: str, prompt: str, temp: float, model: str,
         prompt_version: str, input_refs: str = "") -> dict:
    texts = generate(slot, prompt, temp=temp, n=1)
    text = texts[0] if texts else ""
    downgraded = LLM_UNAVAILABLE in text
    return {"slot": slot, "prompt_version": prompt_version, "model": model,
            "temp": temp, "input_refs": (input_refs or prompt)[:300],
            "output_text": text, "downgraded": downgraded}


def draft_report(ctx, model: str = "mock") -> dict:
    m = ctx.mech if hasattr(ctx, "mech") else ctx.get("mech", {})
    t = ctx.trend if hasattr(ctx, "trend") else ctx.get("trend", {})
    g = ctx.geo if hasattr(ctx, "geo") else ctx.get("geo", {})
    eid = ctx.event_id if hasattr(ctx, "event_id") else ctx.get("event_id", "")
    lvl = ctx.level if hasattr(ctx, "level") else ctx.get("level", "")
    sup = [s.get("doc_id") for s in g.get("supporting", [])] if isinstance(g, dict) else []
    con = [c.get("doc_id") for c in g.get("contradicting", [])] if isinstance(g, dict) else []
    prompt = (f"K3-REPORT event={eid} level={lvl} s={m.get('s')}({m.get('s_flag')}) "
              f"e={m.get('e')} Isd={m.get('Isd')}({m.get('Isd_flag')}) "
              f"SIGA={m.get('SIGA')} T-B={t.get('T-B')} T-EI={t.get('T-EI')} "
              f"supporting={sup} contradicting={con}")
    return _one("K3-REPORT", prompt, FACT_TEMP, model, "k3-report-v1")


def draft_drone(ctx, xyz: list | None = None, model: str = "mock") -> dict:
    eid = ctx.event_id if hasattr(ctx, "event_id") else ctx.get("event_id", "")
    lvl = ctx.level if hasattr(ctx, "level") else ctx.get("level", "")
    prompt = (f"K3-DRONE event={eid} level={lvl} xyz={xyz} "
              f"mech={ctx.mech if hasattr(ctx, 'mech') else ctx.get('mech', {})}")
    return _one("K3-DRONE", prompt, HYP_TEMP, model, "k3-drone-v1")


def draft_3d(window_id: str, summary: dict, topk: list, model: str = "mock") -> dict:
    prompt = (f"K3-3D window={window_id} N={summary.get('N')} T-B={summary.get('T-B')} "
              f"T-EI={summary.get('T-EI')} topk={topk[:5]}")
    return _one("K3-3D", prompt, HYP_TEMP, model, "k3-3d-v1")
