#!/usr/bin/env python3
"""各国主要媒体の RSS から話題を束ね、「何組の媒体群が報じたか」で点数化する試作。

使い方: python3 -I rss_score.py <出力ディレクトリ> [窓の時間数=24]
"""
import email.utils, html, json, math, re, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
HOURS = int(sys.argv[2]) if len(sys.argv) > 2 else 24
NOW = datetime.now(timezone.utc)
UA = "news-scoring-prototype/0.1"

# 地域 × 傾向 の組。取得不可/更新停止の媒体は disabled に理由を残す
PANEL = {
 "米国・リベラル": {"NYT": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
                   "NPR": "https://feeds.npr.org/1004/rss.xml"},
 "米国・保守": {"Fox": "https://moxie.foxnews.com/google-publisher/world.xml"},
 "英国": {"BBC": "https://feeds.bbci.co.uk/news/world/rss.xml",
          "Guardian": "https://www.theguardian.com/world/rss"},
 "欧州大陸": {"DW": "https://rss.dw.com/rdf/rss-en-all",
             "France24": "https://www.france24.com/en/rss"},
 "中東": {"AlJazeera": "https://www.aljazeera.com/xml/rss/all.xml"},
 "アジア": {"SCMP": "https://www.scmp.com/rss/91/feed/",
           "TimesOfIndia": "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"},
 "ロシア国営": {"TASS": "https://tass.com/rss/v2.xml"},
}
DISABLED = {"WSJ": "RSS 更新停止(最新 2025-01-27)", "Xinhua": "RSS 更新停止(最新 2018-01-24)",
            "NHK": "RSS 更新停止(最新 2026-08-08)", "Telegraph": "HTTP 402", "CNN": "DNS 解決不可"}

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def parse_date(s):
    s = (s or "").strip()
    if not s: return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except Exception:
        try: d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def text(el):
    return html.unescape(re.sub(r"<[^>]+>", " ", "".join(el.itertext()) if el is not None else "")).strip()

def items(xml):
    root = ET.fromstring(xml)
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"): continue
        f = {c.tag.split("}")[-1]: c for c in it}
        d = None
        for k in ("pubDate", "date", "published", "updated"):
            if k in f: d = parse_date(f[k].text); break
        link = f.get("link")
        link = (link.text or link.get("href")) if link is not None else None
        yield {"title": text(f.get("title")), "desc": text(f.get("description") or f.get("summary"))[:300],
               "date": d, "link": link}

arts, feed_log = [], []
for grp, outlets in PANEL.items():
    for name, url in outlets.items():
        try:
            its = list(items(fetch(url)))
        except Exception as e:
            feed_log.append({"outlet": name, "status": f"ERR {type(e).__name__}"}); continue
        fresh = [i for i in its if i["date"] and NOW - i["date"] <= timedelta(hours=HOURS)]
        feed_log.append({"outlet": name, "group": grp, "items": len(its), "in_window": len(fresh)})
        for i in fresh:
            i.update(outlet=name, group=grp); arts.append(i)

# ---------- 話題の束ね(見出し+要約の語の重なり、IDF 重み) ----------
STOP = set("""a an the and or of to in on for at by with from as is are was were be been has have had it its this that
these those after over into about amid says said say new news world latest live update updates video watch more than
what who why how when where will would could can may might not no his her their they them he she we you our us
up out off against between under during before while one two three first last year years day days week
also just other some many most much people""".split())
def toks(s):
    w = re.findall(r"[a-z][a-z'\-]+", s.lower())
    return [x.strip("'-").removesuffix("'s") for x in w if len(x) >= 3 and x not in STOP]
for a in arts:
    a["tk"] = set(toks(a["title"])) | set(toks(a["desc"])[:25])
df = {}
for a in arts:
    for t in a["tk"]: df[t] = df.get(t, 0) + 1
N = max(1, len(arts))
idf = {t: math.log(N / c) for t, c in df.items()}

def sim(a, b):
    sh = a["tk"] & b["tk"]
    if len(sh) < 3: return 0
    w = sum(idf[t] for t in sh)
    return w / min(sum(idf[t] for t in a["tk"]), sum(idf[t] for t in b["tk"]))

par = list(range(len(arts)))
def find(x):
    while par[x] != x: par[x] = par[par[x]]; x = par[x]
    return x
pairs = []
for i in range(len(arts)):
    for j in range(i + 1, len(arts)):
        s = sim(arts[i], arts[j])
        if s >= 0.30: pairs.append((s, i, j))
for s, i, j in sorted(pairs, reverse=True):
    ri, rj = find(i), find(j)
    if ri == rj: continue
    par[ri] = rj
clusters = {}
for i, a in enumerate(arts): clusters.setdefault(find(i), []).append(a)

# ---------- GDACS(被害) ----------
def gdacs():
    out = []
    for et in ("EQ", "TC", "FL", "WF"):
        try: j = json.loads(fetch(f"https://www.gdacs.org/gdacsapi/api/events/geteventlist/MAP?eventtype={et}"))
        except Exception: continue
        seen = {}
        for f in j.get("features", []):
            p = f["properties"]; lv = {"Red": 3, "Orange": 2}.get(p.get("alertlevel"))
            if not lv or not p.get("iscurrent"): continue
            if NOW - parse_date(p["todate"] + "+00:00") > timedelta(days=3): continue
            k = p["eventid"]
            if k not in seen or lv > seen[k]["alert"]:
                seen[k] = {"alert": lv, "name": p.get("name"), "eventname": (p.get("eventname") or "").lower(),
                           "country": p.get("country"), "type": et,
                           "severity": (p.get("severitydata") or {}).get("severitytext")}
        out += seen.values()
    return out
