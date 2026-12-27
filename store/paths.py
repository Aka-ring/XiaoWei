"""Paths + config resolution (ARCH V2.7: 修相对路径硬编码缺陷).

旧实现散落 `open("config/thresholds/pyhasalmi-v1.yaml")` 与
`join(process.cwd(), "..")` —— 换工作目录即崩 (容器 / systemd / IDE 全会踩).

本模块统一以仓库根为锚点解析所有相对路径, 并支持环境变量覆盖.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def repo_root() -> Path:
    """仓库根目录 (store/ 的上一级)."""
    return ROOT


def resolve(path_like: str | Path) -> Path:
    """相对路径按仓库根解析, 绝对路径原样返回."""
    p = Path(path_like)
    return p if p.is_absolute() else (ROOT / p)


def db_path(env_key: str, default: str) -> Path:
    """按环境变量取库路径, 相对路径按仓库根解析."""
    v = os.getenv(env_key, default)
    return resolve(v)


def threshold_file(profile: str = "pyhasalmi-v1") -> Path:
    """阈值配置文件路径 (按 profile 隔离, 不跨矿)."""
    v = os.getenv("THRESHOLD_FILE")
    if v:
        return resolve(v)
    return ROOT / "config" / "thresholds" / f"{profile}.yaml"


def profile_file(profile: str = "pyhasalmi-v1") -> Path:
    v = os.getenv("PROFILE_FILE")
    if v:
        return resolve(v)
    return ROOT / "config" / "profiles" / f"{profile}.yaml"


def processed_file(name: str) -> Path:
    """data/processed/ 下的产物路径."""
    v = os.getenv(f"PROCESSED_{name.upper()}")
    if v:
        return resolve(v)
    return ROOT / "data" / "processed" / name


def load_rule(profile: str = "pyhasalmi-v1") -> dict:
    """读阈值 yaml. 返回 dict (读不到返回空 dict, 绝不抛裸异常)."""
    import yaml
    p = threshold_file(profile)
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def mine_id_of(rule: dict | None = None, default: str = "pyhasalmi") -> str:
    """从规则文件取 mine_id, 缺省单矿."""
    if rule:
        v = rule.get("mine_id")
        if v:
            return str(v)
    return os.getenv("MINE_ID", default)
