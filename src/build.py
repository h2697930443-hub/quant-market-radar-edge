#!/usr/bin/env python3
"""把 snapshot.json 渲染成一个静态面板 HTML"""
import json, os, sys, time
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, "data", "snapshot.json")
OUT = os.path.join(ROOT, "dist", "index.html")

def fmt_yi(v):
    try: n = float(v)
    except: return "—"
    return f"{n/1e8:,.2f}亿"

def pct_cls(v):
    try: n = float(v)
    except: return "flat"
    return "up" if n > 0 else ("down" if n < 0 else "flat")

def build():
    d = json.load(open(SNAP, encoding="utf-8"))
    ld = (d["data"].get("limit_ladder") or {}).get("data") or {}
    dt = (d["data"].get("dragon_tiger") or {}).get("data") or {}
    br = (d["data"].get("breadth") or {}).get("data") or {}
    cc = (d["data"].get("concepts") or {}).get("data") or {}
    ind = (d["data"].get("industries") or {}).get("data") or {}
    st = (d["data"].get("strategies") or {}).get("data") or {}

    items = ld.get("items") or []
    levels = ld.get("levels") or []
    dt_items = dt.get("items") or []

    # 按板数分组
    by_level = defaultdict(list)
    for x in items:
        by_level[x.get("level") or 0].append(x)

    # 概念/行业 列表
    def norm_list(node):
        if isinstance(node, list): return node
        if isinstance(node, dict):
            for k in ("items", "list", "data"):
                if isinstance(node.get(k), list): return node[k]
        return []
    concept_list = norm_list(cc)
    industry_list = norm_list(ind)

    breadth_html = ""
    buckets_html = ""
    if isinstance(br, dict) and br:
        up = br.get("up") or br.get("up_count") or 0
        dn = br.get("down") or br.get("down_count") or 0
        fl = br.get("flat") or 0
        amt = br.get("total_amount")
        tot = (up or 0) + (dn or 0) + (fl or 0)
        ratio = (up / tot * 100) if tot else 0
        amt_txt = f"{float(amt)/1e12:,.2f}万亿" if amt else "—"
        breadth_html = f"""
        <div class="kpi"><div class="kpi-label">上涨家数</div><div class="kpi-val up">{up}</div></div>
        <div class="kpi"><div class="kpi-label">下跌家数</div><div class="kpi-val down">{dn}</div></div>
        <div class="kpi"><div class="kpi-label">上涨占比</div><div class="kpi-val">{ratio:.0f}%</div></div>
        <div class="kpi"><div class="kpi-label">成交额</div><div class="kpi-val" style="font-size:18px">{amt_txt}</div></div>
        """
        # 涨跌分布
        bks = br.get("buckets") or []
        if bks:
            mx = max((b.get("count") or 0) for b in bks) or 1
            rows = ""
            for b in bks:
                c = b.get("count") or 0
                lb = b.get("label","")
                w = max(2, int(c / mx * 100))
                cls = "up" if ("涨" in lb or lb=="涨停") else ("down" if ("跌" in lb or lb=="跌停") else "flat")
                rows += f"""<div class="brow"><span class="bl">{lb}</span><span class="bar"><i class="{cls}" style="width:{w}%"></i></span><span class="bn">{c}</span></div>"""
            buckets_html = f"""
            <div class="card">
              <div class="card-h"><h3>涨跌分布</h3><span class="note">全市场 {tot} 只</span></div>
              <div class="buckets">{rows}</div>
            </div>"""

    # 连板梯队
    ladder_rows = []
    for lv in sorted(by_level.keys(), reverse=True):
        grp = by_level[lv]
        names = "、".join(f"{x.get('name','')}" for x in grp[:40])
        ladder_rows.append(f"""
        <tr>
          <td><span class="lv lv{lv if lv<5 else '5'}">{lv}板</span></td>
          <td class="num">{len(grp)}</td>
          <td class="names">{names}</td>
        </tr>""")

    # 涨停明细
    limit_rows = []
    for x in sorted(items, key=lambda a: (-(a.get("level") or 0), a.get("name") or "")):
        pc = x.get("pct_chg") or 0
        limit_rows.append(f"""
        <tr>
          <td class="mono">{x.get('symbol','')}</td>
          <td class="nm">{x.get('name','')}</td>
          <td class="num"><span class="lv sm">{x.get('level',1)}</span></td>
          <td class="num {pct_cls(pc)}">{pc:+.2f}%</td>
          <td class="num">{x.get('close') or '—'}</td>
          <td class="tagcell">{'ST' if x.get('is_st') else ''}{' 炸板' if x.get('is_broken') else ''}</td>
        </tr>""")

    # 龙虎榜
    dt_rows = []
    for x in sorted(dt_items, key=lambda a: -abs(float(a.get("net_buy_amount") or 0)))[:40]:
        nb = float(x.get("net_buy_amount") or 0)
        hm = "、".join(x.get("hot_money_names") or []) or "—"
        dt_rows.append(f"""
        <tr>
          <td class="mono">{x.get('stock_code','')}</td>
          <td class="nm">{x.get('stock_name','')}</td>
          <td class="num {pct_cls(x.get('change_pct'))}">{float(x.get('change_pct') or 0):+.2f}%</td>
          <td class="num {pct_cls(nb)}">{fmt_yi(nb)}</td>
          <td class="hm">{hm}</td>
          <td class="reason">{x.get('listing_reason','')}</td>
        </tr>""")

    # 板块
    def sector_rows(lst, key_name):
        rows = []
        clean = []
        for x in lst:
            if not isinstance(x, dict): continue
            nm = x.get("name") or x.get("concept_name") or x.get("industry_name") or ""
            pc = x.get("pct_chg") or x.get("change_pct") or x.get("pct_change") or 0
            nf = x.get("net_inflow") or x.get("net_buy_amount") or x.get("main_net_inflow") or 0
            try: pcf = float(pc)
            except: pcf = 0
            try: nff = float(nf)
            except: nff = 0
            clean.append((nm, pcf, nff))
        clean.sort(key=lambda a: -a[1])
        for nm, pcf, nff in clean[:25]:
            rows.append(f"""
            <tr>
              <td class="nm">{nm}</td>
              <td class="num {pct_cls(pcf)}">{pcf:+.2f}%</td>
              <td class="num {pct_cls(nff)}">{fmt_yi(nff) if nff else '—'}</td>
            </tr>""")
        return "\n".join(rows)

    concept_rows = sector_rows(concept_list, "concept")
    industry_rows = sector_rows(industry_list, "industry")

    strategy_n = len(st) if isinstance(st, list) else len(norm_list(st))

    seal = ld.get("seal_rate")
    broken = ld.get("broken_rate")
    today = ld.get("trade_date") or d.get("collected_at","")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A股连板天梯 · {today}</title>
