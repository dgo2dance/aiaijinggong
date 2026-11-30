"""共享日K磁盘缓存（主升浪 / 妖股 两个扫描器共用）

一次 prefetch 拉全市场日K → 落一个 pickle，同一次 CI 运行里的后续扫描直接读，
避免把同一批行情重复请求两遍。

路径：{KLINE_CACHE_DIR|<repo>/cache/kline}/kline_{days}.pkl
内容：{code: DataFrame}（date/open/high/low/close/volume/pct_chg/amount）

任何读写失败都静默降级（返回 None / 不写），调用方回源网络即可，绝不阻塞扫描。
"""

from __future__ import annotations

import os
import pickle
import threading
from pathlib import Path
from typing import Optional

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]


def cache_dir() -> Path:
    d = os.environ.get("KLINE_CACHE_DIR") or str(REPO_ROOT / "cache" / "kline")
    return Path(d)


def path(days: int) -> Path:
    return cache_dir() / f"kline_{int(days)}.pkl"


_lock = threading.Lock()
_mem: dict[int, Optional[dict]] = {}   # days -> {code: df} 或 None（已尝试但无文件）


def _load(days: int) -> dict:
    """读盘（带进程内记忆，只读一次）"""
    if days in _mem:
        return _mem[days] or {}
    with _lock:
        if days in _mem:
            return _mem[days] or {}
        store: dict = {}
        p = path(days)
        try:
            if p.exists():
                with open(p, "rb") as f:
                    raw = pickle.load(f)
                if isinstance(raw, dict):
                    store = {str(k): v for k, v in raw.items() if isinstance(v, pd.DataFrame)}
        except Exception as e:  # noqa: BLE001
            print(f"[KLineCache] 读缓存失败 {p}: {e}")
        _mem[days] = store
        return store


def get(code: str, days: int) -> Optional[pd.DataFrame]:
    """命中返回 `days` 根（不含更新则回源网络）；始终返回副本，避免调用方改脏缓存"""
    try:
        df = _load(int(days)).get(str(code))
        if df is None or df.empty:
            return None
        out = df.tail(int(days))
        return out.copy() if len(out) < len(df) else out
    except Exception:  # noqa: BLE001
        return None


def put_many(store: dict, days: int) -> bool:
    """合并写盘：已有缓存 + 本次增量，整体覆盖落一个 pickle"""
    if not store:
        return False
    try:
        p = path(days)
        p.parent.mkdir(parents=True, exist_ok=True)
        merged = dict(_load(int(days)))
        merged.update({str(k): v for k, v in store.items() if isinstance(v, pd.DataFrame)})
        tmp = p.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            pickle.dump(merged, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, p)
        _mem[int(days)] = merged
        print(f"[KLineCache] 已写入 {p} · {len(merged)} 只")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[KLineCache] 写缓存失败: {e}")
        return False


def stats(days: int) -> dict:
    store = _load(int(days))
    return {"path": str(path(days)), "count": len(store)}
