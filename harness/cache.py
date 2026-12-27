"""进程内 TTL 缓存 + 文件指纹缓存 (P1 性能; 只读服务层, 不改确定性真值)."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()
_CACHE: dict[tuple, tuple[float, object]] = {}
_FILE_CACHE: dict[str, tuple[float, str, object]] = {}


def ttl_cache(seconds: float = 120.0):
    """按函数标识+参数哈希缓存不可变只读查询结果; 缓存键不含 audit_id。"""
    def deco(fn):
        key_prefix = f"{fn.__module__}.{fn.__qualname__}"

        def wrapper(*args, **kwargs):
            try:
                key = (key_prefix, json.dumps((args, kwargs), sort_keys=True, default=str)[:2000])
            except Exception:
                return fn(*args, **kwargs)
            now = time.monotonic()
            with _LOCK:
                hit = _CACHE.get(key)
                if hit and hit[0] > now:
                    return hit[1]
            val = fn(*args, **kwargs)
            with _LOCK:
                _CACHE[key] = (now + seconds, val)
                if len(_CACHE) > 512:
                    for k in [k for k, (exp, _) in _CACHE.items() if exp <= now][:256]:
                        _CACHE.pop(k, None)
            return val

        wrapper.__wrapped__ = fn
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco


def cached_file_check(path: Path | str, ttl: float = 20.0, compute=None):
    """按 (mtime_ns, size) 缓存文件指纹/清单校验结果, 避免每轮读全量快照。"""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return compute() if compute else None
    sig = f"{st.st_mtime_ns}:{st.st_size}"
    now = time.monotonic()
    with _LOCK:
        hit = _FILE_CACHE.get(str(p))
        if hit and hit[0] > now and hit[1] == sig:
            return hit[2]
    val = compute() if compute else hashlib.sha256(p.read_bytes()).hexdigest()
    with _LOCK:
        _FILE_CACHE[str(p)] = (now + ttl, sig, val)
    return val


def clear() -> None:
    with _LOCK:
        _CACHE.clear()
        _FILE_CACHE.clear()
