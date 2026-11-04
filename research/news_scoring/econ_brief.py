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
    b = curl("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml")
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
    """最新値の前回比と、直近60回の変化の標準偏差で割った z。kind: pct(%) / bp(差×100) / pt(差)"""
    if len(series) < 30: return None
    ch = []
    for (d0, v0), (d1, v1) in zip(series, series[1:]):
        ch.append((d1, (v1 / v0 - 1) * 100 if kind == "pct" else (v1 - v0) * (100 if kind == "bp" else 1)))
    last_d, last = ch[-1]
    sd = statistics.pstdev([c for _, c in ch[-61:-1]])
    return {"date": last_d.isoformat(), "value": round(series[-1][1], 4), "prev": round(series[-2][1], 4),
            "change": round(last, 3), "unit": {"pct": "%", "bp": "bp", "pt": "pt"}[kind],
            "z": round(last / sd, 2) if sd else None, "stale": (TODAY - last_d).days > STALE_DAYS}

tsy = treasury(); fx = ecb_fx()
MARKETS = {   # 項目名: [(表示名, 系列, 単位)], 関連見出しのキーワード, 日本関連か
 "米国株": ([("ダウ平均", fred("DJIA"), "pct"), ("ナスダック総合", fred("NASDAQCOM"), "pct"), ("S&P500", fred("SP500"), "pct")],
           r"wall street|\bdow\b|nasdaq|s&p|\bu\.?s\.? (?:stocks|shares|equities)|(?<!indian )(?<!chinese )(?<!china's )stock market", False),
 "日本株": ([("日経平均", nikkei(), "pct")], r"nikkei|japan\w* (?:stocks|shares)|tokyo (?:stocks|shares)|topix", True),
 "米国債利回り": ([("米2年債", tsy.get("2Y", []), "bp"), ("米10年債", tsy.get("10Y", []), "bp")],
              r"treasur|bond yields?|\bbonds?\b|\byields?\b", False),
 "ドル円": ([("ドル円(ECB換算)", fx.get("USDJPY", []), "pct")], r"\byen\b", True),
 "ドル相場(対ユーロ)": ([("ユーロドル", fx.get("EURUSD", []), "pct")], r"\beuro\b|\bdollar\b", False),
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

cands = []
for name, (series, rx, jp) in MARKETS.items():
    mv = [dict(label=l, **m) for l, s, k in series if (m := move(s, k))]
    fresh = [m for m in mv if not m["stale"] and m["z"] is not None]
    zmax = max((abs(m["z"]) for m in fresh), default=0)
    g, o, h = linked(rx)
    s = {"move": W["move"] * min(1, zmax / 3), "spread": W["spread"] * len(g) / NG, "event": 0,
         "japan": W["japan"] if jp else 0, "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": name, "kind": "市場", "moves": mv, "z_max": zmax, "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
for name, (rx, jp) in HEADLINE_ONLY.items():
    g, o, h = linked(rx)
    s = {"move": 0, "spread": W["spread"] * len(g) / NG, "event": 0, "japan": W["japan"] if jp else 0,
         "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": name, "kind": "見出しのみ", "moves": [], "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
for name, d in recent:
    g, o, h = linked(CB_RX[name])
    s = {"move": 0, "spread": W["spread"] * len(g) / NG, "event": W["event"], "japan": W["japan"] if name == "日銀会合" else 0,
         "headlines": W["headlines"] * min(1, len(h) / 8)}
    cands.append({"item": f"{name} 結果({d})", "kind": "中銀", "moves": [], "groups": g, "outlets": o, "headlines": h[:6],
                  "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})
# 市場項目に結び付かない見出しの話題(2組以上)も候補に
used_heads = {x for c in cands for x in c["headlines"]}
for t in topics:
    if t["n_groups"] < 2 or all(x in used_heads for x in t["titles"]): continue
    s = {"move": 0, "spread": W["spread"] * t["n_groups"] / NG, "event": 0, "japan": W["japan"] if t.get("japan_terms") else 0,
         "headlines": W["headlines"] * min(1, t["n_articles"] / 8)}
    cands.append({"item": t["headline"], "kind": "見出し", "moves": [], "groups": t["groups"], "outlets": t["outlets"],
                  "headlines": t["titles"][:6], "parts": {k: round(v, 1) for k, v in s.items()}, "score": round(sum(s.values()), 1)})

ranked = sorted(cands, key=lambda c: -c["score"])
final = ranked[:5]
json.dump({"generated": datetime.now(timezone.utc).isoformat(), "weights": W, "meetings_recent": recent,
           "meetings_upcoming": upcoming, "ranked": ranked, "final5": final, "log": LOG},
          open(f"{OUT}/econ_result.json", "w"), ensure_ascii=False, indent=1, default=str)
print("recent meetings:", recent, "| upcoming:", upcoming)
print("all meetings parsed:", [(n, str(d)) for n, d in meetings if d.year == TODAY.year])
for c in ranked:
    print(f'{c["score"]:5} {c["kind"]:5} {c["item"][:60]} | z={c.get("z_max")} groups={len(c["groups"])} heads={len(c["headlines"])} {c["parts"]}')
    for m in c["moves"]: print("        ", m)
print("LOG:", LOG)
