# Quantitative Market Radar & Edge-Cached Signal Pipeline (5,388 Equities × 18 Strategies)

[English](README.md) | [简体中文](README.zh-CN.md)

> **Privacy Notice**: Live deployment domains, Cloudflare Worker hostnames, and upstream account tokens have been redacted from all source files (`src/`). This repository documents the complete data ingestion, technical indicator engine, 18-strategy screening pipeline, empirical backtest findings, and zero-cost edge caching architecture.

## 1. Architecture Overview

Scanning **5,388 equities across 18 technical strategies** every trading day while serving a fast public web dashboard without paying for always-on backend servers requires strict decoupling of **offline batch compute** and **edge static serving**.

```mermaid
flowchart LR
    A["macOS launchd Scheduler (16:00 Trading Days)"] --> B["Data Collector (src/collect.py)"]
    B --> C["Indicator Engine (src/indicators.py)"]
    C --> D["18-Strategy Screener & Scorer (src/strategies.py, src/picks.py)"]
    D --> E["Static HTML + JSON Snapshot Builder (src/build.py)"]
    E --> F["Cloudflare Workers (600s Edge Cache TTL)"]
    F --> G["Responsive Market Dashboard"]
```

---

## 2. Step-by-Step Data Scraping & Signal Pipeline

### Step 1: Resilient Market Data Ingestion (`src/collect.py`)
- Authenticates via short-lived session tokens and fetches six structured market datasets sequentially with latency and payload-size telemetry:
  1. `limit_ladder`: Daily limit-up ladder & consecutive board height distribution.
  2. `dragon_tiger`: Institutional & hot-money seat activity.
  3. `breadth`: Advance/decline ratio, market turnover, and sentiment temperature.
  4. `concepts` & `industries`: Sector rotation heatmaps and net capital flow.
  5. `strategies`: Raw multi-factor screening pools across all 5,388 equities.
- **Fault Isolation**: Every endpoint write is atomic; missing or discontinued upstream fields (such as real-time Northbound flow discontinued in Aug 2024) are explicitly marked `unavailable` rather than silently zero-filled.

### Step 2: Technical Indicator & 18-Strategy Screening (`src/indicators.py`, `src/strategies.py`)
- Computes vectorized OHLCV indicators (moving averages, relative strength, volume expansion ratios, breakout distance, and intraday limit-up retention).
- Evaluates **18 distinct technical strategies** in parallel across the daily universe and assigns composite grades (`A / B / C`) with deterministic tie-breaking.

### Step 3: Empirical Backtest Discipline (Preventing Overfitting)
Before promoting any signal to the primary leaderboard (`src/picks.py`), every hypothesis is validated against out-of-sample execution reality:
1. **Limit-Up Pool Constraint**: Composite scoring proved statistically meaningful **only** inside the daily limit-up pool; therefore the primary board strictly filters for `Daily Limit-Up + Grade A (Score ≥ 66)`.
2. **Disabling Unproven Filters**: The `SHRINK` volume-contraction sub-filter failed out-of-sample stability checks and is disabled by default.
3. **Decomposing Overnight Gap vs. Intraday Return**: Empirical attribution revealed that Grade-A close-to-close return (`+2.91%`) is driven almost entirely by next-day **open gap (`+3.77%`)**—with `15.5%` opening locked limit-up (unbuyable)—while actual open-to-close intraday performance averages **`-0.72%`**. Consequently, the system is positioned honestly as a **next-day strength ranking and market sentiment radar**, not an automated open-buy chasing bot.

### Step 4: Static Snapshot Compilation & 600s Cloudflare Edge Caching (`src/build.py`)
- `build.py` compiles the daily snapshot into self-contained HTML + JSON payloads so zero database queries happen at read time.
- Deployed to **Cloudflare Workers** with a `600s` edge cache TTL, delivering sub-100ms global loads at near-zero infrastructure cost.

---

## 3. Repository Structure

```text
quant-market-radar-edge/
├── README.md                 # English architecture & empirical documentation
├── README.zh-CN.md           # Chinese architecture & empirical documentation
└── src/
    ├── collect.py            # 6-endpoint market data ingestion & telemetry
    ├── indicators.py         # Vectorized OHLCV & momentum indicator library
    ├── strategies.py         # 18-strategy screening definitions & grading rules
    ├── picks.py              # Limit-up pool filtering & A-grade ranking logic
    └── build.py              # Static HTML/JSON snapshot compiler for edge deploy
```
