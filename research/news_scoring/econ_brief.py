#!/usr/bin/env python3
"""経済ニュース上位5件の定量選定(試作)。

市場の動き(前日比の大きさ)・中銀会合の日程・各国経済面の見出し(rss_econ.py の結果)をまとめて点数化する。
使い方: python3 -I econ_brief.py <出力ディレクトリ>
  事前に同じディレクトリへ rss_econ.py の結果(rss_econ_result.json)を作っておく。
取得元(すべて公開・キー不要):
  FRED fredgraph.csv(HTTP/1.1 必須) / 米財務省 金利 CSV / 日経平均 公式 CSV / ECB 参照レート XML
  FRB・ECB・日銀の会合日程ページ。原油は数値の取得元がないため見出しのみで扱う。
"""
import csv, io, json, math, re, statistics, subprocess, sys
from datetime import date, datetime, timedelta, timezone
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
TODAY = datetime.now(timezone.utc).date()
STALE_DAYS = 4          # これより古い最新値は「前日の動き」として使わない
LOG = []

def curl(url, http1=False, tries=3):
    for i in range(tries):
        b = _curl(url, http1)
        if b: return b
        subprocess.run(["sleep", str(3 * (i + 1))])
    return None

def _curl(url, http1=False):
    # FRED は独自 UA に空応答を返すため、FRED だけ curl 既定の UA で接続する(ブラウザ偽装はしない)
    ua = [] if "fred.stlouisfed.org" in url else ["-A", "news-scoring-prototype/0.1"]
    cmd = ["curl", "-sSL", "-m", "60"] + ua + (["--http1.1"] if http1 else []) + [url]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        LOG.append(f"curl rc={r.returncode} {url[:100]} {r.stderr[:120]!r}")
        return None
    return r.stdout

