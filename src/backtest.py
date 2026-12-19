#!/usr/bin/env python3
"""回测：用历史某日的涨停池跑策略，检验次日实际表现

方法：
  1. 取历史日期 D 的涨停池（limit-ladder?trade_date=D）
  2. 对每只票，用截至 D 的日线跑策略
  3. 看 D+1 的实际涨幅，统计命中股的次日表现
"""
import json, os, sys, time, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(__file__))
from client import register, get
import strategies
import strategy_weights


# ---- 与 picks_parallel 完全一致的加权打分（用于阈值标定） ----
GROUP_AGGRESSIVE = {
    '弱转强反包', '首板打板', '主力抢筹', '多头趋势阵',
    '放量破局点', '主升龙头战法', '动能双线金叉', '波浪主升抓取',
    '缠论结构买点', '主力资金跟庄', '竞价爆量擒妖',
}
GROUP_DEFENSIVE = {'低波稳健防御', '黄金坑伏击', '缩量倒车接人'}
GROUP_ETF = {'ETF趋势先锋', 'ETF动量强轮动', 'ETF极寒反转', 'ETF底部抄底'}


# 高度相关的策略对（Jaccard 共现 ≥0.40，2026-11-21 用 4,450 条样本算出来的）
# 多头趋势阵 × 波浪主升抓取 = 0.57；主升龙头战法 × 弱转强反包 = 0.40
CLUSTERS = [{"多头趋势阵", "波浪主升抓取"}, {"主升龙头战法", "弱转强反包"}]


def _cluster(name):
    for i, c in enumerate(CLUSTERS):
        if name in c:
            return f"C{i}"
    return name


def _classify(name):
    if name in GROUP_AGGRESSIVE: return 'aggr'
    if name in GROUP_DEFENSIVE: return 'def'
    if name in GROUP_ETF: return 'etf'
    return 'other'


def live_score(hits, W):
    """复刻 picks_parallel 的加权主分数：weighted = score*weight/1.5；组内 0.75/0.25 加权；主分取 aggr 优先"""
    if not hits:
        return None
    hs = []
    for h in hits:
        w = W.get(h['name'], 1.0)
        hs.append({**h, 'weighted': h['score'] * w / 1.5, 'group': _classify(h['name'])})
    # 簇内去重：同一簇的近似重复策略只保留分数最高的那条
    best = {}
    for h in hs:
        c = _cluster(h['name'])
        if c not in best or h['weighted'] > best[c]['weighted']:
            best[c] = h
    hs = sorted(best.values(), key=lambda x: -x['weighted'])

    def group_score(g):
        ws = [h['weighted'] for h in hs if h['group'] == g]
        if not ws: return None
        return round(min(ws[0], 100), 1)

    aggr, dfns, etf = group_score('aggr'), group_score('def'), group_score('etf')
    primary = aggr if aggr is not None else (etf if etf is not None else dfns)
    return primary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "backtest.json")
WEIGHTS = strategy_weights.load()


def _fwd_open_close(full, idx, horizons=(1, 3, 5, 10)):
    """次日开盘价买入，持有到第 h 个交易日收盘的收益率（%）"""
    if idx is None or idx + 1 >= len(full):
        return None
    try:
        entry = float(full[idx + 1].get('open') or 0)
    except Exception:
        return None
    if entry <= 0:
        return None
    out = {}
    for h in horizons:
        j = idx + h
        if j >= len(full):
            continue
        try:
            out[str(h)] = round((float(full[j].get('close') or 0) / entry - 1) * 100, 3)
        except Exception:
            pass
    return out or None

def get_bars_until(tok, sym, date, limit=300):
    """拿到指定日期为止的日线（升序）"""
    d = get(f"/api/v1/market-data/quotes/daily?symbol={sym}&limit={limit}", tok)
    bars = ((d or {}).get('data') or {}).get('bars') or []
    out = [b for b in bars if b['trade_date'] <= date]
    return out, bars

def run_day(tok, date, workers=8):
    """回测单个交易日"""
    ll = get(f"/api/v1/limit-ladder?trade_date={date}", tok)
    ld = (ll or {}).get('data') or {}
    items = ld.get('items') or []
    if not items:
        return None
    syms = [x['symbol'] for x in items]
    ll_map = {x['symbol']: x for x in items}

    def work(sym):
        bars_all, full = get_bars_until(tok, sym, date)
        if len(bars_all) < 30:
            return None
        # 找 D+1 的实际表现
        idx = None
        for i, b in enumerate(full):
            if b['trade_date'] == date:
                idx = i; break
        nxt = full[idx+1] if (idx is not None and idx+1 < len(full)) else None
        ix = ll_map.get(sym, {})
        board = ix.get('board') or 'MAIN'
        ctx = {'symbol': sym, 'name': ix.get('name') or '', 'bars': bars_all,
               'board': board, 'is_st': ix.get('is_st') or False,
               'today': bars_all[-1],
               'll_info': ix}
        hits = strategies.run_all(ctx)
        return {
            'symbol': sym, 'name': ix.get('name'),
            'hit_count': len(hits),
            'top_score': hits[0]['score'] if hits else None,
            'strategies': [h['name'] for h in hits],
            'hit_scores': [{'name': h['name'], 'score': h['score']} for h in hits],
            'live_score': live_score(hits, WEIGHTS),
            'next_pct': float(nxt.get('pct_chg') or 0) if nxt else None,
            'next_date': nxt['trade_date'] if nxt else None,
            # 执行可行性：次日能否买进、开盘到收盘的真实收益
            'next_open': float(nxt.get('open') or 0) if nxt else None,
            'next_close': float(nxt.get('close') or 0) if nxt else None,
            'next_low': float(nxt.get('low') or 0) if nxt else None,
            'next_high': float(nxt.get('high') or 0) if nxt else None,
            'prev_close': float(bars_all[-1].get('close') or 0) if bars_all else None,
            # 次日开盘买入、持有到第 N 个交易日收盘（真实执行口径）
            'fwd_open_close': _fwd_open_close(full, idx),
        }

    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(work, s) for s in syms]
        for f in as_completed(futs):
            try:
                r = f.result()
                if r: rows.append(r)
            except Exception:
                pass
    return {'date': date, 'pool': len(syms), 'scored': len(rows), 'rows': rows}

