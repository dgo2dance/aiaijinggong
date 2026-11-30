"""妖股捕获 HTML 报告（GitHub Pages 用）

用法（yaogu/ 目录下）：
    python3 -m src.report [detail_json] [out_html]
默认：读 outputs/detail_YYYYMMDD.json（scanner 落盘的五张清单），写 docs/yaogu_report_YYYYMMDD.html
"""

from __future__ import annotations

import html
import json
import os
import sys
from datetime import datetime

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs")
DOC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")

STAGES = ["C", "W", "B", "A", "X"]
META = {
    "C": ("今日二波启动", "★明日买入清单", "ok"),
    "W": ("二波进行中", "持仓跟踪 · 棘轮止损位", "warn"),
    "B": ("洗盘中", "候选池 · 等二波", "info"),
    "A": ("今日首板引爆", "新观察 · 等洗盘", "info"),
    "X": ("洗盘破位失败", "剔除", "muted"),
}
COLS = {
    "C": [("code", "代码", "l"), ("name", "名称", "l"), ("first_day", "首板日", "l"),
          ("wave_type", "二波类型", "l"), ("ret_t", "今日%", "r"), ("liangbi", "量比", "r"),
          ("close", "收盘", "r"), ("hard_stop", "硬止损", "r"), ("ma10", "MA10", "r"),
          ("ma20", "MA20", "r"), ("float_mktcap_yi", "市值亿", "r"), ("note", "备注", "l")],
    "W": [("code", "代码", "l"), ("name", "名称", "l"), ("first_day", "首板日", "l"),
          ("entry_ref", "参考买价", "r"), ("gain_pct", "浮盈%", "r"), ("close", "收盘", "r"),
          ("stop", "止损位", "r"), ("ma10", "MA10", "r"), ("ma20", "MA20", "r"),
          ("float_mktcap_yi", "市值亿", "r"), ("note", "备注", "l")],
    "B": [("code", "代码", "l"), ("name", "名称", "l"), ("first_day", "首板日", "l"),
          ("first_close", "首板收", "r"), ("pull_low", "洗盘低", "r"), ("ret_t", "今日%", "r"),
          ("liangbi", "量比", "r"), ("close", "收盘", "r"), ("float_mktcap_yi", "市值亿", "r"),
          ("note", "备注", "l")],
    "A": [("code", "代码", "l"), ("name", "名称", "l"), ("first_close", "首板收", "r"),
          ("low60_run", "距60日低%", "r"), ("ret_t", "今日%", "r"), ("liangbi", "量比", "r"),
          ("close", "收盘", "r"), ("float_mktcap_yi", "市值亿", "r"), ("note", "备注", "l")],
    "X": [("code", "代码", "l"), ("name", "名称", "l"), ("first_day", "首板日", "l"),
          ("first_close", "首板收", "r"), ("close", "收盘", "r"), ("note", "备注", "l")],
}

CSS = """
body{font:13px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;
 margin:0;padding:24px;background:#0f1115;color:#e6e8eb}
h1{font-size:20px;margin:0 0 4px}
.sub{color:#9aa3af;font-size:12px;margin-bottom:18px}
.sec{margin:22px 0 8px;display:flex;align-items:center;gap:8px}
.sec h2{font-size:15px;margin:0}
.tag{font-size:11px;padding:1px 7px;border-radius:9px;background:#1d222b;color:#9aa3af}
.tag.ok{background:#12351f;color:#4ade80}.tag.warn{background:#3a2c10;color:#fbbf24}
.tag.info{background:#12283c;color:#60a5fa}.tag.muted{background:#2a1414;color:#f87171}
table{width:100%;border-collapse:collapse;background:#151922;border-radius:8px;
 overflow:hidden;font-size:12px}
th,td{padding:6px 9px;border-bottom:1px solid #22262f;white-space:nowrap}
th{background:#1b202a;color:#9aa3af;font-weight:600;text-align:left;position:sticky;top:0}
td.r{text-align:right;font-variant-numeric:tabular-nums}
tr:last-child td{border-bottom:0}
td.code{color:#60a5fa}
.empty{color:#6b7280;padding:10px 0}
footer{color:#6b7280;font-size:11px;margin-top:26px}
"""


def _fmt(v) -> str:
    if v is None or v == "":
        return "—"
    return html.escape(str(v))


def _load_detail(path: str | None) -> dict:
    if path and os.path.exists(path):
        p = path
    else:
        files = sorted(f for f in os.listdir(OUT_DIR) if f.startswith("detail_") and f.endswith(".json")) \
            if os.path.isdir(OUT_DIR) else []
        if not files:
            raise SystemExit(f"找不到 detail_*.json（{OUT_DIR}）；请先跑 python3 -m src.scanner")
        p = os.path.join(OUT_DIR, files[-1])
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def render(buckets: dict, tag: str) -> str:
    counts = {s: len(buckets.get(s) or []) for s in META}
    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>妖股捕获 {tag}</title><style>{CSS}</style></head><body>",
        f"<h1> 妖股捕获 {tag}</h1>",
        "<div class='sub'>首板引爆 → 洗盘 → 二波启动 · 每日收盘扫描 · "
        "C 清单次日开盘买入（高开>9.7%放弃），单笔≤5%仓位、同日≤2只 · "
        "退出：棘轮三段（<5%破买价×0.93或MA10 → ≥5%保本 → ≥15%高点回撤12%或MA20）</div>",
        "<div class='sub'>阶段只数：" +
        " · ".join(f"{s}={counts[s]}" for s in ["A", "B", "C", "W", "X"]) + "</div>",
    ]
    for s in STAGES:
        title, sub, cls = META[s]
        rows = buckets.get(s) or []
        parts.append(f"<div class='sec'><h2>{title}</h2>"
                     f"<span class='tag {cls}'>{len(rows)} 只</span>"
                     f"<span class='tag'>{sub}</span></div>")
        if not rows:
            parts.append("<div class='empty'>— 今日无命中 —</div>")
            continue
        cols = COLS[s]
        parts.append("<table><thead><tr>")
        parts += [f"<th class='{a}'>{html.escape(h)}</th>" for _, h, a in cols]
        parts.append("</tr></thead><tbody>")
        for r in rows:
            parts.append("<tr>")
            for k, _, a in cols:
                cls2 = "code" if k == "code" else a
                parts.append(f"<td class='{cls2}'>{_fmt(r.get(k))}</td>")
            parts.append("</tr>")
        parts.append("</tbody></table>")
    parts.append("<footer>扫描脚本 demo/aiaijinggong/yaogu · 数据截至当日收盘 · "
                 "仅作研究参考，不构成投资建议</footer></body></html>")
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    detail = argv[0] if len(argv) > 0 else None
    buckets = _load_detail(detail)
    tag = datetime.now().strftime("%Y%m%d")
    out = argv[1] if len(argv) > 1 else os.path.join(DOC_DIR, f"yaogu_report_{tag}.html")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(buckets, tag))
    total = sum(len(v or []) for v in buckets.values())
    print(f"[Report] 已生成 {out} · 共 {total} 只")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
