#!/usr/bin/env python3
"""从回测样本标定选股评分阈值 —— 不拍脑袋，阈值从数据里挑

思路：
  回测的 live_score 和线上 picks 主分数是同一套加权算法（backtest.live_score 复刻
  picks_parallel）。所以「评分≥T 的股票次日表现」可以直接从回测里算出来，
  再拿这个结论去决定线上页面该把线划在哪里。

  A 级线：在 n≥300 的候选阈值里，取 avg × 胜率 最高的那一档
  B 级线：A 线 - 10（做成三档：A / B / C，C 只备查不上主榜）
  每档的样本数、次日均涨、胜率、日均只数都写进 grades.json，页面直接引用

输出 data/grades.json
"""
import json, os, statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BT = os.path.join(ROOT, "data", "backtest.json")
OUT = os.path.join(ROOT, "data", "grades.json")

MIN_N = 300


def curve(rows, days):
    out = []
    for T in range(35, 76):
        v = [r["next_pct"] for r in rows if (r.get("live_score") or 0) >= T]
        if len(v) < MIN_N:
            continue
        avg = sum(v) / len(v)
        wr = sum(1 for x in v if x > 0) / len(v) * 100
        out.append({"T": T, "n": len(v), "avg": round(avg, 3), "win": round(wr, 1),
                    "med": round(statistics.median(v), 3),
                    "per_day": round(len(v) / days, 2)})
    return out


def main():
    d = json.load(open(BT, encoding="utf-8"))
    rows = [r for r in d["rows"]
            if r.get("live_score") is not None and r.get("next_pct") is not None]
    days = len({r["date"] for r in rows})
    cur = curve(rows, days)
    if not cur:
        print("样本不足，无法标定")
        return

    best = max(cur, key=lambda x: x["avg"] * x["win"])
    b_line = max(35, best["T"] - 10)   # 三档：A / B / C

    # 兜底：若最优阈值高于 B 线太多，A 线不低于 B 线 + 5
    a_line = max(best["T"], b_line + 5)
    avail = sorted(c["T"] for c in cur)          # 阈值必须落在实际算出来的点上
    a_line = max(t for t in avail if t <= a_line) if a_line >= avail[0] else avail[0]
    b_line = max(t for t in avail if t <= b_line) if b_line >= avail[0] else avail[0]
    if a_line <= b_line:
        a_line = max(t for t in avail if t > b_line) if any(t > b_line for t in avail) else b_line

    def band(lo, hi=None):
        v = [r["next_pct"] for r in rows
             if (r.get("live_score") or 0) >= lo and (hi is None or (r.get("live_score") or 0) < hi)]
        if not v:
            return {"n": 0, "avg": None, "win": None, "per_day": 0}
        return {"n": len(v), "avg": round(sum(v) / len(v), 3),
                "win": round(sum(1 for x in v if x > 0) / len(v) * 100, 1),
                "per_day": round(len(v) / days, 2)}

    # 每天 A 级有多少只 —— 日均会掩盖波动，给出区间
    from collections import Counter
    per_day_cnt = Counter()
    for r in rows:
        if (r.get("live_score") or 0) >= a_line:
            per_day_cnt[r["date"]] += 1
    counts = [per_day_cnt.get(ds, 0) for ds in sorted({r["date"] for r in rows})]
    a_hist = {"min": min(counts), "max": max(counts),
              "median": statistics.median(counts),
              "zero_days": sum(1 for c in counts if c == 0),
              "days": len(counts)}

    a_band, b_band, c_band = band(a_line), band(b_line, a_line), band(0, b_line)
    base = [r["next_pct"] for r in rows if (r.get("live_score") or 0) < b_line]
    base_avg = round(sum(base) / len(base), 3) if base else None
    base_win = round(sum(1 for x in base if x > 0) / len(base) * 100, 1) if base else None

    out = {
        "computed_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "source_days": days,
        "source_rows": len(rows),
        "a_line": a_line,
        "b_line": b_line,
        "a_stats": a_band,
        "b_stats": b_band,
        "c_stats": c_band,
        "a_cum": next((c for c in cur if c["T"] == a_line), None),
        "b_cum": next((c for c in cur if c["T"] == b_line), None),
        "below_b": {"n": len(base), "avg": base_avg, "win": base_win},
        "curve": cur,
        "a_per_day_hist": a_hist,
    }
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"标定完成（{days} 天 / {len(rows)} 样本）")
    for tag, st, line in (("A 级", a_band, a_line), ("B 级", b_band, b_line), ("C 级", c_band, None)):
        print(f"  {tag}线{'≥'+str(line) if line else '<'+str(b_line):<6} n={st['n']:>4}  "
              f"均{st['avg'] if st['avg'] is not None else 0:+.2f}%  胜{st['win'] or 0:.1f}%  "
              f"日均 {st['per_day']} 只")
    print(f"  A 级每日只数分布：中位 {a_hist['median']:.0f}，区间 {a_hist['min']}–{a_hist['max']}，"
          f"{a_hist['zero_days']}/{a_hist['days']} 天为 0")
    print(f"  -> {OUT}")


if __name__ == "__main__":
    main()
