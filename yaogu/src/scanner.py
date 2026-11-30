"""妖股捕获 每日扫描器（源：demo/scan_daily_yaogu_1796013950806981072.py）

策略逻辑（回测验证版，参数不动）：
  阶段① 首板引爆：距60日低点涨幅<=40% + 涨停(>=9.5%) + 量比>=1.5
  阶段② 洗盘：<=15个交易日，收盘不破首板收盘x0.85（破位=失败剔除）
  阶段③ 二波启动：洗盘中出现 再涨停 或 放量大阳(>=5%且量比>=1.0)
  介入：二波启动次日开盘买入（一字板/高开>9.7%放弃，不追价）
  退出（棘轮三段）：
    0段 浮盈<5%：收盘<买入价x0.93 或 破MA10 -> 卖
    1段 浮盈>=5%：止损上移到成本价（保本）
    2段 浮盈>=15%：从最高收盘回撤12% 或 破MA20 -> 卖
  仓位纪律：单笔<=5%，同日买入<=2只，月亏-10%停手

输出五张清单（stage 标记，供推送与前端分标签页）：
  A 今日首板引爆（新观察，等洗盘）
  B 洗盘中（候选池，等二波）
  C 今日二波启动（明日买入清单）★核心输出
  W 二波进行中（持仓跟踪/止损位）
  X 洗盘破位失败（剔除）

用法（在 yaogu/ 目录下）：
  python3 -m src.scanner [--pool sina] [--days 200] [--workers 16] [--limit 0]
                         [--push-site] [--push]
前置：CI 里已跑 `python3 -m common.prefetch`（仓库根）→ 命中共享缓存不再请求行情。
"""

from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import numpy as np
import pandas as pd

from src import data as ygdata
from src.site_push import push_scan_to_site

STAGES = ["A", "B", "C", "W", "X"]
STAGE_LABEL = {
    "A": "今日首板引爆",
    "B": "洗盘中",
    "C": "今日二波启动 ★",
    "W": "二波进行中",
    "X": "洗盘破位失败",
}

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs")
POS_FILE = os.path.join(OUT_DIR, "positions.json")


# ─────────────────────────── 阶段状态机 ───────────────────────────
def state_machine(code: str, df: pd.DataFrame, name: str = "",
                  mktcap_yi=None) -> dict | None:
    """返回 dict: stage(A首板/B洗盘/C二波启动/W二波进行中/X已破位失败) + 详情"""
    c = df["close"].values.astype(float)
    o = df["open"].values.astype(float)
    l = df["low"].values.astype(float)
    v = df["amount"].values.astype(float)
    n = len(c)
    if n < ygdata.MIN_BARS:
        return None
    dates = pd.to_datetime(df["date"].values)
    ret = np.zeros(n)
    ret[1:] = c[1:] / c[:-1] - 1
    vol_ma5 = pd.Series(v).rolling(5).mean().values
    ma10 = pd.Series(c).rolling(10).mean().values
    ma20 = pd.Series(c).rolling(20).mean().values

    def r(x, nd=2):
        """JSON 安全四舍五入（NaN/Inf → None）"""
        try:
            f = float(x)
        except (TypeError, ValueError):
            return None
        return None if not np.isfinite(f) else round(f, nd)

    # 最近一次首板：低位 + 涨停 + 量比>=1.5（最近 60 根内有效）
    first = None
    for t in range(max(60, n - 60), n):
        if ret[t] < 0.095:
            continue
        lo60 = c[max(0, t - 60):t].min()
        if c[t] / lo60 - 1 > 0.40:
            continue
        if vol_ma5[t - 1] <= 0 or v[t] < 1.5 * vol_ma5[t - 1]:
            continue
        first = t   # 取最近一次满足条件的（可能多次涨停）
    if first is None:
        return None

    t = n - 1
    info = dict(
        code=code, name=name, float_mktcap_yi=r(mktcap_yi, 2),
        first_day=str(dates[first].date()),
        first_close=r(c[first]),
        low60_run=round((c[first] / c[max(0, first - 60):first].min() - 1) * 100, 0),
        ret_t=round(ret[t] * 100, 1),
        close=r(c[t]),
        liangbi=r(v[t] / vol_ma5[t - 1]) if vol_ma5[t - 1] > 0 else None,
        ma10=r(ma10[t]), ma20=r(ma20[t]),
        bars=n,
        date=str(dates[t].date()),
    )

    if t == first:
        info["stage"] = "A"
        info["note"] = "今日首板引爆"
        return info

    # 洗盘窗口
    m_close = c[first]
    wave = None
    failed = False
    for j in range(first + 1, min(first + 16, n)):
        if c[j] < m_close * 0.85:
            failed = True
            break
        if ret[j] >= 0.095 or (ret[j] >= 0.05 and vol_ma5[j - 1] > 0 and v[j] >= vol_ma5[j - 1]):
            wave = j
            break
    if failed:
        info["stage"] = "X"
        info["note"] = "洗盘破位失败"
        return info
    if wave is None:
        info["stage"] = "B"
        info["note"] = f"洗盘中({t - first}天)"
        info["pull_low"] = r(np.min(l[first + 1:t + 1]))
        return info

    # 已有二波启动日 wave
    if wave == t:
        info["stage"] = "C"
        info["note"] = "今日二波启动"
        info["wave_type"] = "涨停" if ret[t] >= 0.095 else "放量大阳"
        info["buy_next"] = "次日开盘买入(高开>9.7%放弃)"
        info["hard_stop"] = r(c[t] * 0.85)
        return info

    # wave 在更早（已进入二波行情）——跟踪退出逻辑
    info["stage"] = "W"
    w = wave
    entry = o[w + 1] if w + 1 < n else None
    if entry:
        peak = max(entry, c[w + 1:t + 1].max())
        gain = c[t] / entry - 1
        stage2 = gain >= 0.15
        if stage2:
            stop = max(peak * 0.88, ma20[t] if np.isfinite(ma20[t]) else 0.0)
        elif gain >= 0.05:
            stop = max(entry * 0.93, ma10[t] if np.isfinite(ma10[t]) else 0.0)
        else:
            stop = max(entry * 0.93, ma10[t] if np.isfinite(ma10[t]) else 0.0)
        info["note"] = f"二波进行中 买入后{gain * 100:+.1f}%"
        info["entry_ref"] = r(entry)
        info["stop"] = r(stop)
        info["gain_pct"] = round(gain * 100, 1)
        info["wave_type"] = "涨停" if ret[w] >= 0.095 else "放量大阳"
    return info