# ---------- 系列の取得 ----------
def fred(sid):
    b = curl(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", http1=True)
    if not b: return []
    rows = list(csv.reader(io.StringIO(b.decode())))[1:]
    return [(date.fromisoformat(d), float(v)) for d, v in rows if v not in ("", ".")]

def treasury():
    out = {"2Y": [], "10Y": []}
    for y in (TODAY.year - 1, TODAY.year):
        b = curl(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
                 f"?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        if not b: continue
        for r in csv.DictReader(io.StringIO(b.decode())):
            d = datetime.strptime(r["Date"], "%m/%d/%Y").date()
            for k, col in (("2Y", "2 Yr"), ("10Y", "10 Yr")):
                if r.get(col): out[k].append((d, float(r[col])))
    return {k: sorted(v) for k, v in out.items()}

def nikkei():
    b = curl("https://indexes.nikkei.co.jp/nkave/historical/nikkei_stock_average_daily_jp.csv")
    if not b: return []
    out = []
    for r in csv.reader(io.StringIO(b.decode("shift_jis", errors="ignore"))):
        if len(r) >= 2 and re.match(r"\d{4}/\d{2}/\d{2}", r[0]):
            out.append((datetime.strptime(r[0], "%Y/%m/%d").date(), float(r[1])))
    return sorted(out)

def ecb_fx():
    b = curl("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml")
    if not b: return {}
    ns = {"e": "http://www.ecb.int/vocabulary/2002-08-01/eurofxref"}
    s = {"USDJPY": [], "EURUSD": [], "USDCNY": []}
    for c in ET.fromstring(b).findall(".//e:Cube[@time]", ns):
        d = date.fromisoformat(c.get("time")); r = {x.get("currency"): float(x.get("rate")) for x in c}
        if "USD" in r:
            s["EURUSD"].append((d, r["USD"]))
            if "JPY" in r: s["USDJPY"].append((d, r["JPY"] / r["USD"]))   # ECB 参照レートからの換算
            if "CNY" in r: s["USDCNY"].append((d, r["CNY"] / r["USD"]))
    return {k: sorted(v) for k, v in s.items()}

def move(series, kind):
    """最新値の前回比と、直近250回(約1年)の変化の標準偏差で割った z。kind: pct(%) / bp(差×100) / pt(差)"""
    if len(series) < 60: return None
    ch = []
    for (d0, v0), (d1, v1) in zip(series, series[1:]):
        ch.append((d1, (v1 / v0 - 1) * 100 if kind == "pct" else (v1 - v0) * (100 if kind == "bp" else 1)))
    last_d, last = ch[-1]
    sd = statistics.pstdev([c for _, c in ch[-251:-1]])
    return {"date": last_d.isoformat(), "value": round(series[-1][1], 4), "prev": round(series[-2][1], 4),
            "change": round(last, 3), "unit": {"pct": "%", "bp": "bp", "pt": "pt"}[kind],
            "z": round(last / sd, 2) if sd else None, "stale": (TODAY - last_d).days > STALE_DAYS}

tsy = treasury(); fx = ecb_fx()
# 「ニュースになる」最低限の変動幅。z だけだと普段動かない資産(人民元など)が過大評価されるため併用する
FLOOR = {"ダウ平均": 1.0, "ナスダック総合": 1.0, "S&P500": 1.0, "日経平均": 1.0,   # 株: ±1%
         "米2年債": 5, "米10年債": 5,                                           # 金利: ±5bp
         "ドル円(ECB換算)": 0.5, "ユーロドル": 0.5, "ドル人民元(ECB換算)": 0.5,       # 為替: ±0.5%
         "VIX": 2, "米ハイイールド債スプレッド": 10}                               # VIX ±2pt, HY ±10bp
Z_MIN = 1.5   # 市場項目を候補に残す最低 z(かつ FLOOR 以上)。満たさず報道も2組未満なら除外
MARKETS = {   # 項目名: [(表示名, 系列, 単位)], 関連見出しのキーワード, 日本関連か
 "米国株": ([("ダウ平均", fred("DJIA"), "pct"), ("ナスダック総合", fred("NASDAQCOM"), "pct"), ("S&P500", fred("SP500"), "pct")],
           r"wall street|\bdow\b|nasdaq|s&p|\bu\.?s\.? (?:stocks|shares|equities)|(?<!indian )(?<!chinese )(?<!china's )stock market", False),
 "日本株": ([("日経平均", nikkei(), "pct")], r"nikkei|japan\w* (?:stocks|shares)|tokyo (?:stocks|shares)|topix", True),
 "米国債利回り": ([("米2年債", tsy.get("2Y", []), "bp"), ("米10年債", tsy.get("10Y", []), "bp")],
              r"treasur|bond yields?|\bbonds?\b|\byields?\b", False),
 "ドル円": ([("ドル円(ECB換算)", fx.get("USDJPY", []), "pct")], r"\byen\b", True),
 "ドル相場(対ユーロ)": ([("ユーロドル", fx.get("EURUSD", []), "pct")], r"\beuro\b|(?<!rouble )(?<!ruble )\bdollar\b(?!.*\bru?ou?bles?\b)", False),
 "人民元": ([("ドル人民元(ECB換算)", fx.get("USDCNY", []), "pct")], r"\byuan\b|renminbi", False),
 "リスク指標": ([("VIX", fred("VIXCLS"), "pt"), ("米ハイイールド債スプレッド", fred("BAMLH0A0HYM2"), "bp")],
           r"\bvix\b|volatility|junk bonds?|credit spreads?", False),
}
HEADLINE_ONLY = {"原油": (r"\boil\b|crude|brent|opec|\bwti\b", False)}   # 数値の取得元なし(OPEC は Cloudflare で拒否)

# ---------- 中銀の会合日程 ----------
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"], 1)}
def fomc():
    b = curl("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
    if not b: return []
    s = b.decode(errors="ignore"); out = []
    for m in re.finditer(r"(\d{4}) FOMC Meetings", s):
        y = int(m.group(1)); seg = s[m.end(): s.find("FOMC Meetings", m.end()) if s.find("FOMC Meetings", m.end()) > 0 else None]
        for mm in re.finditer(r"fomc-meeting__month[^>]*>\s*<strong>([A-Za-z]+)(?:/([A-Za-z]+))?</strong>.*?fomc-meeting__date[^>]*>\s*([\d]+)(?:-(\d+))?", seg, re.S):
            mon = MONTHS.get(mm.group(2) or mm.group(1)) if mm.group(4) and int(mm.group(4)) < int(mm.group(3)) else MONTHS.get(mm.group(1))
            day = int(mm.group(4) or mm.group(3))
            if mon: out.append(("FOMC(米)", date(y, mon, day)))
    return out

def boj():
    b = curl("https://www.boj.or.jp/mopo/mpmsche_minu/index.htm")
    if not b: return []
    s = b.decode(errors="ignore"); out = []
    for t in re.finditer(r"表\s*(\d{4})年</caption>(.*?)</table>", s, re.S):
        y = int(t.group(1))
        for row in re.finditer(r"<tr>\s*<td>(.*?)</td>", t.group(2), re.S):
            cell = re.sub(r"<[^>]+>", "", row.group(1))
            m = re.search(r"(\d+)月\s*(\d+)日（.）(?:・(?:(\d+)月\s*)?(\d+)日（.）)?", cell)
            if m:
                mon = int(m.group(3) or m.group(1)); day = int(m.group(4) or m.group(2))
                out.append(("日銀会合", date(y, mon, day)))
    return out

def ecb_meet():
    b = curl("https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html")
    if not b: return []
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", b.decode(errors="ignore"))); out = []
    for m in re.finditer(r"(\d{2})/(\d{2})/(\d{4}) Governing Council of the ECB: monetary policy meeting[^/]{0,60}?followed by press conference", t):
        out.append(("ECB理事会", date(int(m.group(3)), int(m.group(2)), int(m.group(1)))))
    return out

meetings = sorted(set(fomc() + boj() + ecb_meet()), key=lambda x: x[1])
recent = [(n, d) for n, d in meetings if 0 <= (TODAY - d).days <= 1]          # 前日〜当日に結果が出た会合
upcoming = [(n, d) for n, d in meetings if 0 < (d - TODAY).days <= 7]          # 1週間以内の予定

# ---------- 見出し(各国経済面) ----------
rss = json.load(open(f"{OUT}/rss_econ_result.json"))
topics = rss["all"]; NG = 6   # rss_econ.py の組数(米国・保守は取得不可で除外済み)
OUTLET_GROUP = {"NYT": "米国・リベラル", "NPR": "米国・リベラル", "BBC": "英国", "Guardian": "英国", "DW": "欧州大陸",
                "France24": "欧州大陸", "AlJazeera": "中東", "SCMP": "アジア", "TimesOfIndia": "アジア", "TASS": "ロシア国営"}
def linked(rx):
    # キーワードに合った見出しだけで組・媒体を数える
    heads = sorted({x for t in topics for x in t["titles"] if re.search(rx, x.split(": ", 1)[1], re.I)})
    outlets = sorted({x.split(": ", 1)[0] for x in heads})
    groups = sorted({OUTLET_GROUP[o] for o in outlets if o in OUTLET_GROUP})
    return groups, outlets, heads

W = {"move": 40,      # 市場の動きの大きさ(z=3σで満点)。経済ニュースの重要度を最も直接に表す
     "spread": 25,    # 関連見出しを報じた組の数。各国が注目したか
     "event": 15,     # 中銀会合の結果が前日〜当日に出たか。予定された大イベント
     "japan": 10,     # 円・日本株など日本の読者に直接響くか
     "headlines": 10} # 関連見出しの本数(8本で満点)。扱いの大きさ
CB_RX = {"FOMC(米)": r"\bfed\b|federal reserve|fomc|powell", "日銀会合": r"\bboj\b|bank of japan|ueda",
         "ECB理事会": r"\becb\b|european central bank|lagarde"}

STOPW = set("the a an and of to in on for at by with from as is are was were after amid over into what how why who will its it this that us".split())
def rep_headline(titles):
    """他の媒体の見出しと語(2語以上)を共有する媒体数が最多の見出し。同数なら共有語数の合計が多いもの"""
    def tok(x):
        ws = re.findall(r"[a-z]+", x.split(": ", 1)[1].lower())
        return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in ws if len(w) > 2 and w not in STOPW}
    def score(x):
        o, tx = x.split(": ", 1)[0], tok(x)
        sh = [len(tx & tok(y)) for y in titles if y.split(": ", 1)[0] != o]
        return (len({y.split(": ", 1)[0] for y in titles if y.split(": ", 1)[0] != o and len(tx & tok(y)) >= 2}), sum(sh))
    return max(titles, key=score).split(": ", 1)[1]

cands = []
for name, (series, rx, jp) in MARKETS.items():
    mv = [dict(label=l, **m) for l, s, k in series if (m := move(s, k))]
    fresh = [m for m in mv if not m["stale"] and m["z"] is not None]
    for m in fresh:
        m["floor"] = FLOOR[m["label"]]
        m["strength"] = round(min(1, abs(m["z"]) / 3) * min(1, abs(m["change"]) / m["floor"]), 3)
        m["notable"] = abs(m["z"]) >= Z_MIN and abs(m["change"]) >= m["floor"]
    zmax = max((abs(m["z"]) for m in fresh), default=0)
    strength = max((m["strength"] for m in fresh), default=0)
    notable = any(m["notable"] for m in fresh)
    g, o, h = linked(rx)
    s = {"move": W["move"] * strength, "spread": W["spread"] * len(g) / NG, "event": 0,
         "japan": W["japan"] if jp else 0, "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": name, "kind": "市場", "notable": notable, "keep": notable or len(g) >= 2, "moves": mv, "z_max": zmax, "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
for name, (rx, jp) in HEADLINE_ONLY.items():
    g, o, h = linked(rx)
    s = {"move": 0, "spread": W["spread"] * len(g) / NG, "event": 0, "japan": W["japan"] if jp else 0,
         "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": name, "kind": "見出しのみ", "keep": len(g) >= 2, "moves": [], "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
for name, d in recent:
    g, o, h = linked(CB_RX[name])
    s = {"move": 0, "spread": W["spread"] * len(g) / NG, "event": W["event"], "japan": W["japan"] if name == "日銀会合" else 0,
         "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": f"{name} 結果({d})", "kind": "中銀", "keep": True, "moves": [], "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
# 市場項目に結び付かない見出しの話題(2組以上)も候補に
used_heads = {x for c in cands for x in c["headlines"]}
for t in topics:
    if t["n_groups"] < 2 or all(x in used_heads for x in t["titles"]): continue
    s = {"move": 0, "spread": W["spread"] * t["n_groups"] / NG, "event": 0, "japan": W["japan"] if t.get("japan_terms") else 0,
         "headlines": W["headlines"] * min(1, t["n_articles"] / 8)}
    rep = rep_headline(t["titles"])
    cands.append({"item": rep, "kind": "見出し", "keep": True, "moves": [], "groups": t["groups"], "outlets": t["outlets"],
                  "headlines": t["titles"][:6], "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})

ranked = sorted(cands, key=lambda c: -c["score"])
pool = [c for c in ranked if c["keep"]]
final, themes = [], []
for c in pool:
    hs = set(c["headlines"])
    th = next((t for t in themes if hs and t["heads"] & hs), None)   # 関連見出しを共有する候補は同一テーマ
    if th and th["n"] >= 2: c["skipped"] = "同一テーマ上限"; continue
    if th: th["n"] += 1; th["heads"] |= hs
    else: themes.append({"heads": hs, "n": 1})
    final.append(c)
    if len(final) == 5: break
dropped = [c for c in ranked if not c["keep"]]
json.dump({"generated": datetime.now(timezone.utc).isoformat(), "weights": W, "meetings_recent": recent,
           "meetings_upcoming": upcoming, "ranked": ranked, "final5": final, "dropped_small": [c["item"] for c in dropped], "log": LOG},
          open(f"{OUT}/econ_result.json", "w"), ensure_ascii=False, indent=1, default=str)
print("recent meetings:", recent, "| upcoming:", upcoming)
print("all meetings parsed:", [(n, str(d)) for n, d in meetings if d.year == TODAY.year])
for c in ranked:
    print(f'{c["score"]:5} {c["kind"]:5} {c["item"][:60]} | z={c.get("z_max")} groups={len(c["groups"])} heads={len(c["headlines"])} {c["parts"]}')
    for m in c["moves"]: print("        ", m)
print("FINAL:", [c["item"][:60] for c in final], "| dropped:", [c["item"] for c in dropped])
print("LOG:", LOG)

# ---------- 朝のメモ形式の出力 ----------
def fmt(m):
    sign = "+" if m["change"] > 0 else ""
    v = (f'{m["value"]:.2f}%' if m["unit"] == "bp" else f'{m["value"]:,.2f}' if m["value"] >= 10 else f'{m["value"]:.4f}')
    return f'{m["label"]} {v}({sign}{m["change"]:.2f}{m["unit"]}、{m["date"]}、z={m["z"]})'
L = [f"## B. 世界の主な経済ニュース({TODAY})", ""]
for i, c in enumerate(final, 1):
    L.append(f"{i}. **{c['item']}**({c['score']}点)")
    if c["moves"]: L.append("   - 数値: " + " / ".join(fmt(m) for m in c["moves"] if not m["stale"]))
    L.append("   - 報じた媒体: " + (", ".join(c["outlets"]) if c["outlets"] else "報道なし"))
    hs = sorted(c["headlines"], key=lambda h: h.split(": ", 1)[1] != c["item"])
    for h in hs[:2]: L.append(f"   - {h}")
if len(final) < 5: L.append(f"\n(他に大きな動きなし: |z|≥{Z_MIN}かつ変動幅の下限以上、または2組以上の報道、を満たす項目が{len(final)}件のみ)")
mk = [m for c in ranked if c["kind"] == "市場" for m in c["moves"] if not m["stale"]]
L += ["", "**主要指標(参考)**: " + " / ".join(fmt(m) for m in mk)]
L.append("**中銀の予定(7日以内)**: " + (", ".join(f"{n} {d}" for n, d in upcoming) or "なし") +
         " / 次回: " + ", ".join(f"{n} {min(d for n2, d in meetings if n2 == n and d >= TODAY)}"
                                 for n in sorted({n for n, _ in meetings}) if any(n2 == n and d >= TODAY for n2, d in meetings)))
L.append("**取得できなかった項目**: 原油価格(数値の公開取得元なし。見出しのみで扱う)、米経済統計の公表日程(BLS が自動取得を拒否)"
         + ("" if not LOG else f"、取得エラー {len(LOG)} 件"))
open(f"{OUT}/econ_brief.md", "w").write("\n".join(L) + "\n")
