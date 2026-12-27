"""store/seed_fts5.py: import geology/case docs into rag_docs (mine_id required)."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

def seed(db_path: str | Path, docs: list[dict]) -> int:
    con = sqlite3.connect(str(db_path))
    try:
        now = datetime.now(timezone.utc).isoformat()
        n = 0
        for d in docs:
            assert d.get("mine_id"), "mine_id required (ARCH §9 DBRules)"
            con.execute(
                "INSERT OR REPLACE INTO rag_docs(doc_id,mine_id,doc_type,lithology,title,body,source_ref,created_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (d["doc_id"], d["mine_id"], d.get("doc_type"), d.get("lithology"),
                 d.get("title"), d.get("body"), d.get("source_ref"), d.get("created_at", now)))
            n += 1
        con.commit()
        return n
    finally:
        con.close()

def docs_from_geology(geology_path: str | Path, mine_id: str = "pyhasalmi") -> list[dict]:
    g = json.loads(Path(geology_path).read_text(encoding="utf-8"))
    return [{"doc_id": f"{mine_id}-geology-summary", "mine_id": mine_id, "doc_type": "geology",
             "lithology": None, "title": "Pyhasalmi 1D velocity + boreholes",
             "body": json.dumps(g, ensure_ascii=False)[:8000],
             "source_ref": "data/processed/pyhasalmi_geology.json"}]


def docs_p0_minimal(mine_id: str = "pyhasalmi") -> list[dict]:
    """P0 minimal 6-doc skeleton (中英双语) so D06 covers hit + miss paths (ARCH §3.5, §7.4)."""
    return [
        {"doc_id": f"{mine_id}-geology-velocity", "mine_id": mine_id, "doc_type": "geology",
         "lithology": None, "title": "Pyhasalmi uniform half-space Vp5.5 Vs3.5 均匀半空间速度模型",
         "body": ("1D velocity model Depth -0.16 to 3.0 km, Vp 5.5 km/s, Vs 3.5 km/s, mu=rho*Vs^2. "
                  "一维速度模型: 深度 -0.16~3.0km, 纵波 5.5km/s, 横波 3.5km/s (速度模型), mu=rho*Vs^2."),
         "source_ref": "GDF_Pyhasalmi_mine_velocity_model"},
        {"doc_id": f"{mine_id}-support-felsic", "mine_id": mine_id, "doc_type": "support",
         "lithology": "felsic_host", "title": "Felsic host support pattern 长英质围岩支护",
         "body": ("Felsic gneiss UCS 150-190MPa, bolt-mesh pattern, high stress zone watch. "
                  "长英质片麻岩(花岗质) UCS 150-190MPa, 锚网支护, 高应力区(应力集中)重点监测."),
         "source_ref": "lab_db_pyhasalmi.json"},
        {"doc_id": f"{mine_id}-case-blast", "mine_id": mine_id, "doc_type": "case",
         "lithology": None, "title": "Blast vs natural discriminator 爆破与天然微震判别",
         "body": ("908 blasts catalog, daytime clustering, Es/Ep low for blasts vs natural shear. "
                  "908 个爆破目录, 白天聚集, 爆破 Es/Ep 偏低, 天然事件以剪切为主(爆破判别)."),
         "source_ref": "PYHASALMI_blasts_catalog"},
        {"doc_id": f"{mine_id}-case-macroevent", "mine_id": mine_id, "doc_type": "case",
         "lithology": None, "title": "73 macroevents correspondence 大事件对应目录",
         "body": ("73 macroevents with correspondence catalog for large-event review. "
                  "73 个大事件及对应目录, 用于大事件复核."),
         "source_ref": "PYHASALMI_macroevent_catalog"},
        {"doc_id": f"{mine_id}-note-t-rate", "mine_id": mine_id, "doc_type": "note",
         "lithology": None, "title": "T-RATE watch note 事件率趋势监测",
         "body": ("Event rate lambda=N/dt plus energy per day, cheapest precursor, relative change only. "
                  "事件率 lambda=N/dt 与日能量(能量释放), 最便宜的前兆, 只看相对变化(趋势)."),
         "source_ref": "ARCH §6.2 T bucket"},
        {"doc_id": f"{mine_id}-geology-lithology", "mine_id": mine_id, "doc_type": "geology",
         "lithology": "felsic_host", "title": "Lithology UCS 岩性与强度",
         "body": ("Felsic host UCS 150-190MPa, mafic 125-165MPa, metased gneiss 100-142MPa, "
                  "sulphide ore 85-135MPa. 岩性(花岗质/镁铁质/变沉积片麻岩/硫化物矿体) UCS 区间, 试件级对照禁直套事件."),
         "source_ref": "lab_db_pyhasalmi.json"},
    ]