# ─────────────────────────── 扫描主流程 ───────────────────────────
def scan(pool: str = "sina", days: int = ygdata.DEFAULT_DAYS, workers: int = 16,
         limit: int = 0, exclude_bj: bool = True) -> dict[str, list[dict]]:
    uni = ygdata.load_universe(pool, limit=limit, exclude_bj=exclude_bj)
    meta = {str(r["code"]): {"name": str(r.get("name") or ""),
                             "float_mktcap_yi": r.get("float_mktcap_yi")}
            for _, r in uni.iterrows()}
    codes = list(meta)
    info = ygdata.cache_info(days)
    print(f">> 股票池 {pool}：{len(codes)} 只 · days={days} · "
          f"共享缓存 {info['count']} 只（{info['path']}）", flush=True)

    t0 = time.time()
    buckets: dict[str, list[dict]] = {s: [] for s in STAGES}
    done = 0

    def work(code: str):
        df = ygdata.get_kline(code, days=days)
        if df is None or df.empty:
            return None
        m = meta.get(code) or {}
        return state_machine(code, df, str(m.get("name") or ""), m.get("float_mktcap_yi"))

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(work, c) for c in codes]
        for fu in as_completed(futs):
            done += 1
            if done % 1000 == 0:
                print(f">> 进度 {done}/{len(codes)} · {time.time() - t0:.0f}s", flush=True)
            try:
                s = fu.result()
            except Exception as e:  # noqa: BLE001
                print(f"[ERR] 扫描异常: {e}")
                continue
            if s and s.get("stage") in buckets:
                buckets[s["stage"]].append(s)

    for s in STAGES:
        buckets[s].sort(key=lambda x: str(x.get("code") or ""))
    print(f">> 扫描完成：{ {s: len(buckets[s]) for s in STAGES} } · "
          f"耗时 {time.time() - t0:.0f}s", flush=True)
    return buckets


# ─────────────────────────── 输出 ───────────────────────────
_CSV_COLS = {
    "A": ["code", "name", "first_day", "first_close", "low60_run", "ret_t",
          "liangbi", "close", "ma10", "ma20", "note"],
    "B": ["code", "name", "first_day", "first_close", "pull_low", "ret_t",
          "liangbi", "close", "ma10", "ma20", "note"],
    "C": ["code", "name", "first_day", "wave_type", "ret_t", "liangbi", "close",
          "hard_stop", "buy_next", "ma10", "ma20", "note"],
    "W": ["code", "name", "first_day", "entry_ref", "gain_pct", "note", "close",
          "stop", "ma10", "ma20"],
    "X": ["code", "name", "first_day", "first_close", "ret_t", "close", "note"],
}
_FILE_PREFIX = {
    "A": "A_今日首板", "B": "B_洗盘中", "C": "C_今日二波启动",
    "W": "W_二波跟踪", "X": "X_破位剔除",
}


