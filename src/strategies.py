#!/usr/bin/env python3
"""18 条选股策略 —— 复刻 biaogecaijing 的逻辑（依据其公开 description）

每条策略签名：fn(ctx) -> dict|None
  ctx = {
    'symbol','name','bars'(list, 升序),'board','is_st',
    'today': bar, 'll_info': 连板信息 or None
  }
返回 None 表示不命中，否则返回 {'score':0-100, 'reason':'...', 'tags':[...]}

数据依赖说明：
  ✅ 可算：日线 OHLCV + 换手率 + 成交额
  ❌ 缺：主力资金流（个股级）、竞价数据、板块历史成员
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from indicators import (to_f, sma, macd, recent_high, volume_ratio,
                        is_limit_up, is_broken, trend_up)

def _closes(ctx):
    return [to_f(b['close']) for b in ctx['bars']]

def _board_limit(ctx):
    return 20.0 if ctx['board'] in ('GEM', 'STAR') else 10.0

# ── 1. 弱转强反包 ─────────────────────────────────────────────
def weak_to_strong_reversal(ctx):
    bars = ctx['bars']
    if len(bars) < 6: return None
    y, t = bars[-2], bars[-1]
    board = ctx['board']
    # 昨日炸板/断板
    y_broken = is_broken(y, board)
    y_limit = is_limit_up(y, board)
    if not (y_broken or y_limit):
        return None
    # 今日高开 >2%
    pre = to_f(t['pre_close'])
    if pre <= 0: return None
    gap = (to_f(t['open']) - pre) / pre * 100
    if gap <= 2.0: return None
    # 收盘站上 MA5
    c = _closes(ctx)
    ma5 = sma(c, 5)
    if not ma5 or to_f(t['close']) < ma5: return None
    score = 60 + min(gap * 4, 20) + (15 if y_broken else 5)
    return {
        'score': round(min(score, 100), 1),
        'reason': f"{'昨日炸板' if y_broken else '昨日涨停'}+今日高开{gap:.1f}%+站上MA5",
        'tags': ['反包', '弱转强']
    }

# ── 2. 波浪主升抓取（简化：强势上升 + 回调不破 MA20）──────────
def wave_theory(ctx):
    bars = ctx['bars']
    if len(bars) < 40: return None
    c = _closes(ctx)
    ma20 = sma(c, 20)
    if not ma20: return None
    # 近 20 日涨幅 >15% 且站上 MA20
    if len(c) < 21: return None
    gain = (c[-1] / c[-21] - 1) * 100
    if gain < 15 or c[-1] < ma20: return None
    # 回调幅度不超过 8%（仍在上升通道）
    peak = max(c[-10:])
    drawdown = (peak - c[-1]) / peak * 100
    if drawdown > 8: return None
    return {
        'score': round(min(55 + gain, 95), 1),
        'reason': f"20日涨{gain:.1f}%+站上MA20+回调{drawdown:.1f}%（推动浪结构）",
        'tags': ['波段', '主升']
    }

# ── 3. 缩量倒车接人 ───────────────────────────────────────────
def shrink_pullback(ctx):
    bars = ctx['bars']
    if len(bars) < 25: return None
    c = _closes(ctx)
    ma10, ma20 = sma(c, 10), sma(c, 20)
    if not ma10 or not ma20: return None
    t = bars[-1]
    close = to_f(t['close'])
    # 站上 MA20（上升趋势）
    if close < ma20: return None
    # 回踩 MA10/MA20 附近（±3%）
    near = min(abs(close - ma10), abs(close - ma20)) / close * 100
    if near > 3: return None
    # 缩量：今日成交量 < 5日均量 70%
    vr = volume_ratio(bars, 5)
    if vr is None or vr > 0.7: return None
    return {
        'score': round(70 - near * 3, 1),
        'reason': f"回踩均线{near:.1f}%内+缩量至{vr*100:.0f}%（低吸点）",
        'tags': ['低吸', '回踩']
    }

# ── 4. 放量破局点 ─────────────────────────────────────────────
def volume_breakout(ctx):
    bars = ctx['bars']
    if len(bars) < 25: return None
    t = bars[-1]
    close = to_f(t['close'])
    rh = recent_high(bars, 20)
    if not rh or close <= rh: return None
    vr = volume_ratio(bars, 5)
    if vr is None or vr < 2.0: return None
    gain = (close / rh - 1) * 100
    return {
        'score': round(min(65 + vr * 8, 95), 1),
        'reason': f"突破20日高{rh:.2f}（+{gain:.1f}%）+量比{vr:.1f}",
        'tags': ['突破', '放量']
    }

# ── 5. 低波稳健防御 ───────────────────────────────────────────
def quality_value(ctx):
    bars = ctx['bars']
    if len(bars) < 60: return None
    c = _closes(ctx)
    # 近 60 日波动率 < 3%/日
    rets = [(c[i] / c[i-1] - 1) for i in range(len(c)-59, len(c)) if c[i-1] > 0]
    if not rets: return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    vol = (var ** 0.5) * 100
    if vol > 3.0: return None
    # 成交额 > 5000 万（流动性）
    amt = to_f(bars[-1].get('amount'))
    if amt < 5e7: return None
    # 温和活跃：换手 0.5%~5%
    tr = to_f(bars[-1].get('turnover_rate'))
    if not (0.5 <= tr <= 5): return None
    return {
        'score': round(80 - vol * 8, 1),
        'reason': f"60日波动率{vol:.2f}%+成交额{amt/1e8:.2f}亿+换手{tr:.1f}%",
        'tags': ['防御', '低波']
    }

# ── 6. 主力抢筹（无资金流数据 → 用放量+涨幅代理）─────────────
def main_force_accumulation(ctx):
    bars = ctx['bars']
    if len(bars) < 5: return None
    # 连续 3 日上涨 + 累计涨幅 >10%
    ok = 0
    for b in bars[-3:]:
        if to_f(b.get('pct_chg')) > 0: ok += 1
    if ok < 3: return None
    cum = sum(to_f(b.get('pct_chg')) for b in bars[-3:])
    if cum < 10: return None
    # 放量确认
    vr = volume_ratio(bars, 5)
    if vr is None or vr < 1.3: return None
    c = _closes(ctx)
    ma5 = sma(c, 5)
    if not ma5 or to_f(bars[-1]['close']) < ma5: return None
    return {
        'score': round(min(60 + cum * 1.5, 92), 1),
        'reason': f"3连阳累计+{cum:.1f}%+量比{vr:.1f}+站上MA5（资金介入代理指标）",
        'tags': ['主力', '抢筹'],
        'note': '资金流数据缺失，用连续上涨+放量代理'
    }

# ── 7. 动能双线金叉 ───────────────────────────────────────────
def macd_golden_cross(ctx):
    bars = ctx['bars']
    if len(bars) < 40: return None
    c = _closes(ctx)
    dif, dea, hist = macd(c)
    if dif is None: return None
    # 简化版：DIF 刚上穿 DEA（当前 hist>0 且 DIF>DEA）
    if not (dif > dea): return None
    # 检查 5 日内是否刚金叉
    crossed = False
    for k in range(1, 5):
        d_k, e_k, _ = macd(c[:-k])
        if d_k is not None and d_k <= e_k:
            crossed = True; break
    if not crossed: return None
    return {
        'score': round(min(70 + hist * 10, 92), 1),
        'reason': f"MACD金叉 DIF={dif:.2f} DEA={dea:.2f} 柱={hist:.2f}",
        'tags': ['金叉', '动能']
    }

# ── 8. 多头趋势阵 ─────────────────────────────────────────────
def ma_bullish(ctx):
    bars = ctx['bars']
    if len(bars) < 25: return None
    c = _closes(ctx)
    ma5, ma10, ma20 = sma(c, 5), sma(c, 10), sma(c, 20)
    if not (ma5 and ma10 and ma20): return None
    close = to_f(bars[-1]['close'])
    # 收盘价 > 全部均线，且 MA5 > MA10 > MA20（多头排列）
    if not (close > ma5 > ma10 > ma20): return None
    if not trend_up(c, 20): return None
    spread = (ma5 / ma20 - 1) * 100
    return {
        'score': round(min(72 + spread * 2, 93), 1),
        'reason': f"站上5/10/20全均线+多头排列（MA5较MA20+{spread:.1f}%）",
        'tags': ['趋势', '多头']
    }

# ── 9. 黄金坑伏击（低位 + 超跌反弹）──────────────────────────
def low_rebound_quality(ctx):
    bars = ctx['bars']
    if len(bars) < 60: return None
    c = _closes(ctx)
    hi60 = max(c[-60:])
    lo60 = min(c[-60:])
    close = c[-1]
    if hi60 <= lo60: return None
    pos = (close - lo60) / (hi60 - lo60) * 100   # 位置 0-100
    if pos > 35: return None                     # 必须低位
    # 今日反弹
    if to_f(bars[-1].get('pct_chg')) <= 0: return None
    # 流动性
    if to_f(bars[-1].get('amount')) < 3e7: return None
    return {
        'score': round(75 - pos * 0.5, 1),
        'reason': f"处于60日区间低位{pos:.0f}%+今日反弹{to_f(bars[-1]['pct_chg']):.1f}%",
        'tags': ['低位', '反弹']
    }

# ── 10. 首板打板 ──────────────────────────────────────────────
def first_board_drive(ctx):
    bars = ctx['bars']
    if len(bars) < 3: return None
    y, t = bars[-2], bars[-1]
    board = ctx['board']
    # 昨日未涨停
    if is_limit_up(y, board): return None
    # 今日高开 2%~7%
    pre = to_f(t['pre_close'])
    if pre <= 0: return None
    gap = (to_f(t['open']) - pre) / pre * 100
    if not (2 <= gap <= 7): return None
    # 量比 >3
    vr = volume_ratio(bars, 5)
    if vr is None or vr < 3: return None
    return {
        'score': round(min(60 + gap * 3 + vr * 3, 95), 1),
        'reason': f"昨日未涨停+今日高开{gap:.1f}%+量比{vr:.1f}",
        'tags': ['首板', '打板']
    }

# ── 11-14. ETF 四条（同样逻辑，标的换成 ETF）──────────────────
def etf_trend_takeoff(ctx):
    if ctx['board'] != 'ETF': return None
    return ma_bullish(ctx)

def etf_momentum_rotation(ctx):
    if ctx['board'] != 'ETF': return None
    c = _closes(ctx)
    if len(c) < 21: return None
    g = (c[-1] / c[-21] - 1) * 100
    if g < 8: return None
    return {'score': round(min(65 + g, 95), 1), 'reason': f"20日涨{g:.1f}%（动量最强）", 'tags': ['ETF','动量']}

def etf_cold_reversal(ctx):
    if ctx['board'] != 'ETF': return None
    bars = ctx['bars']
    if len(bars) < 30: return None
    c = _closes(ctx)
    if (c[-1] / max(c[-30:]) - 1) * 100 > -12: return None
    if to_f(bars[-1].get('pct_chg')) <= 0: return None
    return {'score': 70, 'reason': f"30日回撤超12%后今日反弹", 'tags': ['ETF','超跌']}

def etf_bottom_breakout(ctx):
    if ctx['board'] != 'ETF': return None
    bars = ctx['bars']
    if len(bars) < 25: return None
    vr = volume_ratio(bars, 5)
    if vr is None or vr < 1.8: return None
    c = _closes(ctx)
    if c[-1] <= max(c[-20:-1]): return None
    return {'score': 72, 'reason': f"底部放量突破（量比{vr:.1f}）", 'tags': ['ETF','突破']}

# ── 15. 缠论结构买点（简化：底分型 + MA20 向上）──────────────
def chan_structure(ctx):
    bars = ctx['bars']
    if len(bars) < 30: return None
    c = _closes(ctx)
    # 底分型：中间那根 K 线最低
    if len(bars) < 4: return None
    b1, b2, b3 = bars[-3], bars[-2], bars[-1]
    lo1, lo2, lo3 = to_f(b1['low']), to_f(b2['low']), to_f(b3['low'])
    hi2 = to_f(b2['high'])
    is_bottom = lo2 < lo1 and lo2 < lo3 and hi2 > to_f(b1['high']) or hi2 > to_f(b3['high'])
    if not is_bottom: return None
    if not trend_up(c, 20): return None
    return {'score': 68, 'reason': "底分型+MA20上行（缠论结构买点）", 'tags': ['缠论','分型']}

# ── 16. 主升龙头战法（板块内首个涨停 + 换手活跃）──────────────
def sector_leader(ctx):
    info = ctx.get('ll_info')
    if not info: return None
    # 连板数 >= 2 且换手率 5%~20%
    lv = info.get('level') or 0
    if lv < 2: return None
    tr = to_f(ctx['bars'][-1].get('turnover_rate'))
    if not (5 <= tr <= 20): return None
    return {
        'score': round(min(65 + lv * 8, 96), 1),
        'reason': f"{lv}板+换手{tr:.1f}%（强势龙头）",
        'tags': ['龙头','连板']
    }

# ── 17. 主力资金跟庄（量价同步，未过热）──────────────────────
def follow_smart_money(ctx):
    bars = ctx['bars']
    if len(bars) < 10: return None
    t = bars[-1]
    vr = volume_ratio(bars, 5)
    if vr is None or not (1.2 <= vr <= 2.5): return None
    pct = to_f(t.get('pct_chg'))
    if not (1 <= pct <= 7): return None            # 未过热
    tr = to_f(t.get('turnover_rate'))
    if tr > 15: return None
    c = _closes(ctx)
    ma5 = sma(c, 5)
    if not ma5 or c[-1] < ma5: return None
    return {
        'score': round(60 + vr * 8 + pct * 2, 1),
        'reason': f"量比{vr:.1f}+涨{pct:.1f}%+换手{tr:.1f}%（量价同步未过热）",
        'tags': ['跟庄','量价']
    }

# ── 18. 竞价爆量擒妖（缺竞价数据 → 跳过）────────────────────
def auction_breakout(ctx):
    return None   # 需要 09:25 集合竞价数据，当前数据源没有

# ── 注册表 ───────────────────────────────────────────────────
ALL = [
    ('weak_to_strong_reversal', '弱转强反包',       weak_to_strong_reversal),
    ('wave_theory',             '波浪主升抓取',     wave_theory),
    ('shrink_pullback',         '缩量倒车接人',     shrink_pullback),
    ('volume_breakout',         '放量破局点',       volume_breakout),
    ('quality_value',           '低波稳健防御',     quality_value),
    ('main_force_accumulation', '主力抢筹',         main_force_accumulation),
    ('macd_golden_cross',       '动能双线金叉',     macd_golden_cross),
    ('ma_bullish',              '多头趋势阵',       ma_bullish),
    ('low_rebound_quality',     '黄金坑伏击',       low_rebound_quality),
    ('first_board_drive',       '首板打板',         first_board_drive),
    ('etf_trend_takeoff',       'ETF趋势先锋',      etf_trend_takeoff),
    ('etf_momentum_rotation',   'ETF动量强轮动',    etf_momentum_rotation),
    ('etf_cold_reversal',       'ETF极寒反转',      etf_cold_reversal),
    ('etf_bottom_breakout',     'ETF底部抄底',      etf_bottom_breakout),
    ('chan_structure',          '缠论结构买点',     chan_structure),
    ('sector_leader',           '主升龙头战法',     sector_leader),
    ('follow_smart_money',      '主力资金跟庄',     follow_smart_money),
    ('auction_breakout',        '竞价爆量擒妖',     auction_breakout),
]

def run_all(ctx):
    """跑全部策略，返回命中列表"""
    hits = []
    for code, name, fn in ALL:
        try:
            r = fn(ctx)
            if r:
                r['code'] = code
                r['name'] = name
                hits.append(r)
        except Exception as e:
            pass
    hits.sort(key=lambda x: -x['score'])
    return hits
