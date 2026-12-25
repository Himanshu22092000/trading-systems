"""RSS news + headline sentiment (free). Cached 30 min."""
import urllib.request, xml.etree.ElementTree as ET, os, time, json, re
CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
FEEDS = {
 "IN": ["https://www.moneycontrol.com/rss/marketreports.xml",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"],
 "US": ["https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US",
        "https://www.marketwatch.com/rss/topstories"],
}
POS = set("surge jump rally gain profit growth beat upgrade record high strong buy order win expansion".split())
NEG = set("fall drop crash loss decline miss downgrade weak sell fraud probe debt default cut warning".split())

def headlines(market: str) -> list:
    path = os.path.join(CACHE, f"news_{market}.json")
    if os.path.exists(path) and time.time()-os.path.getmtime(path) < 1800:
        return json.load(open(path))
    out = []
    for url in FEEDS[market]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
            root = ET.fromstring(urllib.request.urlopen(req, timeout=15).read())
            out += [e.text for e in root.iter("title") if e.text][1:30]
        except Exception:
            continue
    json.dump(out, open(path,"w")); return out

def sentiment_score(market: str, keywords: list = None) -> float:
    hs = headlines(market)
    if keywords:
        hs = [h for h in hs if any(k.lower() in h.lower() for k in keywords)] or hs
    pos = sum(len(POS & set(re.findall(r"[a-z]+", h.lower()))) for h in hs)
    neg = sum(len(NEG & set(re.findall(r"[a-z]+", h.lower()))) for h in hs)
    if pos+neg == 0: return 50.0
    return round(50 + 25*(pos-neg)/max(pos+neg,5), 1)  # damped, never extreme