def summarize(days):
    """统计各共振档位的次日表现"""
    buckets = {0: [], 1: [], 2: [], 3: [], 4: []}
    for d in days:
        if not d: continue
        for r in d['rows']:
            if r['next_pct'] is None: continue
            k = min(r['hit_count'], 4)
            buckets[k].append(r['next_pct'])
    out = {}
    for k, v in buckets.items():
        if not v: 
            out[k] = None; continue
        wins = sum(1 for x in v if x > 0)
        out[k] = {
            'n': len(v),
            'avg': round(sum(v)/len(v), 3),
            'win_rate': round(wins/len(v)*100, 1),
            'median': round(sorted(v)[len(v)//2], 3),
        }
    return out

def main(n_days=10):
    tok, info = register()
    if not tok:
        print("REGISTER FAILED"); sys.exit(1)
    print(f"账号: {info}")

    # 生成历史交易日列表
    today = datetime.date.today()
    dates = []
    d = today - datetime.timedelta(days=1)
    while len(dates) < n_days:
        if d.weekday() < 5:
            dates.append(d.isoformat())
        d -= datetime.timedelta(days=1)
    dates.reverse()

    days = []
    t0 = time.time()
    for ds in dates:
        r = run_day(tok, ds)
        if r:
            days.append(r)
            print(f"  {ds}  池 {r['pool']:>3}  评分 {r['scored']:>3}  ({time.time()-t0:.0f}s)")
        time.sleep(0.3)

    summ = summarize(days)
    # 保存全部明细（供交叉分析）
    all_rows = []
    for d in days:
        if not d: continue
        for r in d['rows']:
            if r.get('next_pct') is None: continue
            all_rows.append({
                'date': d['date'], 'symbol': r['symbol'], 'name': r.get('name'),
                'hit_count': r['hit_count'], 'top_score': r.get('top_score'),
                'next_pct': r['next_pct'], 'strategies': r.get('strategies') or [],
            })
    out = {'generated_at': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
           'days': len(days), 'summary': summ,
           'detail': [{'date': d['date'], 'pool': d['pool'], 'scored': d['scored']} for d in days],
           'rows': all_rows}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print("\n=== 按命中策略数分组的次日表现 ===")
    print(f"{'命中策略数':<12} {'样本':>6} {'次日均涨':>10} {'胜率':>8} {'中位':>8}")
    for k in sorted(summ.keys()):
        v = summ[k]
        if not v: continue
        label = f"{k}条" if k < 4 else "4条+"
        print(f"{label:<12} {v['n']:>6} {v['avg']:>+9.2f}% {v['win_rate']:>7.1f}% {v['median']:>+7.2f}%")
    # 交叉分析：命中数 × 评分档
    print("\n=== 交叉分析：命中数 × 评分档 ===")
    all_rows = []
    for d in days:
        if not d: continue
        for r in d['rows']:
            if r.get('next_pct') is None or r.get('top_score') is None: continue
            all_rows.append(r)
    score_bands = [(0, 70, '<70'), (70, 80, '70-80'), (80, 85, '80-85'),
                   (85, 90, '85-90'), (90, 200, '>=90')]
    hit_groups = [(1, 1, '1条'), (2, 2, '2条'), (3, 99, '3条+')]
    print(f"{'命中':<6} {'评分档':<8} {'样本':>6} {'次日均涨':>10} {'胜率':>8} {'中位':>8}")
    for lo, hi, hl in hit_groups:
        for slo, shi, sl in score_bands:
            v = [r['next_pct'] for r in all_rows
                 if lo <= r['hit_count'] <= hi and slo <= r['top_score'] < shi]
            if len(v) < 5: continue
            wins = sum(1 for x in v if x > 0)
            med = sorted(v)[len(v)//2]
            print(f"{hl:<6} {sl:<8} {len(v):>6} {sum(v)/len(v):>+9.2f}% {wins/len(v)*100:>7.1f}% {med:>+7.2f}%")

    # 按策略单独统计
    print("\n=== 单策略次日表现（只算该策略命中的）===")
    from collections import defaultdict
    st = defaultdict(list)
    for r in all_rows:
        for sname in (r.get('strategies') or []):
            st[sname].append(r['next_pct'])
    rows_st = []
    for name, v in st.items():
        if len(v) < 20: continue
        wins = sum(1 for x in v if x > 0)
        rows_st.append((name, len(v), sum(v)/len(v), wins/len(v)*100, sorted(v)[len(v)//2]))
    rows_st.sort(key=lambda x: -x[2])
    print(f"{'策略':<14} {'样本':>6} {'次日均涨':>10} {'胜率':>8} {'中位':>8}")
    for name, n, avg, wr, med in rows_st:
        print(f"{name:<14} {n:>6} {avg:>+9.2f}% {wr:>7.1f}% {med:>+7.2f}%")

    print(f"\n保存 -> {OUT}")

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    main(n)
