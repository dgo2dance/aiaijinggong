#!/usr/bin/env python3
"""全市场日K预取 → 共享磁盘缓存（主升浪 / 妖股 两个扫描器共用）

一次拉取、两次消费，避免同一次 CI 里把同一批行情请求两遍。

用法（仓库根目录）：
    python3 -m common.prefetch --days 200 --workers 16 [--pool sina] [--limit 0]

产物：{KLINE_CACHE_DIR|<repo>/cache/kline}/kline_{days}.pkl
下游：`common.kline_store.get(code, days)`，或 `zhushenglang/src/data_source.get_kline()`
      （后者已内置「先读缓存、未命中回源网络」的逻辑）。
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from common import kline_store  # noqa: E402


def _load_data_source():
    """按文件路径加载 zhushenglang/src/data_source.py（不占用 `src` 模块名）"""
    p = REPO_ROOT / "zhushenglang" / "src" / "data_source.py"
    spec = importlib.util.spec_from_file_location("zsl_data_source", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="预取全市场日K到共享缓存")
    ap.add_argument("--days", type=int, default=200, help="日K根数（约=交易日数）")
    ap.add_argument("--workers", type=int, default=16, help="并发线程数")
    ap.add_argument("--pool", default="sina", choices=["sina", "csv", "seed", "tushare"],
                    help="股票池来源（csv 需在 zhushenglang 下配置）")
    ap.add_argument("--limit", type=int, default=0, help="只拉前 N 只（0=全部，冒烟用）")
    ap.add_argument("--exclude-bj", action="store_true", default=True,
                    help="排除北交所代码（4/8/92 开头；默认开启，主升浪/妖股扫描均不覆盖北交所）")
    ap.add_argument("--no-exclude-bj", dest="exclude_bj", action="store_false")
    args = ap.parse_args(argv)

    ds = _load_data_source()
    pool = ds.load_stock_pool(args.pool)
    codes = [str(c).zfill(6) for c in pool.get("code", []) if str(c).strip()]
    if args.exclude_bj:
        codes = [c for c in codes if not c.startswith(("4", "8", "92"))]
    if args.limit:
        codes = codes[: args.limit]
    print(f"[Prefetch] 股票池 {args.pool} → {len(codes)} 只 · days={args.days} "
          f"workers={args.workers}", flush=True)

    t0 = time.time()
    ok: dict = {}
    fail: list[str] = []

    def work(code: str):
        return code, ds.get_kline(code, days=args.days)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(work, c) for c in codes]
        for i, fu in enumerate(as_completed(futs), 1):
            try:
                code, df = fu.result()
            except Exception as e:  # noqa: BLE001
                fail.append(str(e))
                continue
            if df is not None and not df.empty:
                ok[code] = df
            else:
                fail.append(code)
            if i % 500 == 0:
                print(f"[Prefetch] {i}/{len(codes)} · 命中 {len(ok)} · "
                      f"{time.time() - t0:.0f}s", flush=True)

    kline_store.put_many(ok, args.days)
    print(f"[Prefetch] 完成：命中 {len(ok)} / {len(codes)}，失败 {len(fail)}，"
          f"耗时 {time.time() - t0:.0f}s → {kline_store.path(args.days)}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
