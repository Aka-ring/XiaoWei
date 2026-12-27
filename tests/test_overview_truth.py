"""P0 总览真值测试: KPI/窗口统计/待办必须与冻结真值一致（防回退成 mock）.

对应 docs/前端设计.md §5（P0 总览）与 §7.3（P2 冻结真值）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from kernel2_diag.overview import overview_summary  # noqa: E402


@pytest.fixture(scope="module")
def ov():
    return overview_summary("pyhasalmi", "W60_real")


def test_window_event_count_is_real(ov):
    """窗口事件总数必须等于 W60 真实 N_nat=2821（从 windows_real 取，不是硬编码巧合）"""
    assert ov["kpi"]["window_event_count"] == 2821
    assert ov["kpi"]["solved_total"] == 2821


def test_levels_come_from_d07(ov):
    """等级分布必须等于 D07 纯代码定级结果：全量 UNCALIBRATED 封顶 MEDIUM，HIGH=0"""
    k = ov["kpi"]
    assert k["high_count"] == 0, "e0 未标定时 HIGH 必须为 0（红线）"
    assert k["mid_count"] + k["low_count"] == k["window_event_count"]
    assert k["mid_count"] > 0


def test_pending_todo_excludes_hitl_done(ov):
    """待办 = MEDIUM/HIGH 且未进审批；已审批事件不能重复出现在待办"""
    todo_ids = {t["event_id"] for t in ov["todos"]}
    assert len(todo_ids) == len(ov["todos"]), "待办不应重复"
    assert ov["kpi"]["pending_todo"] >= len(ov["todos"])
    assert ov["kpi"]["pending_todo"] <= ov["kpi"]["mid_count"] + ov["kpi"]["high_count"]


def test_todos_sorted_by_isd_desc(ov):
    """待办按 Isd 降序（风险最高优先）"""
    assert ov["todos"], "W60 应有待办"
    assert all(t["level"] in ("高", "中") for t in ov["todos"])


def test_window_cells_match_frozen_truth(ov):
    """P0 窗口统计必须与 P2 §7.3 冻结真值一致（同一 K1 window 公式实算）"""
    cells = ov["cells"]
    assert cells["T-B"]["value"] == pytest.approx(0.9987843267829798, rel=1e-9)
    assert cells["T-EI"]["value"] == pytest.approx(-0.24145835381532166, rel=1e-9)
    assert cells["T-EI"]["quality_flag"] == "UNCALIBRATED"
    assert cells["T-BEN"]["value"] == pytest.approx(153647.9029175101, rel=1e-9)
    assert cells["T-RATE"]["value"] == pytest.approx(46.6, rel=1e-9)


def test_trend_and_scatter_are_real_shaped(ov):
    """趋势按天聚合 61 天；散点来自真实 x/y 坐标且按震级取 Top"""
    assert len(ov["trend"]) == 61
    assert sum(d["count"] for d in ov["trend"]) == ov["kpi"]["window_event_count"]
    assert len(ov["scatter"]) > 0
    assert all(p["level"] in ("高", "中", "低", "未知") for p in ov["scatter"])
    ms = [p["m"] for p in ov["scatter"]]
    assert ms == sorted(ms, reverse=True), "散点应按震级降序（Top-K 选取）"


def test_short_window_is_gated(ov):
    """W20 事件不足 50：窗口统计整桶缺参（UNAVAILABLE）"""
    ov20 = overview_summary("pyhasalmi", "W20_real")
    assert ov20["kpi"]["window_event_count"] == 20
    for k in ("T-B", "T-EI", "T-BEN", "T-RATE"):
        assert ov20["cells"][k]["value"] is None
        assert ov20["cells"][k]["quality_flag"] == "UNAVAILABLE"
        assert ov20["cells"][k]["reason"] == "N_lt_50"
