# Full-Market 5,388 Equities × 18 Quantitative Strategies Radar & Cloudflare Edge Dashboard

[English](README.md) | [简体中文](README.zh-CN.md)

- **Live Production Demo**: [https://fukuan.online](https://fukuan.online)
- **Scale**: Scans **5,388 A-Share equities + core ETFs** across **18 quantitative strategies** every weekday at `16:00`, publishing pre-computed static JSON to a **Cloudflare Worker** (`600s` edge cache TTL) for sub-50ms global loads at near-zero cost.

![5,388 Equities x 18 Strategies Radar](docs/screenshots/01-18-strategies-radar.png)

---

## 1. All 18 Screening Strategies Implemented (`src/strategies.py`)

| # | Strategy Function | Chinese Name | Category | Core Signal & Indicator Logic |
|---|---|---|---|---|
| 1 | `weak_to_strong_reversal` | 弱转强反包 | Reversal / Board | Prior-day limit-up break/high-vol divergence followed by strong open & reclaim |
| 2 | `first_board_drive` | 首板打板 | Board / Momentum | First limit-up seal with volume surge & clean intraday sealing strength |
| 3 | `auction_breakout` | 早盘竞价抓妖 | Call Auction | `09:26` call-auction volume ratio & gap-up breakout over prior resistance |
| 4 | `volume_breakout` | 放量破局点 | Momentum / Vol | Multi-day range breakout confirmed by `≥2x` volume expansion |
| 5 | `ma_bullish` | 均线顺风车 | Trend | `MA5 > MA10 > MA20` aligned bullish stack with upward slope |
| 6 | `macd_golden_cross` | 金叉起爆点 | Trend / Oscillator | MACD `DIF` crosses above `DEA` near/above zero axis with histogram expansion |
| 7 | `sector_leader` | 擒贼先擒王 | Theme / Leader | Earliest limit-up seal time & highest board height within leading industry/concept |
| 8 | `shrink_pullback` | 缩量倒车接人 | Pullback | Healthy volume-shrinking pullback to `MA10/MA20` support after rally |
| 9 | `low_rebound_quality` | 深坑捞金 | Mean Reversion | Oversold deviation + quality filter looking for sharp technical bounce |
| 10 | `quality_value` | 绩优价值 | Fundamental | Profitability & valuation screen combined with trend stabilization |
| 11 | `main_force_accumulation` | 主力抢筹 | Smart Money | Tight price compression with abnormal volume/turnover accumulation |
| 12 | `follow_smart_money` | 跟随主力资金 | Smart Money | Net capital inflow resonance across price & volume structure |
| 13 | `wave_theory` | 数浪抓主升 | Structure | Impulsive Wave-3 continuation structural pattern detection |
| 14 | `chan_structure` | 按笔段找买点 | Structure | Chanlun stroke/pivot (笔段/中枢) breakout & 2nd/3rd buy point proxy |
| 15 | `etf_trend_takeoff` | ETF 趋势起飞 | ETF Rotation | Core ETF breakout above `MA20` with rising relative strength |
| 16 | `etf_momentum_rotation` | ETF 动量轮动 | ETF Rotation | Cross-asset 20-day momentum ranking across broad/sector/HK/gold ETFs |
| 17 | `etf_cold_reversal` | ETF 冷门反转 | ETF Rotation | Extreme oversold sector ETF mean-reversion signal |
| 18 | `etf_bottom_breakout` | ETF 底部放量突破 | ETF Rotation | Base consolidation breakout with sustained volume confirmation |

---

## 2. Out-of-Sample Walk-Forward Reality Check (Anti-Overfitting)

We tested the objectively backtestable daily strategies on **488 stocks × 260 trading days** (`D` close signal → `D+1` open buy → `D+2` open sell, deducting `0.16%` round-trip cost, excluding unbuyable one-tick limit-ups):

| Strategy (T+1 Open-to-Open) | Samples (`n`) | Mean Return | Win Rate | t-stat | Top-5 Trimmed | Verdict |
|---|---:|---:|---:|---:|---:|---|
| Weak-to-Strong (True Break) | 96 | `+0.50%` | 55% | `0.66` | `-0.40%` | Falsified |
| Volume Breakout | 543 | `-0.04%` | 44% | `-0.14` | — | Falsified |
| Shrink Pullback | 672 | `-0.22%` | 43% | `-1.47` | — | Falsified |
| MACD Golden Cross | 1,279 | `+0.03%` | 47% | `0.21` | — | Falsified |
| MA Bullish Stack | 2,356 | `+0.16%` | 46% | `1.37` | — | Too Weak |
| Low Rebound Quality | 54 | `-0.54%` | 48% | `-0.72` | — | Falsified |
| Main Force Accumulation | 31 | `+0.98%` | 42% | `0.64` | **`-2.00%`** | Concentration Fail |

### Three Core Empirical Findings Driving `fukuan.online`
1. **Scoring works only inside the Limit-Up Pool**: The main ranking list strictly accepts **same-day limit-up + A-Grade (`≥66` score)** candidates.
2. **Close-to-Close vs. Open-to-Close Decomposition**: A-Grade limit-up picks average `+2.91%` close-to-close, of which **`+3.77%` comes from next-day open gap** while open-to-close is `-0.72%` (`15.5%` one-tick unbuyable). Therefore, `fukuan.online` is transparently positioned as a **next-day limit-up strength & sentiment radar**, never a blind next-open buy bot.
3. **Edge-First Zero-Server Architecture**: Pre-rendered static JSON deployed to Cloudflare Worker with `600s` edge caching eliminates backend DB bottlenecks.

---

## 3. Repository Structure (11 Real Sanitized Python Modules)

```text
quant-market-radar-edge/
├── src/
│   ├── strategies.py         # All 18 quantitative screening strategies + run_all()
│   ├── picks.py              # Multi-factor scoring & A-grade (≥66) ranking engine
│   ├── indicators.py         # Vectorized MA, MACD, RSI, ATR, volume ratio math
│   ├── collect.py            # 5,388-equity daily market data collector
│   ├── build.py              # Static JSON payload builder for Cloudflare Worker
│   ├── backtest.py           # Walk-forward T+1 executability backtester
│   ├── backtest_more.py      # Extended strategy grid & concentration audit
│   ├── auction.py            # 09:26 call-auction feature extractor
│   ├── realtime.py           # Intraday quote & breadth monitor
│   ├── calibrate.py          # Score threshold calibration & bucket audit
│   └── fetch_resonance.py    # Sector & capital resonance fetcher
└── docs/screenshots/
    └── 01-18-strategies-radar.png
```
