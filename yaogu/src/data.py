"""妖股捕获（每日扫描）—— 数据层

复用 zhushenglang/src/data_source.py 的行情与股票池（三级 fallback），
并优先读 `common/kline_store` 共享缓存（由 `python3 -m common.prefetch` 预取）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from common import kline_store  # noqa: E402

# 首板状态机对样本长度的最低要求（源脚本硬编码）
MIN_BARS = 90
# 取数根数：状态机首板搜索窗 = 最后 60 根 + 首板回看 60 日低点 → 200 根与原 1 年等价
DEFAULT_DAYS = 200


def _load_data_source():
    """按文件路径加载 zhushenglang/src/data_source.py（不占用 `src` 模块名）"""
    p = REPO_ROOT / "zhushenglang" / "src" / "data_source.py"
    spec = importlib.util.spec_from_file_location("zsl_data_source", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ds = None


def data_source():
    global _ds
    if _ds is None:
        _ds = _load_data_source()
    return _ds


def load_universe(pool: str = "sina", limit: int = 0,
                  exclude_bj: bool = True) -> pd.DataFrame:
    """股票池：code / name / price / float_mktcap_yi（名称与市值给清单用）"""
    df = data_source().load_stock_pool(pool)
    if df is None or df.empty:
        return pd.DataFrame(columns=["code", "name", "float_mktcap_yi"])
    out = df.copy()
    out["code"] = out["code"].astype(str).str.zfill(6)
    if exclude_bj:
        out = out[~out["code"].str.startswith(("4", "8", "92"))]
    if "float_mktcap_wan" in out.columns:
        out["float_mktcap_yi"] = (pd.to_numeric(out["float_mktcap_wan"], errors="coerce") / 1e4).round(2)
    elif "float_mktcap_yi" not in out.columns:
        out["float_mktcap_yi"] = None
    if "name" not in out.columns:
        out["name"] = ""
    out = out[["code", "name", "float_mktcap_yi"]].drop_duplicates("code")
    if limit:
        out = out.head(limit)
    return out.reset_index(drop=True)


def get_kline(code: str, days: int = DEFAULT_DAYS) -> pd.DataFrame | None:
    """日K：共享缓存 → 新浪 → 腾讯 → akshare（data_source 已内置该顺序）"""
    try:
        return data_source().get_kline(code, days=days)
    except Exception as e:  # noqa: BLE001
        print(f"[ERR] {code} 取数失败: {e}")
        return None


def cache_info(days: int = DEFAULT_DAYS) -> dict:
    return kline_store.stats(days)