def write_csvs(buckets: dict[str, list[dict]], tag: str, out_dir: str = OUT_DIR) -> list[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for s in STAGES:
        rows = buckets.get(s) or []
        cols = _CSV_COLS[s]
        path = os.path.join(out_dir, f"{_FILE_PREFIX[s]}_{tag}.csv")
        if not rows:
            print(f"   ({_FILE_PREFIX[s]}: 0 只)")
            continue
        d = pd.DataFrame(rows)
        for col in cols:
            if col not in d.columns:
                d[col] = None
        d[cols].to_csv(path, index=False, encoding="utf-8-sig")
        paths.append(path)
    return paths


def print_lists(buckets: dict[str, list[dict]], tag: str) -> None:
    print(f"\n===== A 今日首板引爆 {len(buckets['A'])} 只（新观察） =====")
    if buckets["A"]:
        print(pd.DataFrame(buckets["A"])[_CSV_COLS["A"]].to_string(index=False))
    print(f"\n===== B 洗盘中 {len(buckets['B'])} 只（候选池，等二波） =====")
    if buckets["B"]:
        print(pd.DataFrame(buckets["B"])[_CSV_COLS["B"]].head(20).to_string(index=False))
    print(f"\n===== C 今日二波启动 {len(buckets['C'])} 只（★明日买入清单） =====")
    if buckets["C"]:
        print(pd.DataFrame(buckets["C"])[_CSV_COLS["C"]].to_string(index=False))
    print(f"\n===== W 二波进行中 {len(buckets['W'])} 只（持仓跟踪/止损位） =====")
    if buckets["W"]:
        d = pd.DataFrame(buckets["W"])[_CSV_COLS["W"]]
        if "gain_pct" in d.columns:
            d = d.sort_values("gain_pct")
        print(d.head(20).to_string(index=False))
    print(f"\n===== X 洗盘破位剔除 {len(buckets['X'])} 只 =====")
    if buckets["X"]:
        print(pd.DataFrame(buckets["X"])[_CSV_COLS["X"]].head(20).to_string(index=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="妖股捕获 每日扫描")
    ap.add_argument("--pool", default="sina", choices=["sina", "csv", "seed", "tushare"])
    ap.add_argument("--days", type=int, default=ygdata.DEFAULT_DAYS)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="只扫前 N 只（0=全部，冒烟用）")
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--exclude-bj", action="store_true", default=True)
    ap.add_argument("--no-exclude-bj", dest="exclude_bj", action="store_false")
    ap.add_argument("--push-site", dest="push_site", action="store_true",
                    default=True, help="推送每日结果到生产站（默认开启）")
    ap.add_argument("--no-push-site", dest="push_site", action="store_false")
    ap.add_argument("--push", action="store_true", help="额外走 PushPlus 微信推送")
    args = ap.parse_args(argv)

    buckets = scan(pool=args.pool, days=args.days, workers=args.workers,
                   limit=args.limit, exclude_bj=args.exclude_bj)

    now = datetime.now()
    tag = now.strftime("%Y%m%d")
    write_csvs(buckets, tag, args.out_dir)
    print_lists(buckets, tag)
    print(f"\n>> 五张清单已保存至 {args.out_dir}（日期标签 {tag}）")
    print(">> 执行纪律：C清单次日开盘买入，单笔<=5%仓位，同日<=2只；退出见棘轮三段")

    if args.push_site:
        print("\n>> 推送每日结果到生产站 (etf.vosi.cc)...")
        ok = push_scan_to_site(buckets, date=now.strftime("%Y-%m-%d"))
        if not ok:
            print("[WARN] 站点推送失败（不阻塞本地清单输出）")

    if args.push:
        try:
            from src.notify import push_scan_results
            push_scan_results(buckets)
        except Exception as e:  # noqa: BLE001
            print(f"[WARN] PushPlus 推送失败: {e}")

    print(f"\n>> 内存详情已回写 {args.out_dir}/detail_{tag}.json")
    try:
        import json
        with open(os.path.join(args.out_dir, f"detail_{tag}.json"), "w", encoding="utf-8") as f:
            json.dump({s: buckets[s] for s in STAGES}, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] 明细落盘失败: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
