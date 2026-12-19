#!/usr/bin/env python3
"""明日选股预判 v2 —— 支持分层扫描（P0 涨停池 / P1 全市场）

用法:
  python3 picks.py              # P0：涨停池 + 龙虎榜（快，~3 分钟）
  python3 picks.py --full       # P1：全市场 5388 只（慢，~40 分钟）
  python3 picks.py --limit 100  # 限制数量（测试用）
"""
import json, sys, os, time, datetime
sys.path.insert(0, os.path.dirname(__file__))
from client import register, get
import strategies

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "picks.json")
UNIV = os.path.join(ROOT, "data", "universe.json")
CACHE = os.path.join(ROOT, "data", "bars_cache")
os.makedirs(CACHE, exist_ok=True)

def fetch_bars(tok, symbol, limit=120, use_cache=True):
    """带本地缓存的日线获取（当日内复用）"""
    today = datetime.date.today().isoformat()
    cf = os.path.join(CACHE, f"{symbol.replace('.','_')}_{today}.json")
    if use_cache and os.path.exists(cf):
        try:
            return json.load(open(cf))
        except Exception:
            pass
    d = get(f"/api/v1/market-data/quotes/daily?symbol={symbol}&limit={limit}", tok)
    bars = ((d or {}).get('data') or {}).get('bars') or []
    if bars and use_cache:
        try:
            json.dump(bars, open(cf, 'w'))
        except Exception:
            pass
    return bars

def build_pool(tok, mode='P0', limit=None):
    codes = {}
    # 涨停池
    ll = get("/api/v1/limit-ladder", tok)
    ld = (ll or {}).get('data') or {}
    items = ld.get('items') or []
    for x in items:
        codes[x['symbol']] = {
            'name': x.get('name'), 'level': x.get('level'),
            'board': x.get('board') or 'MAIN', 'source': 'limit_up',
            'pct_chg': x.get('pct_chg'), 'close': x.get('close'),
        }
    # 龙虎榜
    dt = get("/api/v1/dragon-tiger", tok)
    for x in ((dt or {}).get('data', {}).get('items') or []):
        c = str(x.get('stock_code') or '').strip()
        if not c: continue
        if '.' not in c:
            if c.startswith('6'): c += '.SH'
            elif c.startswith(('0','3')): c += '.SZ'
        if c not in codes:
            codes[c] = {'name': x.get('stock_name'), 'level': None,
                        'board': 'MAIN', 'source': 'dragon_tiger',
                        'pct_chg': float(x.get('change_pct') or 0), 'close': None}

    if mode == 'FULL' and os.path.exists(UNIV):
        u = json.load(open(UNIV))
        for s in u['symbols']:
            if s not in codes:
                codes[s] = {'name': '', 'level': None, 'board': 'MAIN', 'source': 'universe', 'pct_chg': None, 'close': None}
        print(f"全市场池: {len(codes)} 只")

    syms = list(codes.keys())
    if limit: syms = syms[:limit]
    return codes, syms, ld.get('trade_date')

def main():
    args = sys.argv[1:]
    mode = 'FULL' if '--full' in args else 'P0'
    limit = None
    if '--limit' in args:
        try: limit = int(args[args.index('--limit')+1])
        except Exception: pass

    tok, info = register()
    if not tok:
        print("REGISTER FAILED"); sys.exit(1)
    print(f"账号: {info}  模式: {mode}")

    codes, syms, trade_date = build_pool(tok, mode, limit)
    print(f"候选池: {len(syms)} 只  日期: {trade_date}")

    results = []
    t0 = time.time()
    skip = 0
    for i, sym in enumerate(syms, 1):
        bars = fetch_bars(tok, sym)
        if len(bars) < 30:
            skip += 1
            continue
        info_x = codes.get(sym, {})
        board = info_x.get('board') or 'MAIN'
        # ETF 判断
        if sym.startswith(('51','58','15','16','159','512','513','515','588')):
            board = 'ETF'
        ctx = {
            'symbol': sym,
            'name': info_x.get('name') or '',
            'bars': bars,
            'board': board,
            'is_st': False,
            'today': bars[-1],
            'll_info': {'level': info_x.get('level')} if info_x.get('level') else None,
        }
        hits = strategies.run_all(ctx)
        if hits:
            results.append({
                'symbol': sym,
                'name': ctx['name'],
                'board': board,
                'level': info_x.get('level'),
                'source': info_x.get('source'),
                'pct_chg': float(bars[-1].get('pct_chg') or 0),
                'close': float(bars[-1].get('close') or 0),
                'turnover': bars[-1].get('turnover_rate'),
                'amount': bars[-1].get('amount'),
                'hits': hits,
                'top_strategy': hits[0]['name'],
                'top_score': hits[0]['score'],
            })
        if i % 50 == 0:
            el = time.time() - t0
            rate = i / el if el else 0
            eta = (len(syms) - i) / rate if rate else 0
            print(f"  {i}/{len(syms)}  命中 {len(results)}  {el:.0f}s  预计还需 {eta:.0f}s")
        time.sleep(0.10)

    results.sort(key=lambda x: -x['top_score'])
    out = {
        'trade_date': trade_date,
        'generated_at': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        'mode': mode,
        'pool_size': len(syms),
        'skipped': skip,
        'hit_count': len(results),
        'results': results,
    }
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"\n✅ 命中 {len(results)} 只 / 池 {len(syms)} 只（跳过 {skip}）  耗时 {time.time()-t0:.0f}s")
    print(f"保存 -> {OUT}")
    print("\n=== TOP 15 ===")
    for r in results[:15]:
        lv = f"{r['level']}板" if r.get('level') else "  —"
        print(f"  {r['symbol']} {r['name'] or '?':<8} {lv:>4} {r['top_score']:>5.1f}  {r['top_strategy']}")

if __name__ == "__main__":
    main()
