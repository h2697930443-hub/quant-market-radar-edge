#!/usr/bin/env python3
"""拉取全部市场数据，输出 data/snapshot.json"""
import json, sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
from client import register, get

ENDPOINTS = {
    "limit_ladder": "/api/v1/limit-ladder",
    "dragon_tiger": "/api/v1/dragon-tiger",
    "breadth": "/api/v1/market-data/breadth",
    "concepts": "/api/v1/concepts",
    "industries": "/api/v1/industries",
    "strategies": "/api/v1/strategies",
}

def main():
    out_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.makedirs(out_dir, exist_ok=True)
    tok, info = register()
    if not tok:
        print("REGISTER FAILED:", info); sys.exit(1)
    print(f"registered: {info}")
    snap = {"collected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "account": info, "data": {}}
    for name, ep in ENDPOINTS.items():
        t0 = time.time()
        d = get(ep, tok)
        ok = d is not None
        size = len(json.dumps(d, ensure_ascii=False)) if ok else 0
        print(f"  {name:16s} {ep:42s} {'OK' if ok else 'FAIL':5s} {size:>8d}B {time.time()-t0:.1f}s")
        snap["data"][name] = d
        time.sleep(0.4)
    p = os.path.join(out_dir, "snapshot.json")
    json.dump(snap, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"\nsaved -> {p}  ({os.path.getsize(p)//1024} KB)")
    # 摘要
    ld = snap["data"].get("limit_ladder") or {}
    dd = (ld.get("data") or {}) if isinstance(ld, dict) else {}
    if dd:
        print(f"\n连板天梯: 涨停 {dd.get('limit_up_count')} / 最高 {dd.get('highest_level')} 板 / 日期 {dd.get('trade_date')}")
    dt = snap["data"].get("dragon_tiger") or {}
    dtd = (dt.get("data") or {}) if isinstance(dt, dict) else {}
    if dtd:
        print(f"龙虎榜: {len(dtd.get('items') or [])} 条 / 净买 {dtd.get('total_net_buy')}")

if __name__ == "__main__":
    main()
