"""RSS news + headline sentiment (free). Cached 5 min (intraday news
must not lag; 30-min cache missed a takeover move on 28 Dec 2026)."""
import urllib.request, xml.etree.ElementTree as ET, os, time, json, re, datetime
CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
CACHE_TTL = 300
FEEDS = {
 "IN": ["https://www.moneycontrol.com/rss/marketreports.xml",
        "https://www.moneycontrol.com/rss/business.xml",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://www.livemint.com/rss/markets",
        "https://www.business-standard.com/rss/markets-106.rss"],
 "US": ["https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US",
        "https://www.marketwatch.com/rss/topstories"],
}
POS = set("surge jump rally gain profit growth beat upgrade record high strong buy order win expansion takeover acquire acquisition stake approval approved block deal".split())
NEG = set("fall drop crash loss decline miss downgrade weak sell fraud probe debt default cut warning ban penalty rejected".split())
_STOPWORDS = {"the", "a", "an", "new", "and", "of", "in", "on", "at", "for", "us", "it", "inc", "ltd", "corp", "co"}

def matches_keyword(headline: str, keywords: list) -> bool:
    """Word-boundary match avoiding false positives on short words/tickers."""
    if not isinstance(headline, str) or not keywords:
        return False
    if isinstance(keywords, str):
        keywords = [keywords]
    if not isinstance(keywords, (list, tuple, set)):
        return False
    for k in keywords:
        if not isinstance(k, str):
            continue
        k = k.strip()
        if not k or k.lower() in _STOPWORDS:
            continue
        if len(k) <= 2:
            # Match 1-2 char tickers case-sensitively only (e.g. 'MA', 'V', 'GE')
            if k.isupper() and re.search(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", headline):
                return True
        elif re.search(rf"\b{re.escape(k)}\b", headline, flags=re.IGNORECASE):
            return True
    return False

def headlines(market: str) -> list:
    if market not in FEEDS:  # unknown/corrupt market: no news, never crash/traverse
        return []
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"news_{market}.json")
    if os.path.exists(path) and time.time()-os.path.getmtime(path) < CACHE_TTL:
        try:
            cached = json.load(open(path))
        except Exception:
            cached = None
        if isinstance(cached, list):
            return [h for h in cached if isinstance(h, str)]
        # corrupt cache falls through to a refetch
    out = []
    for url in FEEDS[market]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
            root = ET.fromstring(urllib.request.urlopen(req, timeout=15).read())
            out += [e.text for e in root.iter("title") if e.text][1:60]
        except Exception:
            continue
    json.dump(out, open(path,"w"))
    if out:
        try:
            from .news_classifier import archive_headlines
            archive_headlines(market, out, datetime.date.today().isoformat())
        except Exception:
            pass
    return out

def sentiment_score(market: str, keywords: list = None) -> float:
    hs = [h for h in headlines(market) if isinstance(h, str)]
    if keywords:
        hs = [h for h in hs if matches_keyword(h, keywords)] or hs
    pos = sum(len(POS & set(re.findall(r"[a-z]+", h.lower()))) for h in hs)
    neg = sum(len(NEG & set(re.findall(r"[a-z]+", h.lower()))) for h in hs)
    if pos+neg == 0: return 50.0
    return round(50 + 25*(pos-neg)/max(pos+neg,5), 1)  # damped, never extreme
