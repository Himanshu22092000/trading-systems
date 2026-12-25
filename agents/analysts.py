"""Four analyst agents. Each sees only its own data slice (temporal fence:
callers pass point-in-time data) and returns {agent, score 0-100, stance,
evidence[], red_flags[]}. Scores feed core.engine's fixed weights."""
from core.indicators import technical_score, fundamental_score
from core.factors import factor_score

def _report(agent, score, evidence, red_flags=None):
    stance = "bullish" if score >= 65 else ("bearish" if score <= 40 else "neutral")
    return {"agent": agent, "score": round(float(score), 1), "stance": stance,
            "evidence": evidence, "red_flags": red_flags or []}

def fundamentals_analyst(fund: dict) -> dict:
    score, flags = fundamental_score(fund)
    ev = []
    roe, de, pm = fund.get("returnOnEquity"), fund.get("debtToEquity"), fund.get("profitMargins")
    rg, pe, fcf = fund.get("revenueGrowth"), fund.get("trailingPE"), fund.get("freeCashflow")
    if roe is not None: ev.append(f"ROE {roe*100:.1f}%")
    if de is not None: ev.append(f"D/E {de/100:.2f}")
    if pm is not None: ev.append(f"net margin {pm*100:.1f}%")
    if rg is not None: ev.append(f"revenue growth {rg*100:.1f}%")
    if pe is not None: ev.append(f"trailing PE {pe:.1f}")
    if fcf is not None: ev.append(f"FCF {'positive' if fcf > 0 else 'NEGATIVE'}")
    if not ev: ev.append("fundamentals unavailable from free source")
    return _report("fundamentals", score, ev, flags)

def technical_analyst(tech: dict, factors: dict) -> dict:
    base, fac = technical_score(tech), factor_score(factors)
    score = 0.6 * base + 0.4 * fac  # established blend, kept for digest stability
    ev = [f"price {tech['price']:.2f} vs EMA20 {tech['ema20']:.2f} / EMA50 {tech['ema50']:.2f} / EMA200 {tech['ema200']:.2f}",
          f"RSI {tech['rsi']:.0f}", f"MACD hist {tech['macd_hist']:+.3f}",
          f"volume z {tech['volume_z']:+.1f}",
          f"support {tech['support']:.2f} resistance {tech['resistance']:.2f}",
          f"factor score {fac:.0f} (mom60 {factors['momentum_60d']*100:+.1f}%, "
          f"vol {factors['volatility_20d']*100:.0f}%)"]
    return _report("technical", score, ev)

def news_analyst(market: str, ticker: str = "", name: str = "") -> dict:
    """Headline relevance + tone. FinGPT lesson: sentiment is one input,
    never a sole trigger; damped so it cannot dominate."""
    from core.news import headlines, sentiment_score
    keys = [k for k in [ticker.split(".")[0], (name or "").split()[0] if name else ""] if k]
    hs = headlines(market)
    relevant = [h for h in hs if any(k.lower() in h.lower() for k in keys)]
    score = sentiment_score(market, keys or None)
    ev = [f"{len(relevant)} directly relevant headlines of {len(hs)} scanned"]
    ev += relevant[:3]
    if not relevant:
        ev.append("no ticker-specific headlines; using damped market tone")
    return _report("news", score, ev)

def sentiment_analyst(market: str) -> dict:
    from core.news import sentiment_score
    score = sentiment_score(market)
    return _report("sentiment", score,
                   [f"broad {market} headline tone {score:.0f}/100 (damped 25-75)"])
