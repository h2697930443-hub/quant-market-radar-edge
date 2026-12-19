#!/usr/bin/env python3
"""实时行情 + 可执行性判断

数据源：腾讯行情 http://qt.gtimg.cn/q=sz002685 （免费、无需 key、有买卖五档）

为什么需要这个：
  回测显示「评分高的票次日平均 +3.15%，但开盘买入→收盘卖出是 −0.50%」，
  根因是收益都在跳空里，而涨停/一字板根本买不进。
  判断「能不能真的买到」需要：现价 vs 涨停价、买一挂单量（封单）、卖一挂单量。

腾讯字段索引（实测确认）：
  1  名称      2  代码       3  现价       4  昨收       5  今开
  6  成交量(手) 9-18 买一到买五(价,量)     19-28 卖一到卖五(价,量)
  30 时间      31 涨跌      32 涨跌幅%    33 最高      34 最低
  38 换手率    47 涨停价    48 跌停价
"""
import urllib.request, ssl, sys, os, json

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def _fetch(codes):
    """批量拉取，codes 形如 ['sz002685','sh600410']"""
    url = "http://qt.gtimg.cn/q=" + ",".join(codes)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
        return r.read().decode("gbk", "replace")


def _num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def parse_one(line):
    """解析单行 v_sz002685="..." """
    if '="' not in line:
        return None
    inner = line.split('="')[1].rstrip('";\n ')
    f = inner.split("~")
    if len(f) < 50:
        return None
    bids = []
    for i in range(5):
        p, v = 9 + 2 * i, 10 + 2 * i
        if p + 1 < len(f):
            bids.append((_num(f[p]), _num(f[p + 1])))
    asks = []
    for i in range(5):
        p, v = 19 + 2 * i, 20 + 2 * i
        if p + 1 < len(f):
            asks.append((_num(f[p]), _num(f[p + 1])))
    q = {
        "code": f[2],
        "name": f[1],
        "price": _num(f[3]),
        "prev_close": _num(f[4]),
        "open": _num(f[5]),
        "volume": _num(f[6]),
        "pct_chg": _num(f[32]),
        "high": _num(f[33]),
        "low": _num(f[34]),
        "turnover": _num(f[38]),
        "limit_up": _num(f[47]),
        "limit_down": _num(f[48]),
        "time": f[30] if len(f) > 30 else "",
        "bid1": bids[0] if bids else (0, 0),
        "ask1": asks[0] if asks else (0, 0),
        "bids": bids,
        "asks": asks,
    }
    # 状态判定
    lu, ld, px = q["limit_up"], q["limit_down"], q["price"]
    q["is_limit_up"] = bool(lu and px >= lu - 0.005)
    q["is_limit_down"] = bool(ld and px <= ld + 0.005)
    # 封单量：涨停时买一挂单；跌停时卖一挂单
    q["seal_vol"] = q["bid1"][1] if q["is_limit_up"] else (q["ask1"][1] if q["is_limit_down"] else 0)
    # 开板次数估算：最高价触及涨停但现价未封 → 至少开过
    q["touched_limit"] = bool(lu and q["high"] >= lu - 0.005)
    q["open_board"] = q["touched_limit"] and not q["is_limit_up"]
    q["exec"] = judge(q)
    return q


def judge(q):
    """可执行性分级

    A  能买到    未涨停，或涨停但卖一还有量（说明有人在卖，可以接）
    B  难买      涨停且封单中等（< 流通盘 1%），或者已经开过板
    C  买不进    一字板 / 涨停封单巨大（买一量 >> 卖一量且卖一为 0）
    """
    if not q["price"]:
        return "?"
    if q["is_limit_down"]:
        return "跌停"
    if not q["is_limit_up"]:
        # 未涨停：看卖一有没有货
        return "A" if q["ask1"][1] > 0 else "A-"
    # 涨停状态
    bid_vol = q["bid1"][1]
    ask_vol = q["ask1"][1]
    if ask_vol > 0:
        # 涨停但卖一有量 = 刚开板或封得不死，能买到
        return "B+"
    if bid_vol <= 0:
        return "A"          # 涨停但买一空（极少见，通常是数据延迟）
    # 一字板特征：今开=最高=最低=现价
    one_word = (q["open"] == q["high"] == q["low"] == q["price"] and q["price"] > 0)
    if one_word:
        return "C"          # 一字板，基本买不到
    if bid_vol >= 100000:   # 封单 10 万手以上
        return "C"
    if bid_vol >= 20000:
        return "B"
    return "B-"


EXEC_DESC = {
    "A":   ("能买到", "#7ee2b8"),
    "A-":  ("基本能买", "#7ee2b8"),
    "B+":  ("开板可接", "#a8c8f0"),
    "B":   ("难买(封单中等)", "#e8b339"),
    "B-":  ("很难买(封单小)", "#e8b339"),
    "C":   ("买不进(一字/巨量封)", "#f0433a"),
    "跌停": ("跌停", "#12b886"),
    "?":   ("无数据", "#666"),
}


def quote(codes):
    """codes: ['002685.SZ', ...] 或 ['sz002685', ...]"""
    tx = []
    for c in codes:
        c = c.upper()
        if c.startswith("6"):
            tx.append("sh" + c.split(".")[0])
        elif c.startswith(("0", "3")):
            tx.append("sz" + c.split(".")[0])
        elif c.startswith(("4", "8")):
            tx.append("bj" + c.split(".")[0])
        elif c.startswith(("SH", "SZ", "BJ")):
            tx.append(c.lower())
        else:
            tx.append(c.lower())
    out = []
    # 腾讯一次最多约 50 只，分批
    for i in range(0, len(tx), 40):
        batch = tx[i:i + 40]
        try:
            raw = _fetch(batch)
        except Exception as e:
            print(f"fetch err: {e}", file=sys.stderr)
            continue
        for line in raw.split(";"):
            line = line.strip()
            if not line:
                continue
            q = parse_one(line)
            if q:
                out.append(q)
    return out


if __name__ == "__main__":
    codes = sys.argv[1:] or ["002685.SZ", "000707.SZ", "600410.SH"]
    for q in quote(codes):
        tag, _ = EXEC_DESC.get(q["exec"], ("?", ""))
        print(f"{q['code']} {q['name']:<8} 现价{q['price']:>7.2f} {q['pct_chg']:>+6.2f}%  "
              f"涨停{q['limit_up']:>7.2f}  买一{q['bid1'][1]:>8.0f}手  卖一{q['ask1'][1]:>7.0f}手  "
              f"→ {q['exec']:<3} {tag}")