disasters = gdacs()

NUMW = {"dozens": 24, "scores": 40, "hundreds": 200, "thousands": 2000}
DEATH = re.compile(r"(\d[\d,]*|dozens|scores|hundreds|thousands)\s+(?:people\s+|civilians\s+|are\s+|were\s+)?(?:killed|dead|die|died|deaths|death toll)", re.I)
JAPAN = re.compile(r"\b(japan|japanese|tokyo|takaichi|osaka|okinawa)\b", re.I)

W = {"groups": 40,   # 報じた「組」の数。地域・傾向をまたいで報じられたかを最重視(米国偏り対策の中心)
     "outlets": 15,  # 報じた媒体数。組数を補う広がりの指標
     "articles": 10, # 記事本数。各社が複数本を割いた=扱いの大きさ
     "damage": 30,   # 見出しの死者数 + GDACS 警戒レベル。人命被害を直接表す
     "japan": 5}     # 日本関連。日本の読者向けの小さな加点
NG = len(PANEL); NO = sum(len(v) for v in PANEL.values())

topics = []
for cs in clusters.values():
    groups = sorted({a["group"] for a in cs}); outlets = sorted({a["outlet"] for a in cs})
    alltext = " ".join(a["title"] + " " + a["desc"] for a in cs)
    deaths = []
    for m in DEATH.finditer(alltext):
        v = m.group(1).lower().replace(",", "")
        n = NUMW.get(v) if v in NUMW else int(v)
        if n and n < 1_000_000: deaths.append(n)
    dmax = max(deaths) if deaths else 0
    ev = [d for d in disasters if d["eventname"] and d["eventname"] in alltext.lower()]
    alert = max([d["alert"] for d in ev], default=0)
    dmg = max(min(1, math.log10(dmax + 1) / 3) if dmax else 0, alert / 3)
    s = {"groups": W["groups"] * len(groups) / NG, "outlets": W["outlets"] * len(outlets) / NO,
         "articles": W["articles"] * min(1, math.log2(len(cs)) / 4), "damage": W["damage"] * dmg,
         "japan": W["japan"] if JAPAN.search(alltext) else 0}
    # 代表見出し: 束の中で他記事との類似度合計が最大のもの
    rep = max(cs, key=lambda a: sum(sim(a, b) for b in cs))
    topics.append({"headline": rep["title"], "rep_outlet": rep["outlet"], "n_articles": len(cs),
                   "n_outlets": len(outlets), "n_groups": len(groups), "groups": groups, "outlets": outlets,
                   "deaths_in_headlines_max": dmax or None, "gdacs": ev or None,
                   "score": round(sum(s.values()), 1), "parts": {k: round(v, 1) for k, v in s.items()},
                   "titles": [f'{a["outlet"]}: {a["title"]}' for a in cs][:12],
                   "_tk": set().union(*[a["tk"] for a in cs])})
# GDACS 事象で記事束に対応がないものも候補に
for d in disasters:
    if not any(t["gdacs"] and d in t["gdacs"] for t in topics):
        topics.append({"headline": f'GDACS {d["name"]} ({d["country"]})', "n_articles": 0, "n_outlets": 0,
                       "n_groups": 0, "groups": [], "outlets": [], "gdacs": [d], "deaths_in_headlines_max": None,
                       "score": round(W["damage"] * d["alert"] / 3, 1), "parts": {"damage": round(W["damage"] * d["alert"] / 3, 1)},
                       "titles": [], "_tk": set()})

ranked = sorted(topics, key=lambda t: -t["score"])
# 同一テーマ: 束どうしの語の重なり(上位語)で判定
def topwords(t, k=8):
    # 束の見出しに多く出る語のうち、全体で珍しい語(IDF 高)を優先
    cnt = {w: sum(1 for x in t["titles"] if w in x.lower()) for w in t["_tk"]}
    return set(sorted((w for w in cnt if cnt[w] >= 1), key=lambda w: -(cnt[w] * idf.get(w, 0)))[:k])
for t in ranked: t["_tw"] = topwords(t)
themes = []
for t in ranked:
    for th in themes:
        if len(t["_tw"] & th["tw"]) >= 3:
            t["theme"] = th["id"]; break
    else:
        themes.append({"id": t["headline"], "tw": t["_tw"]}); t["theme"] = t["headline"]
final, used = [], {}
for t in ranked:
    if used.get(t["theme"], 0) >= 2: continue
    final.append(t); used[t["theme"]] = used.get(t["theme"], 0) + 1
    if len(final) == 5: break

clean = lambda t: {k: v for k, v in t.items() if not k.startswith("_")}
json.dump({"generated": NOW.isoformat(), "window_hours": HOURS, "weights": W, "feeds": feed_log,
           "disabled": DISABLED, "n_articles": len(arts), "top10": [clean(t) for t in ranked[:10]],
           "final5": [clean(t) for t in final], "all": [clean(t) for t in ranked]},
          open(f"{OUT}/rss_result.json", "w"), ensure_ascii=False, indent=1, default=str)
print("feeds:", feed_log)
print("articles in window:", len(arts), "clusters:", len(clusters))
for t in ranked[:15]:
    print(t["score"], t["n_groups"], t["n_outlets"], t["n_articles"], t["deaths_in_headlines_max"], "|", t["headline"][:90], "| theme:", t["theme"][:40])
print("FINAL:"); [print(" ", t["score"], t["headline"]) for t in final]
