#!/usr/bin/env python3
"""各国主要媒体の経済・ビジネス面 RSS から話題を束ね、「何組の媒体群が報じたか」で点数化する試作(経済版)。

使い方: python3 -I rss_econ.py <出力ディレクトリ> [窓の時間数=24]
"""
import email.utils, html, json, math, re, sys, urllib.request
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
HOURS = int(sys.argv[2]) if len(sys.argv) > 2 else 24
NOW = datetime.now(timezone.utc)
UA = "news-scoring-prototype/0.1"
SIM_TH = float(sys.argv[3]) if len(sys.argv) > 3 else 0.25
MIN_SHARED = int(sys.argv[4]) if len(sys.argv) > 4 else 2

ECON = re.compile(r"\b(econom\w*|market\w*|stocks?|shares?|bonds?|yields?|inflation|interest rates?|rate (?:cut|hike)s?|"
                  r"central bank|fed|federal reserve|ecb|boj|bank of (?:japan|england)|gdp|growth|recession|tariffs?|trade|"
                  r"exports?|imports?|oil|opec|gas|currency|dollar|yen|yuan|euro|rupee|rouble|ruble|budget|debt|deficit|"
                  r"tax\w*|earnings|profits?|revenue|investors?|investment|bank\w*|jobs|unemployment|wages?|prices?|"
                  r"sanctions|imf|world bank|crypto|bitcoin|merger|acquisition|ipo)\b", re.I)

# 組 → 媒体 → (フィード URL 群, 記事の絞り込み)
PANEL = {
 "米国・リベラル": {"NYT": (["https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
                            "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml"], None),
                   "NPR": (["https://feeds.npr.org/1006/rss.xml", "https://feeds.npr.org/1017/rss.xml"], None)},
 "英国": {"BBC": (["https://feeds.bbci.co.uk/news/business/rss.xml"], None),
          "Guardian": (["https://www.theguardian.com/business/rss",
                        "https://www.theguardian.com/business/economics/rss"], None)},
 "欧州大陸": {"DW": (["https://rss.dw.com/rdf/rss-en-bus"], None),
             "France24": (["https://www.france24.com/en/business-tech/rss"], None)},
 "中東": {"AlJazeera": (["https://www.aljazeera.com/xml/rss/all.xml"], "econ_words")},
 "アジア": {"SCMP": (["https://www.scmp.com/rss/92/feed/", "https://www.scmp.com/rss/318421/feed/"], None),
           "TimesOfIndia": (["https://timesofindia.indiatimes.com/rssfeeds/1898055.cms"], None)},
 "ロシア国営": {"TASS": (["https://tass.com/rss/v2.xml"], "tass_econ")},
}
DISABLED = {"米国・保守": "Fox Business(moxie.foxnews.com/.../business.xml)が HTTP 400、WSJ Markets は RSS 更新停止(最新 2025-01-27)",
            "日本": "NHK の RSS 更新停止(最新 2026-08-08)"}

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def parse_date(s):
    s = (s or "").strip()
    if not s: return None
    try: d = email.utils.parsedate_to_datetime(s)
    except Exception:
        try: d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def text(el):
    return "" if el is None else html.unescape(re.sub(r"<[^>]+>", " ", "".join(el.itertext()))).strip()

def items(xml):
    for it in ET.fromstring(xml).iter():
        if it.tag.split("}")[-1] not in ("item", "entry"): continue
        f, cats = {}, []
        for c in it:
            t = c.tag.split("}")[-1]
            if t == "category": cats.append(text(c))
            else: f.setdefault(t, c)
        d = next((parse_date(f[k].text) for k in ("pubDate", "date", "published", "updated") if k in f), None)
        ln = f.get("link")
        ln = (ln.text or ln.get("href")) if ln is not None else None
        yield {"title": text(f.get("title")), "desc": text(f.get("description") if "description" in f else f.get("summary"))[:300],
               "date": d, "link": (ln or "").strip(), "cats": cats}

def keep(i, rule):
    if rule == "econ_words": return bool(ECON.search(i["title"]))
    if rule == "tass_econ": return any(c in ("Business & Economy", "Oil & gas industry") for c in i["cats"])
    return True

arts, feed_log = [], []
for grp, outlets in PANEL.items():
    for name, (urls, rule) in outlets.items():
        seen, n_all, n_win = set(), 0, 0
        for url in urls:
            try: its = list(items(fetch(url)))
            except Exception as e:
                feed_log.append({"outlet": name, "url": url, "status": f"ERR {type(e).__name__} {getattr(e, 'code', '')}"}); continue
            for i in its:
                key = i["link"] or i["title"]
                if key in seen: continue          # 同じ媒体の複数フィードの重複を除く
                seen.add(key); n_all += 1
                if not (i["date"] and NOW - i["date"] <= timedelta(hours=HOURS) and keep(i, rule)): continue
                n_win += 1; i.update(outlet=name, group=grp); arts.append(i)
        feed_log.append({"outlet": name, "group": grp, "items": n_all, "used": n_win})

STOP = set("""a an the and or of to in on for at by with from as is are was were be been has have had it its this that
these those after over into about amid says said say new news world latest live update updates video watch more than
what who why how when where will would could can may might not no his her their they them he she we you our us
up out off against between under during before while one two three first last year years day days week month
also just other some many most much people business economy""".split())
def toks(s):
    w = re.findall(r"[a-z][a-z'\-]+", s.lower())
    out = []
    for x in w:
        x = x.strip("'-").removesuffix("'s")
        if len(x) < 3 or x in STOP: continue
        if len(x) > 4 and x.endswith("ies"): x = x[:-3] + "y"
        elif len(x) > 4 and x.endswith("s") and not x.endswith("ss"): x = x[:-1]
        out.append(x)
    return out
