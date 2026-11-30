"""生成妖股捕获报告索引页：docs/yaogu.html（列最近 60 期报告）"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime

DOC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")

CSS = """
body{font:14px/1.7 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;
 margin:0;padding:32px;background:#0f1115;color:#e6e8eb;max-width:860px}
h1{font-size:20px}p{color:#9aa3af;font-size:13px}
ul{list-style:none;padding:0}li{margin:6px 0}
a{color:#60a5fa;text-decoration:none}a:hover{text-decoration:underline}
"""

PAGE = """<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>妖股捕获报告索引</title><style>{css}</style></head><body>
<h1> 妖股捕获 · 每日报告</h1>
<p>首板引爆 → 洗盘 → 二波启动；每日收盘扫描，结果同步推送到生产站 /yaogu 页面。</p>
<ul>{items}</ul>
<p>最新一期优先 · 仅列最近 {n} 期</p>
</body></html>
"""


def main() -> int:
    os.makedirs(DOC_DIR, exist_ok=True)
    files = [f for f in os.listdir(DOC_DIR) if re.fullmatch(r"yaogu_report_\d{8}\.html", f)]
    files.sort(reverse=True)
    files = files[:60]
    lis = []
    for f in files:
        m = re.search(r"(\d{4})(\d{2})(\d{2})", f)
        label = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else f
        lis.append(f"<li><a href='{f}'> {label} · 妖股捕获报告</a></li>")
    out = os.path.join(DOC_DIR, "yaogu.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(PAGE.format(css=CSS, items="".join(lis) or "<li>暂无报告</li>", n=len(files)))
    print(f"[Index] {out} · {len(files)} 期（{datetime.now():%Y-%m-%d %H:%M}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