<style>
:root{{
  --bg:#08090d; --panel:#0f1117; --panel2:#141821; --bd:#1f2430;
  --fg:#e6e9f0; --dim:#78829a; --up:#f0433a; --down:#12b886;
  --gold:#e8b339; --blue:#5b8cf7;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--fg);font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Helvetica Neue",Segoe UI,sans-serif;-webkit-font-smoothing:antialiased}}
.app{{display:flex;min-height:100vh}}

/* 左侧 tab */
.side{{width:196px;flex:none;background:var(--panel);border-right:1px solid var(--bd);display:flex;flex-direction:column;position:sticky;top:0;height:100vh}}
.brand{{padding:20px 18px 16px;border-bottom:1px solid var(--bd)}}
.brand h1{{font-size:15px;font-weight:700;letter-spacing:-.01em}}
.brand .sub{{font-size:11.5px;color:var(--dim);margin-top:3px;font-variant-numeric:tabular-nums}}
.nav{{padding:10px 8px;flex:1;overflow:auto}}
.nav button{{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border:0;border-radius:8px;background:transparent;color:var(--dim);font-size:13.5px;cursor:pointer;text-align:left;transition:.14s;font-family:inherit}}
.nav button:hover{{background:var(--panel2);color:var(--fg)}}
.nav button.on{{background:rgba(91,140,247,.13);color:#fff}}
.nav button .ic{{width:16px;text-align:center;opacity:.85;font-size:13px}}
.nav button .cnt{{margin-left:auto;font-size:11px;color:var(--dim);font-variant-numeric:tabular-nums}}
.nav button.on .cnt{{color:var(--blue)}}
.nav .trend-link{{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border-radius:8px;color:var(--dim);font-size:13.5px;text-decoration:none;transition:.14s}}
.nav .trend-link:hover{{background:var(--panel2);color:var(--fg);text-decoration:none}}
.nav .trend-link .ic{{width:16px;text-align:center;opacity:.85;font-size:13px}}
.nav .trend-link .cnt{{margin-left:auto;font-size:11px;color:var(--dim)}}
.side-foot{{padding:12px 16px;border-top:1px solid var(--bd);font-size:11px;color:var(--dim);line-height:1.5}}

/* 主区 */
.main{{flex:1;min-width:0;padding:0 0 60px}}
.top{{padding:22px 30px 18px;border-bottom:1px solid var(--bd);display:flex;align-items:baseline;gap:16px;flex-wrap:wrap}}
.top h2{{font-size:19px;font-weight:700;letter-spacing:-.015em}}
.top .date{{font-size:12.5px;color:var(--dim);font-variant-numeric:tabular-nums}}
.top .live{{margin-left:auto;font-size:11.5px;color:var(--dim)}}
.top .live b{{color:var(--down)}}

.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:1px;background:var(--bd);border-bottom:1px solid var(--bd)}}
.kpi{{background:var(--panel);padding:16px 20px}}
.kpi-label{{font-size:11.5px;color:var(--dim);margin-bottom:5px}}
.kpi-val{{font-size:22px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.02em}}

.page{{padding:24px 30px;display:none}}
.page.on{{display:block}}
.card{{background:var(--panel);border:1px solid var(--bd);border-radius:12px;overflow:hidden;margin-bottom:20px}}
.card-h{{padding:14px 18px;border-bottom:1px solid var(--bd);display:flex;align-items:center;gap:10px}}
.card-h h3{{font-size:14px;font-weight:650}}
.card-h .note{{margin-left:auto;font-size:11.5px;color:var(--dim)}}

table{{width:100%;border-collapse:collapse}}
th{{text-align:left;font-size:11.5px;font-weight:600;color:var(--dim);padding:9px 14px;border-bottom:1px solid var(--bd);background:var(--panel2);white-space:nowrap}}
td{{padding:9px 14px;border-bottom:1px solid rgba(31,36,48,.55);font-size:13px;vertical-align:top}}
tr:last-child td{{border-bottom:0}}
tr:hover td{{background:rgba(255,255,255,.017)}}
.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.mono{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--dim)}}
.nm{{font-weight:550}}
.up{{color:var(--up)}}
.down{{color:var(--down)}}
.flat{{color:var(--dim)}}
.names{{color:var(--dim);font-size:12.5px;line-height:1.7}}
.hm{{color:var(--gold);font-size:12px}}
.reason{{color:var(--dim);font-size:12px;max-width:340px}}
.tagcell{{font-size:11px;color:#d97706}}

.lv{{display:inline-block;min-width:34px;padding:2px 8px;border-radius:5px;font-size:12px;font-weight:700;text-align:center;background:rgba(232,179,57,.13);color:var(--gold)}}
.lv1{{background:rgba(120,130,154,.14);color:var(--dim)}}
.lv2{{background:rgba(91,140,247,.14);color:var(--blue)}}
.lv3{{background:rgba(232,179,57,.14);color:var(--gold)}}
.lv4{{background:rgba(240,67,58,.15);color:var(--up)}}
.lv5{{background:rgba(240,67,58,.25);color:#ff7a70}}
.lv.sm{{min-width:24px;padding:1px 6px;font-size:11px}}

.empty{{padding:40px;text-align:center;color:var(--dim);font-size:13px}}
.buckets{{padding:14px 18px}}
.brow{{display:flex;align-items:center;gap:12px;padding:5px 0;font-size:12.5px}}
.bl{{width:74px;flex:none;color:var(--dim)}}
.bar{{flex:1;height:9px;background:rgba(255,255,255,.045);border-radius:99px;overflow:hidden}}
.bar i{{display:block;height:100%;border-radius:99px}}
.bar i.up{{background:linear-gradient(90deg,#f0433a,#ff7a70)}}
.bar i.down{{background:linear-gradient(90deg,#0e9f75,#12b886)}}
.bar i.flat{{background:#3a4354}}
.bn{{width:52px;text-align:right;font-variant-numeric:tabular-nums;color:#b9c1d1}}
@media(max-width:820px){{
  .app{{flex-direction:column}}
  .side{{width:100%;height:auto;position:static;flex-direction:row;overflow-x:auto}}
  .brand{{display:none}}
  .nav{{display:flex;gap:4px;padding:8px;flex:1}}
  .nav button{{width:auto;white-space:nowrap}}
  .side-foot{{display:none}}
  .page{{padding:16px}}
  .top{{padding:16px}}
}}
</style>
</head>
<body>
<div class="app">

  <aside class="side">
    <div class="brand">
      <h1>A股情绪面板</h1>
      <div class="sub">{today}</div>
    </div>
    <nav class="nav">
      <button class="on" data-p="overview"><span class="ic">◈</span>总览</button>
      <button data-p="ladder"><span class="ic">▲</span>连板天梯<span class="cnt">{len(items)}</span></button>
      <button data-p="dragon"><span class="ic">◆</span>龙虎榜<span class="cnt">{len(dt_items)}</span></button>
      <button data-p="sector"><span class="ic">▦</span>板块资金</button>
      <a href="/market/trend" class="trend-link"><span class="ic">◐</span>情绪趋势<span class="cnt">34d</span></a>
      <button data-p="about"><span class="ic">◦</span>关于</button>
    </nav>
    <div class="side-foot">
      数据源：公开行情接口<br>
      仅供研究参考，非投资建议
    </div>
  </aside>

  <main class="main">
    <div class="top">
      <h2 id="pageTitle">总览</h2>
      <span class="date">{today}</span>
      <span class="live">更新于 <b>{d.get('collected_at','')[:19].replace('T',' ')}</b></span>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="kpi-label">涨停</div><div class="kpi-val up">{ld.get('limit_up_count',0)}</div></div>
      <div class="kpi"><div class="kpi-label">跌停</div><div class="kpi-val down">{ld.get('limit_down_count',0)}</div></div>
      <div class="kpi"><div class="kpi-label">炸板</div><div class="kpi-val">{ld.get('broken_count',0)}</div></div>
      <div class="kpi"><div class="kpi-label">封板率</div><div class="kpi-val">{seal if seal is not None else '—'}%</div></div>
      <div class="kpi"><div class="kpi-label">最高板</div><div class="kpi-val gold">{ld.get('highest_level',0)}</div></div>
      {breadth_html}
    </div>

    <!-- 总览 -->
    <section class="page on" id="p-overview">
      <div class="card" style="padding:16px 20px;display:flex;align-items:center;gap:14px">
        <div style="flex:1">
          <div style="font-size:14px;font-weight:650;margin-bottom:4px">情绪趋势 · 近 34 个交易日</div>
          <div style="font-size:12.5px;color:var(--dim)">涨停家数、封板率、连板高度、梯队结构、龙虎榜净买入的时间序列</div>
        </div>
        <a href="/market/trend" style="padding:8px 16px;border-radius:8px;background:var(--blue);color:#fff;font-size:13px;font-weight:600;text-decoration:none;white-space:nowrap">查看趋势 →</a>
      </div>
      {buckets_html}
      <div class="card">
        <div class="card-h"><h3>连板梯队</h3><span class="note">按板数聚合</span></div>
        <table>
          <thead><tr><th style="width:80px">板数</th><th style="width:80px;text-align:right">家数</th><th>个股</th></tr></thead>
          <tbody>{''.join(ladder_rows) or '<tr><td colspan="3" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
      <div class="card">
        <div class="card-h"><h3>龙虎榜 · 净买入 TOP</h3><span class="note">共 {len(dt_items)} 条</span></div>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th style="text-align:right">涨幅</th><th style="text-align:right">净买额</th><th>游资</th></tr></thead>
          <tbody>{''.join(dt_rows[:12]) or '<tr><td colspan="5" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <!-- 连板天梯 -->
    <section class="page" id="p-ladder">
      <div class="card">
        <div class="card-h"><h3>涨停明细</h3><span class="note">{len(items)} 只</span></div>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th style="text-align:right">板</th><th style="text-align:right">涨幅</th><th style="text-align:right">收盘</th><th>标记</th></tr></thead>
          <tbody>{''.join(limit_rows) or '<tr><td colspan="6" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <!-- 龙虎榜 -->
    <section class="page" id="p-dragon">
      <div class="card">
        <div class="card-h"><h3>龙虎榜全量</h3><span class="note">净买额合计 {fmt_yi(dt.get('total_net_buy'))}</span></div>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th style="text-align:right">涨幅</th><th style="text-align:right">净买额</th><th>游资</th><th>上榜原因</th></tr></thead>
          <tbody>{''.join(dt_rows) or '<tr><td colspan="6" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <!-- 板块 -->
    <section class="page" id="p-sector">
      <div class="card">
        <div class="card-h"><h3>概念板块 · 涨幅排序</h3><span class="note">TOP 25</span></div>
        <table>
          <thead><tr><th>板块</th><th style="text-align:right">涨幅</th><th style="text-align:right">净流入</th></tr></thead>
          <tbody>{concept_rows or '<tr><td colspan="3" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
      <div class="card">
        <div class="card-h"><h3>行业板块 · 涨幅排序</h3><span class="note">TOP 25</span></div>
        <table>
          <thead><tr><th>板块</th><th style="text-align:right">涨幅</th><th style="text-align:right">净流入</th></tr></thead>
          <tbody>{industry_rows or '<tr><td colspan="3" class="empty">暂无数据</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <!-- 关于 -->
    <section class="page" id="p-about">
      <div class="card">
        <div class="card-h"><h3>关于这个面板</h3></div>
        <div style="padding:20px 22px;line-height:1.85;font-size:13.5px;color:#b9c1d1">
          <p><strong style="color:#e6e9f0">数据来源</strong>　公开 A 股行情接口聚合，覆盖涨停梯队、龙虎榜、板块资金流、市场宽度。</p>
          <p style="margin-top:14px"><strong style="color:#e6e9f0">更新频率</strong>　交易日收盘后自动采集一次。</p>
          <p style="margin-top:14px"><strong style="color:#e6e9f0">指标口径</strong>　封板率 = 未炸板数 / (涨停+炸板)；炸板率 = 炸板数 / (涨停+炸板)。</p>
          <p style="margin-top:14px"><strong style="color:#e6e9f0">免责声明</strong>　本页所有数据与统计仅为技术演示与研究用途，<strong style="color:#e9a">不构成任何投资建议</strong>。据此操作风险自负。</p>
          <p style="margin-top:22px;padding-top:18px;border-top:1px solid var(--bd);font-size:12.5px;color:var(--dim)">
            由 <a href="https://radar.example.local" style="color:var(--blue);text-decoration:none">Laian Studio</a> 构建 · 数据管道：Python 采集 → 静态生成 → Cloudflare 部署
          </p>
        </div>
      </div>
    </section>

  </main>
</div>

<script>
const TITLES = {{overview:'总览',ladder:'连板天梯',dragon:'龙虎榜',sector:'板块资金',about:'关于'}};
document.querySelectorAll('.nav button').forEach(b=>{{
  b.addEventListener('click',()=>{{
    document.querySelectorAll('.nav button').forEach(x=>x.classList.remove('on'));
    document.querySelectorAll('.page').forEach(x=>x.classList.remove('on'));
    b.classList.add('on');
    const p = b.dataset.p;
    document.getElementById('p-'+p)?.classList.add('on');
    document.getElementById('pageTitle').textContent = TITLES[p] || '';
    history.replaceState(null,'','#'+p);
  }});
}});
const h = location.hash.slice(1);
if (h && TITLES[h]) {{
  const b = document.querySelector(`.nav button[data-p="${{h}}"]`);
  if (b) b.click();
}}
</script>
</body>
</html>"""

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(html)
    print(f"built -> {OUT}  ({len(html)//1024} KB)")

if __name__ == "__main__":
    build()
