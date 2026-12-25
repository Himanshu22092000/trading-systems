"""Pre-LLM funnel + signal generation for one market universe."""
from .data import ohlcv, fundamentals
from .indicators import technicals, technical_score, fundamental_score
from .engine import Scores, Candidate, signal

def analyse(ticker: str, market: str, news=None, sentiment=None, debate=0) -> dict:
    if sentiment is None:
        from .news import sentiment_score
        sentiment = sentiment_score(market)
    if news is None: news = sentiment
    df = ohlcv(ticker); t = technicals(df); f = fundamentals(ticker)
    fs, flags = fundamental_score(f); ts = technical_score(t)
    from .factors import factors, factor_score
    from .personas import committee
    fac = factors(df); com = committee(f, fs, fac)
    ts = round(0.6*ts + 0.4*factor_score(fac), 1)  # factor blend
    if debate == 0: debate = com["debate_modifier"]
    entry = t["price"]
    stop = entry - 2*t["atr"]  # at least 0.5 ATR away
    target = min(max(t["resistance"], entry + 2*(entry-stop)), entry + 3*(entry-stop))
    c = Candidate(ticker, market, round(entry,2), round(target,2), round(stop,2),
                  adtv=t["adtv"], red_flags=flags)
    out = signal(c, Scores(fs, ts, news, sentiment, debate_modifier=debate))
    out.update({"fundamental_score": fs, "technical_score": ts,
                "rsi": round(t["rsi"],1), "name": f.get("shortName"), "committee": com["committee_score"], "votes": [(v["agent"],v["signal"]) for v in com["votes"]]})
    return out

def scan(universe: list, market: str) -> list:
    results = []
    for tk in universe:
        try: results.append(analyse(tk, market))
        except Exception as e: results.append({"ticker": tk, "error": str(e)})
    return sorted([r for r in results if "confidence" in r],
                  key=lambda r: -r["confidence"]) + [r for r in results if "error" in r]
