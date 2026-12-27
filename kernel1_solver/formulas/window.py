"""K1 formulas: window T-* (ARCH §6.2 frozen, P0: T-B + T-EI only)."""
from __future__ import annotations
import math
from kernel1_solver.schemas import Cell


def _gate(n: int, span_days: float) -> str | None:
    if n < 50:
        return "N_lt_50"
    if span_days < 7:
        return "span_lt_7d"
    return None


def t_b(mags: list[float], mc: float, span_days: float) -> Cell:
    use = [m for m in mags if m >= mc]
    n = len(use)
    g = _gate(n, span_days)
    if g:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-B",
                    formula_id="T-B", reason=g)
    mmean = sum(use) / n
    if mmean <= mc:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-B",
                    formula_id="T-B", reason="bad_Mc")
    b = math.log10(math.e) / (mmean - mc)
    return Cell(value=b, unit="-", quality_flag="OK_ASSUMED",
                method=f"b=log10(e)/(Mmean-Mc) N={n} sigma_b={b / math.sqrt(n):.4f}",
                assumption="MAXC Mc P0 placeholder", formula_id="T-B")


def t_ei(pairs: list[tuple[float, float]], span_days: float) -> Cell:
    n = len(pairs)
    g = _gate(n, span_days)
    if g:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-EI",
                    formula_id="T-EI", reason=g)
    if n < 30:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-EI",
                    formula_id="T-EI", reason="pairs_lt_30")
    import math as _m
    xs = [_m.log10(m0) for m0, e in pairs if m0 > 0 and e > 0]
    ys = [_m.log10(e) for m0, e in pairs if m0 > 0 and e > 0]
    if len(xs) < 30:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-EI",
                    formula_id="T-EI", reason="pairs_lt_30")
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return Cell(value=None, unit="-", quality_flag="UNAVAILABLE", method="T-EI",
                    formula_id="T-EI", reason="degenerate_M0")
    d = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    c = my - d * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (c + d * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
    log_ei = [y - (c + d * x) for x, y in zip(xs, ys)]
    log_ei.sort()
    med = log_ei[len(log_ei) // 2]
    if r2 < 0.7:
        return Cell(value=med, unit="-", quality_flag="UNCALIBRATED", method=f"T-EI R2={r2:.3f}",
                    assumption="R2<0.7", formula_id="T-EI", reason="R2_lt_0.7")
    return Cell(value=med, unit="-", quality_flag="OK_ASSUMED",
                method=f"T-EI logEI_median R2={r2:.3f} N={len(xs)}",
                assumption="window-fitted c,d", formula_id="T-EI")


def t_ben(times_e: list[tuple[str | float, float]], span_days: float) -> Cell:
    """T-BEN Benioff 累积 S(t)=Σ√Ei (只画曲线+斜率, 不拟合 tf, 矿尺度外推已删).

    输入: [(time_iso_or_epoch, E_J)] 按时间排序; 缺 E>30% -> UNAVAILABLE.
    输出 value 为累计序列末值 sqrt(J), method 带首末斜率代理.
    """
    n = len(times_e)
    g = _gate(n, span_days)
    if g:
        return Cell(value=None, unit="√J", quality_flag="UNAVAILABLE", method="T-BEN",
                    formula_id="T-BEN", reason=g)
    import math as _m
    vals = []
    missing = 0
    for _, e in times_e:
        try:
            f = float(e)
            if f > 0 and _m.isfinite(f):
                vals.append(_m.sqrt(f))
            else:
                missing += 1
        except Exception:
            missing += 1
    if n and missing / n > 0.3:
        return Cell(value=None, unit="√J", quality_flag="UNAVAILABLE", method="T-BEN",
                    formula_id="T-BEN", reason="missing_E_gt_30pct")
    if len(vals) < 50:
        return Cell(value=None, unit="√J", quality_flag="UNAVAILABLE", method="T-BEN",
                    formula_id="T-BEN", reason="N_lt_50")
    acc, s = 0.0, []
    for v in vals:
        acc += v
        s.append(acc)
    # 斜率代理: 后半均值斜率 / 前半均值斜率
    try:
        h = len(s) // 2
        r1 = (s[h] - s[0]) / max(1, h)
        r2 = (s[-1] - s[h]) / max(1, len(s) - h - 1) if len(s) - h - 1 > 0 else r1
        slope_ratio = (r2 / r1) if r1 else None
    except Exception:
        slope_ratio = None
    return Cell(value=s[-1], unit="√J", quality_flag="OK_ASSUMED",
                method=f"T-BEN S(t)=sum sqrt(Ei) N={len(vals)} slope_ratio={slope_ratio}",
                assumption="cumulative only, no tf extrapolation", formula_id="T-BEN")


def t_rate(n: int, e_sum: float, span_days: float, volume_m3: float | None = None) -> Cell:
    """T-RATE 事件率 λ=N/Δt + ΣE/Δt + 网格密度 (工程通用, 只做相对变化).

    输入聚合值; 窗口门限 N>=50 & span>=7d, 否则整项 UNAVAILABLE.
    value 为 λ (/day), method 带能量率与体密度.
    """
    g = _gate(int(n), float(span_days))
    if g:
        return Cell(value=None, unit="/day", quality_flag="UNAVAILABLE", method="T-RATE",
                    formula_id="T-RATE", reason=g)
    try:
        lam = float(n) / float(span_days)
        e_rate = float(e_sum) / float(span_days)
    except Exception:
        return Cell(value=None, unit="/day", quality_flag="UNAVAILABLE", method="T-RATE",
                    formula_id="T-RATE", reason="bad_window")
    dens = None
    try:
        dens = float(n) / float(volume_m3) if volume_m3 else None
    except Exception:
        dens = None
    return Cell(value=lam, unit="/day", quality_flag="OK_ASSUMED",
                method=f"T-RATE lam=N/dt E_rate={e_rate:.3g}J/day dens={dens}",
                assumption="relative change only", formula_id="T-RATE")
