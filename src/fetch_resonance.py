#!/usr/bin/env python3
"""拉取 biaogecaijing 的「共振标的」数据，作为外部交叉验证信号

接口：GET /api/v1/strategies/resonance   免费可用（无需 strategy:manage）
返回：{"actual_trade_date": "...", "items": [{symbol,name,pct_chg,strategy_count,selected_by_strategies}]}

注意：
- 日期由服务端决定（实测锁在某个交易日），不随请求参数变化
- 每个策略最多返回 100 条，因此 items 总数 = 策略数 × 100
- 这些策略是**平台其他用户的自定义策略**，不是官方 18 条系统策略
- 用法：strategy_count 越高 = 越多独立策略同时选中，作为「外部共识」信号
"""
import json, sys, os, datetime
sys.path.insert(0, os.path.dirname(__file__))
from client import register, _req

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "resonance.json")


def main():
    tok, info = register()
    if not tok:
        print("REGISTER FAILED")
        return 1
    st, raw = _req("/api/v1/strategies/resonance", token=tok)
    if st != 200:
        print(f"HTTP {st}: {raw[:150]}")
        return 1
    d = json.loads(raw)
    data = d.get("data") or {}
    items = data.get("items") or []
    trade_date = data.get("actual_trade_date")

    # 精简：只留需要的字段，按 strategy_count 降序
    slim = []
    for it in items:
        slim.append({
            "symbol": it.get("symbol"),
            "name": it.get("name"),
            "pct_chg": it.get("pct_chg"),
            "strategy_count": it.get("strategy_count") or 0,
            "strategies": (it.get("selected_by_strategies") or [])[:20],
        })
    slim.sort(key=lambda x: -x["strategy_count"])

    # 高共振分级（不同独立策略同时选中）
    buckets = {"ge8": 0, "ge5": 0, "ge3": 0}
    for x in slim:
        c = x["strategy_count"]
        if c >= 8: buckets["ge8"] += 1
        if c >= 5: buckets["ge5"] += 1
        if c >= 3: buckets["ge3"] += 1

    out = {
        "fetched_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "source_trade_date": trade_date,
        "total": len(slim),
        "distinct_strategies": len({s for x in slim for s in x["strategies"]}),
        "buckets": buckets,
        "items": slim,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"✅ 共振标的 {len(slim)} 只  源日期 {trade_date}")
    print(f"   ≥8 条命中 {buckets['ge8']} 只 / ≥5 条 {buckets['ge5']} 只 / ≥3 条 {buckets['ge3']} 只")
    print(f"   涉及策略 {out['distinct_strategies']} 个")
    print(f"   -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
