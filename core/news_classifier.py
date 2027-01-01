"""News event classifier (FinGPT lesson, lexicon edition): classify
headlines into event types with polarity, instead of one blunt sentiment
number. Deterministic, auditable, no model download, no fine-tuning.
Event weights reflect typical market impact; earnings/fraud >> generic."""
import re

EVENTS = {
    "earnings_beat": (["beat", "beats", "profit jumps", "net profit rises",
                       "record profit", "strong results"], +2),
    "earnings_miss": (["miss", "misses", "profit falls", "net loss",
                       "weak results", "profit drops"], -2),
    "guidance_up": (["raises guidance", "upgrades outlook", "raises forecast"], +2),
    "guidance_down": (["cuts guidance", "lowers outlook", "cuts forecast",
                       "profit warning"], -2),
    "order_win": (["order win", "wins order", "bags order", "contract win",
                   "secures order"], +1.5),
    "rating_up": (["upgrade", "upgraded", "buy rating", "target price raised"], +1),
    "rating_down": (["downgrade", "downgraded", "sell rating",
                     "target price cut"], -1),
    "fraud_probe": (["fraud", "probe", "investigation", "sebi notice",
                     "ed raid", "scam"], -3),
    "default_risk": (["default", "insolvency", "bankruptcy", "debt restructuring"], -3),
    "expansion": (["expansion", "new plant", "capacity addition", "acquisition",
                   "acquires"], +1),
    "takeover": (["takeover", "take over", "acquire stake", "acquires stake",
                  "buy stake", "strategic stake", "open offer",
                  "majority stake", "controlling stake"], +2.5),
    "buyback_dividend": (["buyback", "dividend", "bonus shares"], +1),
    "stake_sale": (["stake sale", "promoter sells", "ofs"], -0.5),
    "block_deal": (["block deal", "bulk deal"], +0.5),
    "regulatory_win": (["approval", "approved", "licence", "license granted"], +1),
    "regulatory_hit": (["ban", "penalty", "fine", "show cause", "rejected"], -1.5),
}

_NEGATORS = {"no", "not", "never", "without", "denies", "denied", "deny"}

def _negated(h: str, start: int) -> bool:
    # Negator within the 3 words before a match ("no default risk",
    # "denies fraud", "rules out bankruptcy") cancels that occurrence.
    clause = re.split(r"[,;]|\bbut\b", h[:start])[-1]
    words = re.findall(r"[a-z']+", clause)[-3:]
    return bool(_NEGATORS & set(words)) or words[-2:] == ["rules", "out"]

def classify(headline: str) -> dict:
    # Fail closed: a corrupt (non-string) headline from a feed used to
    # crash classify/news_score and take the whole scan down with it.
    if not isinstance(headline, str) or not headline.strip():
        return {"headline": headline, "events": [], "impact": 0,
                "polarity": "neutral"}
    h = headline.lower()
    hits = []
    for event, (phrases, weight) in EVENTS.items():
        # word-boundary match: "report" must not trigger "probe";
        # a negated occurrence ("no default") must not trigger either
        if any(not _negated(h, m.start())
               for p in phrases
               for m in re.finditer(rf"\b{re.escape(p)}\b", h)):
            hits.append({"event": event, "weight": weight})
    score = sum(x["weight"] for x in hits)
    return {"headline": headline, "events": hits, "impact": score,
            "polarity": "positive" if score > 0 else
                        "negative" if score < 0 else "neutral"}

def news_score(headlines: list, keywords: list = None) -> dict:
    """Damped 0-100 score from classified events. Relevant headlines count
    double; generic market headlines count half. Never extreme (25-75)."""
    from .news import matches_keyword
    # Fail closed: a bare-string headline must be one headline, not
    # iterated per character (silently scoring neutral); any other
    # non-list container (int/dict/...) abstains instead of crashing.
    if isinstance(headlines, str):
        headlines = [headlines]
    elif not isinstance(headlines, (list, tuple)):
        headlines = []
    total, classified = 0.0, []
    for h in headlines:
        c = classify(h)
        if c["impact"] == 0:
            continue
        relevant = matches_keyword(h, keywords) if keywords else False
        total += c["impact"] * (2.0 if relevant else 0.5)
        classified.append(c)
    score = 50 + max(-25.0, min(25.0, total * 2.5))
    return {"score": round(score, 1), "classified": classified[:10],
            "event_count": len(classified)}

_ARCHIVE_MARKETS = {"IN", "US"}  # must match core.news.FEEDS keys

def archive_headlines(market: str, headlines: list, date_str: str):
    """Append today's headlines to a dated archive so future backtests have
    point-in-time news instead of the RSS mirage (only today's feed)."""
    import datetime, os, json
    # Fail closed: market goes into a file path, so an unvalidated value
    # ("../../x") is path traversal. Allowlist only; corrupt date or
    # headline container writes nothing rather than archiving garbage.
    if not isinstance(market, str) or market not in _ARCHIVE_MARKETS:
        return
    try:
        datetime.date.fromisoformat(date_str)
    except (TypeError, ValueError):
        return
    if isinstance(headlines, str):
        headlines = [headlines]
    elif not isinstance(headlines, (list, tuple)):
        return
    data_dir = os.path.realpath(os.path.join(os.path.dirname(__file__),
                                             "..", "data"))
    path = os.path.join(data_dir, f"news_archive_{market}.jsonl")
    if os.path.dirname(os.path.realpath(path)) != data_dir:
        return
    os.makedirs(data_dir, exist_ok=True)
    seen = set()
    if os.path.exists(path):
        for line in open(path):
            try:
                seen.add(json.loads(line)["headline"])
            except Exception:
                pass
    with open(path, "a") as f:
        for h in headlines:
            if isinstance(h, str) and h.strip() and h not in seen:
                seen.add(h)
                f.write(json.dumps({"date": date_str, "headline": h}) + "\n")