for a in arts: a["tk"] = set(toks(a["title"])) | set(toks(a["desc"])[:25])
df = {}
for a in arts:
    for t in a["tk"]: df[t] = df.get(t, 0) + 1
N = max(1, len(arts)); idf = {t: math.log(N / c) for t, c in df.items()}

def sim(a, b):
    sh = a["tk"] & b["tk"]
    if len(sh) < MIN_SHARED: return 0
    return sum(idf[t] for t in sh) / min(sum(idf[t] for t in a["tk"]), sum(idf[t] for t in b["tk"]))

par = list(range(len(arts)))
def find(x):
    while par[x] != x: par[x] = par[par[x]]; x = par[x]
    return x
for i in range(len(arts)):
    for j in range(i + 1, len(arts)):
        if sim(arts[i], arts[j]) >= SIM_TH: par[find(i)] = find(j)
clusters = {}
for i, a in enumerate(arts): clusters.setdefault(find(i), []).append(a)

MACRO = re.compile(r"\b(central bank|fed|federal reserve|ecb|boj|bank of (?:japan|england)|interest rates?|rate (?:cut|hike)s?|"
                   r"inflation|gdp|recession|tariffs?|trade (?:war|deal|talks)|opec|oil prices?|currency|dollar|yen|yuan|"
                   r"bond yields?|treasur\w+|imf|sanctions|budget|deficit|debt ceiling|jobs report|unemployment|markets?)\b", re.I)
PCT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|per ?cent|percent)", re.I)
JAPAN = re.compile(r"\b(japan\w*|tokyo|yen|boj|bank of japan|nikkei|toyota|sony|softbank|honda|nissan|takaichi)\b", re.I)

W = {"groups": 45,   # 報じた組の数。地域・傾向をまたいで報じられたかを最重視(米国偏り対策の中心)
     "outlets": 15,  # 報じた媒体数。組数を補う広がり
     "articles": 10, # 記事本数。各社が複数本を割いた=扱いの大きさ
     "macro": 15,    # 金融政策・物価・関税・為替・原油など、個社でなく経済全体に効く話題か
     "japan": 15}    # 円・日銀・日本企業など。日本の読者に直接響くので経済版では厚め
NG = len(PANEL); NO = sum(len(v) for v in PANEL.values())

topics = []
for cs in clusters.values():
    groups = sorted({a["group"] for a in cs}); outlets = sorted({a["outlet"] for a in cs})
    alltext = " ".join(a["title"] + " " + a["desc"] for a in cs)
    macro_hits = sorted({m.group(0).lower() for m in MACRO.finditer(alltext)})
    pcts = [float(m.group(1)) for m in PCT.finditer(" ".join(a["title"] for a in cs))]
    jp = sorted({m.group(0).lower() for m in JAPAN.finditer(alltext)})
    s = {"groups": W["groups"] * len(groups) / NG, "outlets": W["outlets"] * len(outlets) / NO,
         "articles": W["articles"] * min(1, math.log2(len(cs)) / 4),
         "macro": W["macro"] * min(1, len(macro_hits) / 2), "japan": W["japan"] if jp else 0}
    rep = max(cs, key=lambda a: sum(sim(a, b) for b in cs))
    topics.append({"headline": rep["title"], "rep_outlet": rep["outlet"], "n_articles": len(cs),
                   "n_outlets": len(outlets), "n_groups": len(groups), "groups": groups, "outlets": outlets,
                   "macro_terms": macro_hits, "pct_in_headlines": pcts or None, "japan_terms": jp or None,
                   "score": round(sum(s.values()), 1), "parts": {k: round(v, 1) for k, v in s.items()},
                   "titles": [f'{a["outlet"]}: {a["title"]}' for a in cs][:12], "_tk": set().union(*[a["tk"] for a in cs])})

ranked = sorted(topics, key=lambda t: (-t["score"], -t["n_articles"]))
def topwords(t, k=8):
    cnt = {w: sum(1 for x in t["titles"] if w in x.lower()) for w in t["_tk"]}
    return set(sorted(cnt, key=lambda w: -(cnt[w] * idf.get(w, 0)))[:k])
themes, final, used = [], [], {}
for t in ranked:
    tw = topwords(t)
    th = next((h for h in themes if len(tw & h["tw"]) >= 3), None)
    if th is None: th = {"id": t["headline"], "tw": tw}; themes.append(th)
    t["theme"] = th["id"]
for t in ranked:
    if t["n_groups"] < 2: continue            # 1組だけの話題は選ばない
    if used.get(t["theme"], 0) >= 2: continue
    final.append(t); used[t["theme"]] = used.get(t["theme"], 0) + 1
    if len(final) == 5: break

clean = lambda t: {k: v for k, v in t.items() if not k.startswith("_")}
json.dump({"generated": NOW.isoformat(), "window_hours": HOURS, "weights": W, "feeds": feed_log, "disabled": DISABLED,
           "n_articles": len(arts), "top10": [clean(t) for t in ranked[:10]], "final5": [clean(t) for t in final],
           "all": [clean(t) for t in ranked]}, open(f"{OUT}/rss_econ_result.json", "w"), ensure_ascii=False, indent=1, default=str)
print("feeds:"); [print(" ", f) for f in feed_log]
print("articles:", len(arts), "clusters:", len(clusters))
for t in ranked[:12]:
    print(t["score"], t["parts"], t["n_groups"], t["n_outlets"], t["n_articles"], "|", t["headline"][:85], "| jp", t["japan_terms"], "| pct", t["pct_in_headlines"])
print("FINAL:"); [print(" ", t["score"], t["headline"]) for t in final]
