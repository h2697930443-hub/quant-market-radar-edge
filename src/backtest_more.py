#!/usr/bin/env python3
"""回测增量扩充：保留已有结果，只补缺失交易日，每天跑完即落盘（可断点续跑）

用法：
  python3 src/backtest_more.py 60          # 目标 60 个交易日
  DAY_WORKERS=2 INNER_WORKERS=6 python3 src/backtest_more.py 60
"""
import json, os, sys, time, datetime, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(__file__))
from client import register
import backtest as bt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("BT_OUT") or os.path.join(ROOT, "data", "backtest.json")
LOCK = threading.Lock()

DAY_WORKERS = int(os.environ.get("DAY_WORKERS", "2"))
INNER_WORKERS = int(os.environ.get("INNER_WORKERS", "6"))


def save(days_map, note=""):
    """days_map: date -> run_day dict，合并落盘"""
    days = [days_map[k] for k in sorted(days_map)]
    rows = []
    for d in days:
        for r in d['rows']:
            if r.get('next_pct') is None:
                continue
            rows.append({'date': d['date'], 'symbol': r['symbol'], 'name': r.get('name'),
                         'hit_count': r['hit_count'], 'top_score': r.get('top_score'),
                         'live_score': r.get('live_score'),
                         'hit_scores': r.get('hit_scores'),
                         'next_open': r.get('next_open'), 'next_close': r.get('next_close'),
                         'next_low': r.get('next_low'), 'prev_close': r.get('prev_close'),
                         'fwd_open_close': r.get('fwd_open_close'),
                         'next_pct': r['next_pct'], 'strategies': r.get('strategies') or []})
    out = {'generated_at': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
           'days': len(days), 'note': note,
           'summary': bt.summarize(days),
           'detail': [{'date': d['date'], 'pool': d['pool'], 'scored': d['scored']} for d in days],
           'rows': rows}
    tmp = OUT + ".tmp"
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    return out


def main(target, end_date=None):
    # 目标日期列表（以 end_date 为终点往前数 target 个工作日）
    today = datetime.date.fromisoformat(end_date) if end_date else datetime.date.today()
    dates, d = [], today - datetime.timedelta(days=1)
    while len(dates) < target:
        if d.weekday() < 5:
            dates.append(d.isoformat())
        d -= datetime.timedelta(days=1)
    dates.reverse()

    days_map = {}
    if os.path.exists(OUT) and not os.environ.get("FRESH") == "1":
        old = json.load(open(OUT, encoding='utf-8'))
        old_detail = {x['date']: x for x in old.get('detail', [])}
        by_date = {}
        for r in old.get('rows', []):
            by_date.setdefault(r['date'], []).append(r)
        # 用旧明细重建 days_map（只保留目标范围内且确实有数据的日期）
        for ds in dates:
            if ds not in old_detail:
                continue
            det = old_detail[ds]
            rows = []
            for r in by_date.get(ds, []):
                rows.append({'symbol': r['symbol'], 'name': r.get('name'),
                             'hit_count': r['hit_count'], 'top_score': r.get('top_score'),
                             'live_score': r.get('live_score'),
                             'hit_scores': r.get('hit_scores'),
                             'next_open': r.get('next_open'), 'next_close': r.get('next_close'),
                             'next_low': r.get('next_low'), 'prev_close': r.get('prev_close'),
                             'fwd_open_close': r.get('fwd_open_close'),
                         'fwd_open_close': r.get('fwd_open_close'),
                         'hit_scores': r.get('hit_scores'),
                             'strategies': r.get('strategies') or [],
                             'next_pct': r['next_pct'], 'next_date': None})
            days_map[ds] = {'date': ds, 'pool': det.get('pool'), 'scored': det.get('scored'),
                            'rows': rows}
        print(f"已有 {len(days_map)} 天可复用，rows={sum(len(v['rows']) for v in days_map.values())}")

    force = os.environ.get("FORCE") == "1"
    if force:
        days_map = {k: v for k, v in days_map.items() if k in dates}
        print("FORCE=1 全部重算")
    missing = [ds for ds in dates if force or ds not in days_map]
    print(f"目标 {len(dates)} 天，需补 {len(missing)} 天（{missing[0] if missing else '-'} ~ {missing[-1] if missing else '-'}）")

    tok, info = register()
    if not tok:
        print("REGISTER FAILED:", info)
        sys.exit(1)
    print("账号:", info)

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=DAY_WORKERS) as pool:
        futs = {pool.submit(bt.run_day, tok, ds, INNER_WORKERS): ds for ds in missing}
        for f in as_completed(futs):
            ds = futs[f]
            done += 1
            try:
                r = f.result()
            except Exception as e:
                print(f"  {ds} 失败: {e}")
                continue
            if not r:
                print(f"  {ds} 无数据")
                continue
            with LOCK:
                days_map[ds] = r
                out = save(days_map)
            avg_el = (time.time() - t0) / done
            print(f"  [{done}/{len(missing)}] {ds} 池 {r['pool']:>3} 评分 {r['scored']:>3} "
                  f"→ 累计 {out['days']} 天 {len(out['rows'])} 行  ({time.time()-t0:.0f}s, "
                  f"均 {avg_el:.0f}s/天, 余约 {avg_el*(len(missing)-done)/60:.0f} 分)", flush=True)

    out = save(days_map, note=f"expanded to {target} weekdays"
               + (f" ending {end_date}" if end_date else ""))
    print(f"\n完成：{out['days']} 天，{len(out['rows'])} 行 -> {OUT}")
    for k in sorted(out['summary']):
        v = out['summary'][k]
        if not v:
            continue
        print(f"  共振{k}条  n={v['n']:>4}  均涨 {v['avg']:+.2f}%  胜率 {v['win_rate']:.1f}%  中位 {v['median']:+.2f}%")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    end = sys.argv[2] if len(sys.argv) > 2 else None
    main(n, end_date=end)
