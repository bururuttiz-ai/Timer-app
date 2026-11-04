#!/usr/bin/env python3
"""世界ニュース候補を公開APIの定量指標で点数化する試作。

使い方: python3 -I score_news.py <YYYYMMDD 対象日(前日)> <出力ディレクトリ>
すべて公開API。認証キーは使わない。値は取得できたものだけを使い、欠損は None のまま扱う。
"""
import json, math, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

UA = "news-scoring-prototype/0.1 (public-API test)"
DAY = sys.argv[1] if len(sys.argv) > 1 else (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%d")
OUT = sys.argv[2] if len(sys.argv) > 2 else "."
D1 = datetime.strptime(DAY, "%Y%m%d")
D0 = D1 - timedelta(days=1)
TOP_N_RAW = 80     # 各言語版の閲覧上位から見る件数
KEEP_PER_WIKI = 12 # 分類後に GDELT 照会へ回す件数
LOG = []

def get(url, tries=3, wait=6):
    for i in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < tries - 1:
                time.sleep(wait * (i + 2)); continue
            LOG.append(f"HTTP {e.code} {url[:120]}")
            return e.code, e.read()
        except Exception as e:
            LOG.append(f"ERR {type(e).__name__} {url[:120]}")
            return None, b""
    return None, b""

def getj(url, **kw):
    st, b = get(url, **kw)
    try:
        return json.loads(b) if st == 200 else None
    except Exception:
        LOG.append(f"JSON parse fail {url[:120]}")
        return None

# ---------- 1. Wikipedia ----------
# ja/en.wikipedia.org と wikidata.org はこの環境で接続拒否(403)のため、記事説明・言語間リンクは使えない。
# 使うのは wikimedia.org の「閲覧上位1000件」(前日・前々日)のみ。
NS_PREFIX = re.compile(r"^(特別|Special|Wikipedia|File|ファイル|Portal|Help|ヘルプ|Template|Category|カテゴリ|User|利用者|Talk):")
MAIN = {"Main_Page", "メインページ"}
# タイトルの形だけで判定できる除外(芸能・スポーツ・音楽・ゲーム・雑音)
TITLE_EXCL = [
 ("芸能", r"\((?:\d{4}_)?film\)|_film\)|TV_series|season_\d+|\(映画\)|の登場人物|ドラマ|\(お笑い"),
 ("音楽", r"音楽グループ|\(band\)|\(album\)|\(song\)|\(&TEAM\)"),
 ("スポーツ", r"\(American_football\)|_FC$|^FC_|^CD_|Formula_One|\(footballer\)|Championship|Crown_Jewel"),
 ("ゲーム", r"video_game|The_Elder_Scrolls"),
 ("雑音", r"^Deaths_in_|一覧$|^\.|XNXX|^XXX|\(beer\)|^Sex$|^YouTube$|^Wikipedia$|^ChatGPT$|Archive_of_Our_Own|Anna's_Archive"),
]
# GDELT 見出しでの自動判定に使う語(見出しの40%以上に出れば娯楽/スポーツ扱い)
ENT_WORDS = re.compile(r"\b(film|movie|box office|trailer|actor|actress|album|song|singer|concert|tour|band|"
                       r"season|episode|netflix|series|star|celebrity|match|goal|league|cup|coach|transfer|"
                       r"striker|goalkeeper|nfl|nba|mlb|f1|grand prix|game|fans|dancing|premiere|anime)\b", re.I)

def wiki_top(wiki, d):
    cache = f"{OUT}/wiki_{wiki}_{d:%Y%m%d}.json"
    try:
        j = json.load(open(cache))
    except Exception:
        j = getj(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{wiki}.wikipedia/all-access/{d:%Y/%m/%d}")
        if j: json.dump(j, open(cache, "w"))
    return {a["article"]: a["views"] for a in j["items"][0]["articles"]} if j else {}

cands, excluded = [], []
for wiki in ("ja", "en"):
    top1, top0 = wiki_top(wiki, D1), wiki_top(wiki, D0)
    floor0 = min(top0.values()) if top0 else None   # 前々日上位1000件の最小値(圏外記事の比の下限計算用)
    kept = 0
    for t, v in sorted(top1.items(), key=lambda x: -x[1])[:TOP_N_RAW]:
        if t in MAIN or NS_PREFIX.match(t):
            continue
        cat = next((c for c, rx in TITLE_EXCL if re.search(rx, t)), None)
        if cat:
            excluded.append({"wiki": wiki, "title": t, "views": v, "category": cat, "by": "title"}); continue
        if kept >= KEEP_PER_WIKI: continue
        kept += 1
        v0 = top0.get(t)
        cands.append({"src": f"wiki-{wiki}", "title": t, "en_title": t if wiki == "en" else None,
                      "ja_title": t if wiki == "ja" else None, f"views_d1_{wiki}": v, f"views_d0_{wiki}": v0,
                      f"d0_floor_{wiki}": floor0})

# ---------- 2. GDACS ----------
def gdacs():
    out = []
    for et in ("EQ", "TC", "FL", "VO", "DR", "WF"):
        j = getj(f"https://www.gdacs.org/gdacsapi/api/events/geteventlist/MAP?eventtype={et}&alertlevel=Orange;Red", tries=1)
        if not j: continue
        best = {}
        for f in j.get("features", []):
            p = f["properties"]
            lvl = {"Red": 3, "Orange": 2}.get(p.get("alertlevel"))
            if not lvl: continue          # API のフィルタが効かず Green も返るため自前で除外
            if not p.get("iscurrent"): continue
            to = datetime.fromisoformat(p["todate"])
            if (D1 + timedelta(days=1)) - to > timedelta(days=3): continue
            if et == "DR": continue        # 干ばつは長期・緩慢で日次ニュースの指標に不向き(除外理由として記録)
            k = p["eventid"]
            if k not in best or lvl > best[k]["alert"]:
                best[k] = {"src": "gdacs", "title": p.get("name"), "eventname": p.get("eventname"), "type": et,
                           "alert": lvl, "country": p.get("country"),
                           "severity": (p.get("severitydata") or {}).get("severitytext"),
                           "from": p.get("fromdate"), "to": p.get("todate"), "url": (p.get("url") or {}).get("report")}
        out += best.values()
    return out

# ---------- 3. USGS ----------
def usgs():
    j = getj("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_day.geojson")
    out = []
    for f in (j or {}).get("features", []):
        p = f["properties"]
        out.append({"src": "usgs", "title": p.get("title"), "mag": p.get("mag"), "sig": p.get("sig"),
                    "pager_alert": p.get("alert"), "tsunami": p.get("tsunami"), "place": p.get("place")})
    return out

disasters = gdacs()
quakes = usgs()

# ---------- 4. GDELT DOC 2.0 ----------
STOP = {"the", "and", "of", "in", "for", "election", "elections"}
def gdelt_query(c):
    if c["src"] == "gdacs":
        nm = c.get("eventname") or ""
        base = f'"cyclone {nm.title()}"' if c["type"] == "TC" and nm else f'"{c["title"]}"'
        return base
    if c["src"] == "usgs":
        return f'earthquake "{c["place"].split(" of ")[-1]}"'
    t = c.get("en_title")
    if not t:
        jt = re.sub(r"_\(.*?\)$", "", c.get("ja_title") or "")
        return f'"{jt}"' if jt else None
    t = re.sub(r"_\(.*?\)$", "", t).replace("_", " ")
    t = re.sub(r"^\d{4} ", "", t)            # 先頭の年は本文に出ないことが多い
    words = t.split()
    if len(words) <= 4:
        return f'"{t}"'
    keep = [w for w in words if len(w) >= 3 and w.lower() not in STOP]
    return " ".join(keep[:5])

GCACHE = f"{OUT}/gdelt_cache_{DAY}.json"
try: _gc = json.load(open(GCACHE))
except Exception: _gc = {}
def gdelt(q):
    if q in _gc:
        r = dict(_gc[q]); r["urls"] = set(r["urls"]); return r
    r = _gdelt(q)
    if r:
        _gc[q] = dict(r, urls=sorted(r["urls"])); json.dump(_gc, open(GCACHE, "w"), ensure_ascii=False)
    return r
def _gdelt(q):
    u = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(
        {"query": q, "mode": "artlist", "maxrecords": 250, "format": "json", "timespan": "24h"})
    time.sleep(15)                             # 公式の制限: 5秒に1回
    st, b = get(u, tries=4, wait=10)
    if st != 200: return None
    try:
        arts = json.loads(b).get("articles", [])
    except Exception:
        LOG.append(f"GDELT non-JSON for {q!r}: {b[:80]!r}"); return None
    return {"n_articles": len(arts), "n_domains": len({a["domain"] for a in arts}),
            "n_langs": len({a["language"] for a in arts}), "n_countries": len({a["sourcecountry"] for a in arts}),
            "n_japan_src": sum(1 for a in arts if a.get("sourcecountry") == "Japan"),
            "capped": len(arts) >= 250, "urls": {a["url"] for a in arts},
            "sample": [a["title"] for a in arts[:3]], "titles": [a["title"] for a in arts]}

allc = cands + disasters + quakes
for i, c in enumerate(allc):
    print(f"[{i+1}/{len(allc)}] GDELT", c["title"], flush=True)
    q = gdelt_query(c)
    c["gdelt_q"] = q
    c["gdelt"] = gdelt(q) if q else None

# ---------- 5. 点数化 ----------
W = {
 "spread_domains": 30,  # 報じた媒体数(対数)。広く報じられたかを最も直接に表すので最大の重み
 "spread_langs": 15,    # 言語数。英語圏以外にも届いたか(米国偏りの抑制)を見る
 "spike": 15,           # 前々日比の急増度(log2)。「昨日起きた」ことの目印
 "views": 10,           # 閲覧数の絶対量(対数)。関心の大きさ。ただし娯楽寄りに偏るので控えめ
 "damage": 25,          # 災害警戒レベル・地震の sig。人命・被害の大きさを直接表すので高め
 "japan": 5,            # 日本関連の加点。日本の読者向けだが、国内話題で世界枠が埋まらないよう小さく
}
def sc(c):
    g = c.get("gdelt") or {}
    s = {}
    s["spread_domains"] = W["spread_domains"] * min(1, math.log1p(g.get("n_domains", 0)) / math.log1p(250)) if g else 0
    s["spread_langs"] = W["spread_langs"] * min(1, g.get("n_langs", 0) / 10) if g else 0
    v1 = max([c.get(k) or 0 for k in ("views_d1_ja", "views_d1_en")] or [0])
    ratios = []
    for w in ("ja", "en"):
        a, b = c.get(f"views_d1_{w}"), c.get(f"views_d0_{w}")
        if a and b: ratios.append(a / b)
        elif a and c.get(f"d0_floor_{w}"):       # 前々日は上位1000圏外 → 比の下限値
            ratios.append(a / c[f"d0_floor_{w}"]); c["spike_is_lower_bound"] = True
    r = max(ratios) if ratios else None
    c["spike_ratio"] = round(r, 2) if r else None
    s["spike"] = W["spike"] * min(1, max(0, math.log2(r)) / 4) if r else 0   # 16倍で満点
    s["views"] = W["views"] * min(1, math.log10(v1) / 6) if v1 else 0        # 100万で満点
    dmg = 0
    if c["src"] == "gdacs": dmg = c["alert"] / 3
    if c["src"] == "usgs":
        dmg = max(min(1, (c.get("sig") or 0) / 1000), {"red": 1, "orange": .8, "yellow": .5}.get(c.get("pager_alert"), 0))
    s["damage"] = W["damage"] * dmg
    jp = "Japan" in (c.get("country") or "") or (g.get("n_japan_src", 0) >= 3)
    s["japan"] = W["japan"] if jp else 0
    c["score_parts"] = {k: round(v, 1) for k, v in s.items()}
    c["score"] = round(sum(s.values()), 1)
for c in allc: sc(c)
for c in allc:
    g = c.get("gdelt") or {}
    heads = g.get("titles") or []
    if c["src"].startswith("wiki") and heads:
        share = sum(1 for h in heads if ENT_WORDS.search(h)) / len(heads)
        c["ent_share"] = round(share, 2)
        if share >= 0.4:
            excluded.append({"wiki": c["src"], "title": c["title"], "views": c.get("views_d1_ja") or c.get("views_d1_en"),
                             "category": "芸能/スポーツ(GDELT見出し)", "by": f"gdelt ent_share={share:.2f}"})
            c["excluded"] = True
allc = [c for c in allc if not c.get("excluded")]

# ---------- 6. 同一テーマ判定(最大2件) ----------
THEME_RULES = [("US elections 2026", re.compile(r"(United_States.*election|midterm|Senate_election|House_of_Representatives_election|Democratic_Party_\(United_States\)|Republican_Party_\(United_States\))", re.I))]
parent = {id(c): id(c) for c in allc}
def find(x):
    while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
    return x
def union(a, b): parent[find(id(a))] = find(id(b))
for name, rx in THEME_RULES:
    grp = [c for c in allc if rx.search(c.get("en_title") or c.get("title") or "")]
    for a in grp[1:]: union(a, grp[0])
for i, a in enumerate(allc):         # GDELT 記事 URL の重なりで同一テーマを推定
    ua = (a.get("gdelt") or {}).get("urls") or set()
    for b in allc[i + 1:]:
        ub = (b.get("gdelt") or {}).get("urls") or set()
        if ua and ub and len(ua & ub) / min(len(ua), len(ub)) >= 0.3:
            union(a, b)
groups = {}
for c in allc: groups.setdefault(find(id(c)), []).append(c)
for gid, cs in groups.items():
    lead = max(cs, key=lambda x: x["score"])
    for c in cs: c["theme"] = lead.get("en_title") or lead["title"]

ranked = sorted(allc, key=lambda c: -c["score"])
top10 = ranked[:10]
final, used = [], {}
for c in ranked:
    if used.get(c["theme"], 0) >= 2: continue
    final.append(c); used[c["theme"]] = used.get(c["theme"], 0) + 1
    if len(final) == 5: break

def clean(c):
    d = {k: v for k, v in c.items() if k != "gdelt"}
    if c.get("gdelt"): d["gdelt"] = {k: v for k, v in c["gdelt"].items() if k not in ("urls", "titles")}
    return d
json.dump({"day": DAY, "weights": W, "ranked": [clean(c) for c in ranked], "top10": [clean(c) for c in top10],
           "final5": [clean(c) for c in final], "excluded": excluded, "log": LOG},
          open(f"{OUT}/result_{DAY}.json", "w"), ensure_ascii=False, indent=1)
print(f"candidates={len(allc)} excluded={len(excluded)} log={len(LOG)}")
for c in top10:
    g = c.get("gdelt") or {}
    print(c["score"], c["src"], c.get("title"), c.get("en_title"), "| dom", g.get("n_domains"), "lang", g.get("n_langs"),
          "| spike", c.get("spike_ratio"), "| theme", c["theme"], c["score_parts"])
print("FINAL:", [c.get("title") for c in final])
print("\n".join(LOG))
