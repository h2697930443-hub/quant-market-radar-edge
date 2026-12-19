#!/usr/bin/env python3
"""技术指标计算：纯 Python，无第三方依赖"""
from typing import List, Optional

def to_f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default

def sma(closes: List[float], n: int) -> Optional[float]:
    if len(closes) < n: return None
    return sum(closes[-n:]) / n

def ema_series(closes: List[float], n: int) -> List[float]:
    if not closes: return []
    k = 2 / (n + 1)
    out = [closes[0]]
    for c in closes[1:]:
        out.append(c * k + out[-1] * (1 - k))
    return out

def macd(closes: List[float], fast=12, slow=26, signal=9):
    """返回 (dif, dea, hist) 三个最新值；不足则 None"""
    if len(closes) < slow + signal: return None, None, None
    e_fast = ema_series(closes, fast)
    e_slow = ema_series(closes, slow)
    dif = [a - b for a, b in zip(e_fast, e_slow)]
    dea = ema_series(dif, signal)
    hist = [(d - e) * 2 for d, e in zip(dif, dea)]
    return dif[-1], dea[-1], hist[-1]

def recent_high(bars, n: int):
    """前 n 日最高价（不含今日）"""
    if len(bars) < n + 1: return None
    return max(to_f(b['high']) for b in bars[-(n + 1):-1])

def volume_ratio(bars, n=5) -> Optional[float]:
    """量比 = 今日成交量 / 过去 n 日均量"""
    if len(bars) < n + 1: return None
    avg = sum(to_f(b['volume']) for b in bars[-(n + 1):-1]) / n
    if avg <= 0: return None
    return to_f(bars[-1]['volume']) / avg

def pct_change(bars, i=-1) -> float:
    if len(bars) < abs(i): return 0.0
    return to_f(bars[i].get('pct_chg'))

def is_limit_up(bar, board='MAIN') -> bool:
    """是否涨停（主板10%，创业板/科创板20%，ST 5%）"""
    pct = to_f(bar.get('pct_chg'))
    lim = 10.0 if board == 'MAIN' else 20.0
    return pct >= lim - 0.3

def is_broken(bar, board='MAIN') -> bool:
    """是否炸板：最高价到过涨停但收盘没封住"""
    lim = 10.0 if board == 'MAIN' else 20.0
    pre = to_f(bar.get('pre_close'))
    if pre <= 0: return False
    high_pct = (to_f(bar['high']) - pre) / pre * 100
    close_pct = to_f(bar.get('pct_chg'))
    return high_pct >= lim - 0.3 and close_pct < lim - 0.3

def trend_up(closes: List[float], n=20) -> bool:
    """MA n 是否上行"""
    if len(closes) < n + 2: return False
    ma_now = sum(closes[-n:]) / n
    ma_prev = sum(closes[-(n + 1):-1]) / n
    return ma_now > ma_prev
