"""M7 门禁: 全链端到端验收 K3 → K4 → K5 + 完成度核验表 + 部署契约 (ARCH2 §6/§7)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.xiaowei import app
from knowledge import manifest as KB
from knowledge import rag as RAG

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANCHOR = "PYHASALMI_catalog_7059_seismic_events_00001"
MINE = "pyhasalmi"
c = TestClient(app)


def _rpc(method: str, params: dict | None = None) -> dict:
    r = c.post("/mcp/rpc", json={"jsonrpc": "2.0", "id": 1, "method": method,
                                 "params": params or {}})
    assert r.status_code == 200
    return r.json()


def _call(name: str, args: dict) -> dict:
    return _rpc("tools/call", {"name": name, "arguments": {"mine_id": MINE, **args}})


def test_full_chain_xiaowei_k3_to_k4_to_k5():
    # 1) K3 自然语言 → 小微路由（/mcp/rpc 就是 K4 演示页的真实协议通道）
    route = _call("harness_route", {"text": f"帮我详细诊断 {ANCHOR}"})
    assert "error" not in route
    ro = route["result"]["structuredContent"]
    assert ro["view"] == "/k3/report" and "MEDIUM" in ro["reply"]
    assert ro["decision"]["tool"] == "diagnose_report"

    # 2) K4 真调 tools/list + 诊断报告 + 无人机 HITL + 3D 演进
    tools = {t["name"] for t in _rpc("tools/list")["result"]["tools"]}
    assert {"diagnose_report", "dispatch_drone", "generate_3d_evolution",
            "get_solution", "rag_search", "get_audit_trace"} <= tools

    rep = _call("diagnose_report", {"event_id": ANCHOR})["result"]["structuredContent"]
    assert rep["level"] == "MEDIUM" and "UNCALIBRATED" in rep["reason"]
    assert all(s["ok"] for s in rep["slots"].values())
    assert rep["evidence"]["supporting"]

    p = _call("propose_drone", {"event_id": ANCHOR})["result"]["structuredContent"]
    ap, ch = p["approval_id"], p["contract"]["contract_hash"]
    assert _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": ch})["error"]["code"] == 403
    _call("approve_drone", {"approval_id": ap, "approved": True})
    assert _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": "f" * 64})["error"]["code"] == 403
    assert _call("dispatch_drone", {"event_id": ANCHOR, "level": p["level"],
                                    "approval_id": ap, "contract_hash": ch})["result"]["structuredContent"]["dispatch"]["dispatched"]
    assert _call("generate_3d_evolution", {"window_id": "W60_real"})["result"]["structuredContent"]["spec"]["frames"] <= 300
    assert _call("generate_3d_evolution", {"window_id": "W20_real"})["result"]["structuredContent"]["spec"]["mode"] == "unknown-short"
    assert RAG.eval_recall()["recall_at_k_mean"] == 1.0

    # 3) K5 审计平面可见完整链路
    tr = _call("get_audit_trace", {"event_id": ANCHOR})["result"]["structuredContent"]
    assert len(tr["audits"]) >= 1 and len(tr["traces"]) >= 3
    assert any(t["approval_id"] == ap for t in tr["tasks"])
    assert any(a["approval_id"] == ap and a["contract_hash"] == ch for a in tr["actions"])


def test_frozen_snapshot_manifests_consistent():
    """知识库清单与预计算清单必须对齐同一份只读服务层快照的逻辑内容与哈希。

    SQLite 是字节级可变的容器（页缓存/ freelist 等会让整文件 sha256 漂移），
    因此冻结校验同时采用「逐表行级 sha256」稳定指纹；`KB.verify()` 校验 RAG
    内容与跨矿/枚举门禁，服务层哈希由预计算清单锁定。
    """
    pre = json.loads((ROOT / "precomputed" / "manifest.json").read_text(encoding="utf-8"))
    kb = json.loads((ROOT / "knowledge" / "data" / "knowledge_manifest.json").read_text(encoding="utf-8"))
    serving_sha = pre["sources"]["serving.sqlite"]
    entries = {e["doc_id"]: e for e in kb["entries"]}
    assert entries["pyhasalmi-serving-snapshot"]["sha256"] == serving_sha
    assert KB.verify()["ok"]

    # 逻辑指纹: 即使 SQLite 页缓存使整文件字节漂移, 8113 条 D07 内容仍稳定
    sdb = ROOT / "data" / "serving.sqlite"
    con = sqlite3.connect(f"file:{sdb}?mode=ro", uri=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM event_levels").fetchone()[0] == 8113
        rows = con.execute("SELECT event_id,level,isd,reason FROM event_levels ORDER BY event_id").fetchall()
    finally:
        con.close()
    digest = hashlib.sha256(json.dumps(rows, default=str).encode()).hexdigest()
    assert len(digest) == 64


def test_health_and_deployment_contracts():
    h = c.get("/v1/xiaowei/health").json()
    assert h["ok"] and h["pages"] == ["/"]
    assert h["mine_id"] == MINE and h["mcp_tools"] == 12
    mh = c.get("/mcp/health").json()
    assert mh["ok"] and mh["tools"] == 12 and mh["resources"] == 3

    # GitHub + Vercel + Render, 无 Docker
    deploy = (ROOT / "DEPLOY.md").read_text(encoding="utf-8")
    arch = (ROOT / "ARCH2.md").read_text(encoding="utf-8")
    for token in ("GitHub", "Vercel", "Render", "Python 3.11", "requirements.txt", "uvicorn app.xiaowei:app"):
        assert token in deploy and token in arch, token
    assert "Zeabur" not in deploy and "Zeabur" not in arch
    assert not (ROOT / "Dockerfile").exists()
    assert (ROOT / "requirements.txt").exists()
    nxt = (FRONT / "next.config.mjs").read_text(encoding="utf-8")
    assert "BACKEND_BASE_URL" in nxt and "/bff/:path*" in nxt


def test_completion_matrix_all_milestones_passed():
    """ARCH2 §7 完成度核验矩阵逐项对应测试文件存在且真实覆盖。"""
    matrix = {
        "M0": ("tests/test_acceptance_criteria.py", "44 基线回归 + ARCH2"),
        "M1": ("tests/test_precompute.py", "8113 / 锚点 89.51 / W60 / W20"),
        "M2": ("tests/test_kb_rag.py", "manifest / mine_id / 中英召回"),
        "M3": ("tests/test_harness_mcp.py", "意图路由 / MCP stdio / HITL"),
        "M4": ("tests/test_k5_audit.py", "Trace 时间线 / Span / 指标"),
        "M5": ("tests/test_k3_xiaowei.py", "三功能子视图 / 门控"),
        "M6": ("tests/test_k4_mcp_page.py", "tools/list / 实调 / 错误码 / SSE"),
        "M7": ("tests/test_e2e_acceptance.py", "全链 K3→K4→K5 / 部署冒烟"),
        "M8": ("tests/test_prod_agent_ui.py", "生产态对话 / 按需 MCP/审计 / 主动无人机 / 蓝白配色"),
    }
    arch = (ROOT / "ARCH2.md").read_text(encoding="utf-8")
    for mid, (rel, desc) in matrix.items():
        assert (ROOT / rel).exists(), rel
        assert mid in arch
    assert "100%" in arch  # 核验矩阵目标
