#!/usr/bin/env python3
"""竞价爆量擒妖 —— 第 18 条策略的实现（原版因为缺竞价数据一直没做）

规则（来自 biaogecaijing 的策略描述）：
  仅限沪深主板 10cm；T-1 二连板，T 日真实 09:25 集合竞价额放大
  且开盘涨幅落在 [1%, 7%]

现在的实现方式：
  · T-1 二连板名单 ← /api/v1/limit-ladder（level == 2）
  · 09:25 竞价数据 ← 腾讯实时行情（那一刻的价格 = 竞价成交价，成交量 = 竞价量）
  · 竞价量比      = 竞价成交量 / 前一日成交量
  · 开盘涨幅      = (竞价价 - 昨收) / 昨收 * 100

用法（必须在交易日 09:25-09:30 之间跑）：
  python3 src/auction.py
  python3 src/auction.py --min-ratio 3 --gap-min 1 --gap-max 7
"""
import sys, os, json, datetime, argparse
sys.path.insert(0, os.path.dirname(__file__))
from client import register, get
import realtime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "auction.json")


def two_board_list(tok, trade_date=None):
    """拿 T-1 的二连板名单"""
    path = "/api/v1/limit-ladder" + (f"?trade_date={trade_date}" if trade_date else "")
    d = get(path, tok)
    ld = (d or {}).get("data") or {}
    items = ld.get("items") or []
    out = []
    for x in items:
        if (x.get("level") or 0) != 2:
            continue
        if x.get("board") != "MAIN":       # 只要主板 10cm
            continue
        if x.get("is_st"):
            continue
        out.append({
            "symbol": x.get("symbol"),
            "name": x.get("name"),
            "close": x.get("close"),
            "pct_chg": x.get("pct_chg"),
            "turnover": x.get("turnover_rate"),
        })
    return out, ld.get("trade_date")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-ratio", type=float, default=3.0, help="竞价量比下限")
    ap.add_argument("--gap-min", type=float, default=1.0, help="开盘涨幅下限 %%")
    ap.add_argument("--gap-max", type=float, default=7.0, help="开盘涨幅上限 %%")
    ap.add_argument("--date", default=None, help="T-1 交易日，默认用接口最新")
    ap.add_argument("--dry", action="store_true", help="只打印不落盘")
    args = ap.parse_args()

    tok, info = register()
    if not tok:
        print("REGISTER FAILED"); return 1

    pool, t1_date = two_board_list(tok, args.date)
    print(f"T-1 二连板（主板、非ST）: {len(pool)} 只   日期 {t1_date}")
    if not pool:
        print("无候选池"); return 1

    qs = realtime.quote([p["symbol"] for p in pool])
    qmap = {}
    for q in qs:
        c = q["code"]
        key = c + (".SH" if c.startswith("6") else ".SZ")
        qmap[key] = q

    hits = []
    for p in pool:
        q = qmap.get(p["symbol"])
        if not q or not q["prev_close"]:
            continue
        # 竞价价 = 此刻的现价（09:25 时就是竞价成交价）
        auction_price = q["price"]
        prev_close = q["prev_close"]
        gap = (auction_price - prev_close) / prev_close * 100
        # 竞价量比：这一刻的成交量 / T-1 全天成交量
        # 注意：q["volume"] 在 09:25 是竞价量（单位手）
        t1_vol = p.get("close")  # 占位，稍后覆盖
        # 用 T-1 的成交量需要另取，这里先用当日累计量做近似
        vol_now = q["volume"]
        ratio = None
        # 尝试从实时数据里反推 T-1 量：腾讯不直接给昨日成交量，用换手率推算不可靠
        # 这里 ratio 用「竞价量 / 5日均量」需要历史日线，改用日线接口
        try:
            from client import get as cget
            dd = cget(f"/api/v1/market-data/quotes/daily?symbol={p['symbol']}&limit=6", tok)
            bars = ((dd or {}).get("data") or {}).get("bars") or []
            if len(bars) >= 2:
                prev_bar = bars[-2] if bars[-1]["trade_date"] > (t1_date or "") else bars[-1]
                prev_vol = float(prev_bar.get("volume") or 0)
                if prev_vol > 0:
                    ratio = vol_now / (prev_vol / 100)   # volume 单位对齐（日线是股，实时是手）
        except Exception:
            pass

        row = {
            "symbol": p["symbol"], "name": p["name"],
            "prev_close": prev_close, "auction_price": auction_price,
            "gap_pct": round(gap, 2),
            "auction_vol": vol_now,
            "vol_ratio": round(ratio, 2) if ratio else None,
            "limit_up": q["limit_up"],
            "exec": q["exec"],
            "hit": False, "why": "",
        }
        # 判定
        reasons = []
        if not (args.gap_min <= gap <= args.gap_max):
            reasons.append(f"涨幅{gap:+.2f}%不在[{args.gap_min},{args.gap_max}]")
        if ratio is None:
            reasons.append("量比算不出")
        elif ratio < args.min_ratio:
            reasons.append(f"量比{ratio:.1f}<{args.min_ratio}")
        if reasons:
            row["why"] = "；".join(reasons)
        else:
            row["hit"] = True
            row["why"] = f"量比{ratio:.1f} + 涨幅{gap:+.2f}%"
        hits.append(row)

    hits.sort(key=lambda x: (-int(x["hit"]), -(x["vol_ratio"] or 0)))
    got = [h for h in hits if h["hit"]]

    print(f"\n{'='*70}")
    print(f"竞价爆量擒妖  T-1={t1_date}  行情时间={qs[0]['time'] if qs else '?'}")
    print(f"条件：T-1 二连板 + 竞价量比≥{args.min_ratio} + 涨幅[{args.gap_min}%,{args.gap_max}%]")
    print(f"{'='*70}")
    if got:
        for h in got:
            print(f"  ✅ {h['symbol']} {h['name']:<8} 竞价{h['auction_price']:>7.2f} "
                  f"涨幅{h['gap_pct']:>+6.2f}%  量比{h['vol_ratio']:>5.2f}  可执行:{h['exec']}")
    else:
        print("  今日无命中")
    if len(got) < len(hits):
        print(f"\n  未命中 {len(hits)-len(got)} 只：")
        for h in hits:
            if not h["hit"]:
                print(f"    · {h['symbol']} {h['name']:<8} {h['why']}")

    if not args.dry:
        payload = {
            "generated_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "t1_date": t1_date,
            "quote_time": qs[0]["time"] if qs else "",
            "params": {"min_ratio": args.min_ratio, "gap_min": args.gap_min, "gap_max": args.gap_max},
            "pool": len(pool), "hit": len(got),
            "items": hits,
        }
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        json.dump(payload, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"\n  -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
