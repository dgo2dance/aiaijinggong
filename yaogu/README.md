# 妖股捕获 · 每日扫描（yaogu）

首板引爆 → 洗盘 → 二波启动 的三阶段状态机，每日收盘后全市场扫描，
输出五张清单并推送到生产站 `https://etf.vosi.cc/yaogu`。

源脚本：父仓 `demo/scan_daily_yaogu_1796013950806981072.py`（回测验证版，逻辑参数原样保留）。

## 策略逻辑

| stage | 含义 | 判定 |
|---|---|---|
| **A** | 今日首板引爆（新观察，等洗盘） | 最近 60 根内 `涨幅>=9.5%` + 距 60 日低点 `<=40%` + `量比>=1.5`，且就是今天 |
| **B** | 洗盘中（候选池，等二波） | 首板后 `<=15` 交易日，收盘 `>= 首板收盘×0.85`，尚无二波 |
| **C** | **今日二波启动（★明日买入清单）** | 洗盘窗内出现 再涨停 或 放量大阳(`>=5%` 且 量比 `>=1.0`)，且就是今天 |
| **W** | 二波进行中（持仓跟踪） | 二波启动日早于今天 → 棘轮三段算止损位 |
| **X** | 洗盘破位失败（剔除） | 洗盘中收盘 `< 首板收盘×0.85` |

退出（棘轮三段）：浮盈 `<5%` → `max(买价×0.93, MA10)`；`>=5%` → 保本止损；
`>=15%` → `max(最高收盘×0.88, MA20)`。
纪律：C 清单次日开盘买入（高开 >9.7% 放弃），单笔 `<=5%` 仓位，同日 `<=2` 只，月亏 `-10%` 停手。

## 运行

```bash
# 仓库根目录：预取全市场日K到共享缓存（主升浪 zhushenglang 也会读这份缓存）
python3 -m common.prefetch --days 200 --workers 16

# yaogu 目录：扫描 + 五张 CSV + 推送生产站
cd yaogu
python3 -m src.scanner --pool sina --days 200 --workers 16 --push-site
python3 -m src.report                 # 生成 docs/yaogu_report_YYYYMMDD.html
python3 update_index.py               # 生成 docs/yaogu.html 索引
```

冒烟（只扫前 50 只）：

```bash
python3 -m src.scanner --limit 50 --workers 8
python3 -m src.scanner --limit 50 --workers 8 --no-push-site   # 不推生产站
```

依赖见 `requirements.txt`（与 `zhushenglang/requirements.txt` 相同）。

## 输出

- `outputs/A_今日首板_YYYYMMDD.csv` … `outputs/X_破位剔除_YYYYMMDD.csv`（五张清单）
- `outputs/detail_YYYYMMDD.json`（报告与推送共用的明细）
- `docs/yaogu_report_YYYYMMDD.html` + `docs/yaogu.html`（索引，走 GitHub Pages）

## 站点推送

`src/site_push.py` 写死 `POST https://etf.vosi.cc/api/yaogu/push` 与令牌
`YG_PUSH_TOKEN`（与服务端 `backend/app/config.py` 同值，免配置），**同日重复推送幂等覆盖**。
站点令牌 URL 可用环境变量 `YG_PUSH_URL` 覆盖。

## CI

父仓 `.github/workflows/daily_scan.yml`（`cron 0 8 * * 1-5` = 北京 16:00 收盘后）：

1. `python3 -m common.prefetch` —— 预取共享行情缓存
2. `zhushenglang` 主升浪扫描（读同一份缓存）→ `/api/zsl/push`
3. `yaogu` 妖股扫描 → `/api/yaogu/push`
4. 生成 HTML 报告 / 索引 → `git commit` → artifact

## 阅读

站点页面 `https://etf.vosi.cc/yaogu`（做T页 → 「妖股 查看」按钮），
接口与表结构见父仓 `jimu-flash/jimu-flash-etf/docs/2026-11-30_妖股捕获_接入设计.md`。
