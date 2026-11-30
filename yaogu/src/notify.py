"""妖股捕获 微信推送（PushPlus，可选）

token 从环境变量 PUSHPLUS_TOKEN 读取；未设置则直接跳过，不影响扫描与站点推送。
"""

from __future__ import annotations

import os
from datetime import datetime

import requests

STAGES = ["A", "B", "C", "W", "X"]
STAGE_TITLE = {
    "A": " 首板引爆",
    "B": " 洗盘中",
    "C": "★二波启动（明日买入）",
    "W": " 二波跟踪",
    "X": " 破位剔除",
}


def _row(r: dict) -> str:
    bits = [f"{r.get('code')} {r.get('name', '')}"]
    if r.get("ret_t") is not None:
        bits.append(f"今日{r['ret_t']:+.1f}%")
    if r.get("liangbi") is not None:
        bits.append(f"量比{r['liangbi']}")
    if r.get("close") is not None:
        bits.append(f"收{r['close']}")
    if r.get("hard_stop") is not None:
        bits.append(f"硬止损{r['hard_stop']}")
    if r.get("stop") is not None:
        bits.append(f"止损{r['stop']}")
    if r.get("note"):
        bits.append(str(r["note"]))
    return " · ".join(bits)


def build_markdown(buckets: dict, top: int = 10) -> str:
    now = datetime.now().strftime("%m-%d %H:%M")
    lines = [f"** 妖股捕获 {now}**", ""]
    counts = " / ".join(f"{s}{len(buckets.get(s) or [])}" for s in STAGES)
    lines.append(f"各阶段：{counts}")
    lines.append("")
    for s in STAGES:
        rows = (buckets.get(s) or [])[:top]
        if not rows:
            continue
        lines.append(f"### {STAGE_TITLE[s]}（{len(buckets.get(s) or [])}）")
        lines += [f"- {_row(r)}" for r in rows]
        lines.append("")
    lines.append("> C 清单次日开盘买入（高开>9.7%放弃），单笔≤5%仓位、同日≤2只")
    return "\n".join(lines)


def push_scan_results(buckets: dict, token: str | None = None) -> bool:
    token = token or os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        print("[Notify] PUSHPLUS_TOKEN 未设置，跳过微信推送")
        return False
    title = f" 妖股捕获 {datetime.now().strftime('%m-%d %H:%M')}"
    try:
        r = requests.post(
            "http://www.pushplus.plus/send",
            json={"token": token, "title": title, "content": build_markdown(buckets),
                  "template": "markdown"},
            timeout=20,
        )
        ok = r.status_code == 200
        print(f"[Notify] PushPlus {r.status_code}: {r.text[:200]}")
        return ok
    except Exception as e:  # noqa: BLE001
        print(f"[Notify] PushPlus 异常: {e}")
        return False
