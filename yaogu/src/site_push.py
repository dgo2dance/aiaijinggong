#!/usr/bin/env python3
"""推送每日妖股捕获结果到生产站（jimu-flash-etf / https://etf.vosi.cc）

推送令牌写死在代码里（与服务端 backend/app/config.py 的 YG_PUSH_TOKEN 同值），免配置。
同日重复推送幂等覆盖（服务端按 date 覆盖 items/stats 并刷新 created_at）。
"""

from __future__ import annotations

import os
from datetime import datetime

import requests

DEFAULT_URL = "https://etf.vosi.cc/api/yaogu/push"
TOKEN = "yg_314a3cb0b495a1b531590ecee3bfe7c9"

MAX_ITEMS = 1500         # 每张清单推送上限（stats 不截断，需 ≥ 各阶段真实只数，避免徽标/行数不一致）
STAGES = ["A", "B", "C", "W", "X"]


def _num(v, nd: int = 4):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):   # NaN / Inf
        return None
    return round(f, nd)


def build_items(buckets: dict) -> list[dict]:
    """五张清单 → 推送明细（snake_case，与服务端字段白名单一致）"""
    items: list[dict] = []
    for stage in STAGES:
        rows = buckets.get(stage) or []
        for r in rows[:MAX_ITEMS]:
            if not isinstance(r, dict):
                continue
            code = str(r.get("code") or "").strip().zfill(6)
            if not code or code == "000000":
                continue
            items.append({
                "code": code,
                "name": str(r.get("name") or ""),
                "stage": str(r.get("stage") or stage),
                "note": str(r.get("note") or ""),
                "first_day": str(r.get("first_day") or ""),
                "wave_type": str(r.get("wave_type") or ""),
                "buy_next": str(r.get("buy_next") or ""),
                "date": str(r.get("date") or ""),
                "first_close": _num(r.get("first_close")),
                "low60_run": _num(r.get("low60_run"), 1),
                "ret_t": _num(r.get("ret_t"), 1),
                "close": _num(r.get("close")),
                "liangbi": _num(r.get("liangbi")),
                "ma10": _num(r.get("ma10")),
                "ma20": _num(r.get("ma20")),
                "pull_low": _num(r.get("pull_low")),
                "hard_stop": _num(r.get("hard_stop")),
                "entry_ref": _num(r.get("entry_ref")),
                "stop": _num(r.get("stop")),
                "gain_pct": _num(r.get("gain_pct"), 1),
                "float_mktcap_yi": _num(r.get("float_mktcap_yi"), 2),
            })
    return items


def build_stats(buckets: dict) -> dict:
    """各阶段只数（前端标签页角标用）"""
    return {s: len(buckets.get(s) or []) for s in STAGES}


def push_scan_to_site(buckets: dict, date: str | None = None, url: str | None = None) -> bool:
    url = url or os.environ.get("YG_PUSH_URL", DEFAULT_URL)
    date = date or datetime.now().strftime("%Y-%m-%d")

    items = build_items(buckets)
    payload = {
        "date": date,
        "source": "yaogu",
        "stats": build_stats(buckets),
        "items": items,
    }
    print(f"[SitePush] 推送到 {url} · {date} · {len(items)} 行 · "
          f"stage={payload['stats']}", flush=True)
    try:
        resp = requests.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {TOKEN}"},
            timeout=30,
        )
        print(f"[SitePush] 响应 {resp.status_code}: {resp.text[:300]}", flush=True)
        if resp.status_code == 200:
            print("[SitePush] 生产站推送成功", flush=True)
            return True
        print("[SitePush] 生产站推送失败", flush=True)
        return False
    except Exception as e:  # noqa: BLE001
        print(f"[SitePush] 生产站推送异常: {e}", flush=True)
        return False
