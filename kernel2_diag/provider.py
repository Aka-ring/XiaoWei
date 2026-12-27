"""K2 provider abstraction: mock / deepseek / openai_compat (ARCH §7.1)."""
from __future__ import annotations
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

FACT_TEMP = 0.0  # D04 fact slot low temp
HYP_TEMP = 0.7   # D06 hypothesis fan-out temp

LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
MAX_TOKENS = 2400  # 四段完整输出(观察/依据/解释/不确定性)留足余量, 避免末尾截断


def _truncate_clean(text: str, limit: int = 600) -> str:
    """按句子边界截断到 limit 字内, 不出现半截词或省略号."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    # 优先在句号/分号/换行处收尾, 避免切断最后一个词
    for sep in ("。", "；", "\n"):
        pos = head.rfind(sep)
        if pos >= int(limit * 0.55):
            return head[:pos + 1]
    return head.rstrip()

SYS_ZH = (
    "你是矿震/岩爆机理研究员，服务于确定性符号解算内核之后的受约束解释槽。"
    "只用简体中文回答，严格按四段输出：1.观察 2.依据 3.解释 4.不确定性。"
    "四段都必须完整收尾，不得在句子中途截断；「2.依据」须写全每条公式与文献来源，"
    "「3.解释」不少于300字，须结合岩石力学与微震物理机制展开："
    "静载水平 s=σ_static/σ_c 表示支架弦绷紧程度，动扰强度 e=E/VA（J/m³）或 PPV/PPV_c "
    "表示本次扰动强弱，I_sd=s·(1+e/e0) 表示动静叠加后的临界推进趋势；"
    "σ_a=μE/M0 为视应力、V_A=M0²/(2μE) 为表观体积；"
    "引用理论来源时可用 Li 2017/李夕兵等 2019、Gong-Li 2018、"
    "Wyss-Brune 1968、Brune 1970、Mendecki 1999、van Aswegen-Butler 1993。"
    "禁止输出 level/等级颜色，禁止选公式/改阈值，禁止编造或引入不在 SolutionTable 中的任何新数字，"
    "禁止补缺值；对 OK_ASSUMED/UNCALIBRATED 参数必须说明其标定缺口与不确定性来源。"
)


def _call_once(cli, model: str, temp: float, prompt: str) -> str:
    r = cli.chat.completions.create(
        model=model, temperature=temp, max_tokens=MAX_TOKENS,
        messages=[{"role": "system", "content": SYS_ZH},
                  {"role": "user", "content": f"{prompt}\n请用简体中文回答, 只输出四段中文, 不要英文。"}])
    return r.choices[0].message.content or ""


def generate(slot: str, prompt: str, temp: float = 0.0, n: int = 1,
             retries: int = 1) -> list[str]:
    provider = os.getenv("LLM_PROVIDER", "mock")
    if provider == "mock":
        # deterministic echo template, no real LLM: keeps P0 offline-runnable
        return [f"[{slot} mock t={temp}] 观察->依据->解释->不确定性 :: {prompt[:160]}"] * n
    # deepseek / openai_compat: lazy import openai, never called in P0 tests
    try:
        from openai import OpenAI
        base = os.getenv("DEEPSEEK_BASE_URL" if provider == "deepseek" else "OPENAI_BASE_URL")
        key = os.getenv("DEEPSEEK_API_KEY" if provider == "deepseek" else "OPENAI_API_KEY")
        model = os.getenv("DEEPSEEK_MODEL" if provider == "deepseek" else "OPENAI_MODEL", "")
        cli = OpenAI(base_url=base, api_key=key,
                     timeout=float(os.getenv("LLM_TIMEOUT_S", "25")),
                     max_retries=0)
        outs = []
        for _ in range(n):
            text: str | None = None
            failed = False
            for _attempt in range(retries + 1):
                try:
                    text = _call_once(cli, model, temp, prompt)
                    failed = False
                    break
                except Exception:
                    failed = True
                    text = None
            if text is not None and not failed:
                outs.append(_truncate_clean(text))
            else:
                outs.append(
                    f"[{slot} {LLM_UNAVAILABLE}] 观察: 解算表数值见 observation; "
                    f"依据: 见 basis; 解释: 模型调用失败已降级, 不做解释; "
                    f"不确定性: 远端模型不可用, 已按离线降级处理, 仅数值与依据有效 :: {prompt[:120]}")
        return outs
    except Exception:
        return [f"[{slot} {LLM_UNAVAILABLE}] 模型不可用已降级, 仅数值与依据有效 :: {prompt[:120]}"]
