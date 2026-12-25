"""Full pipeline for one ticker: analysts -> debate -> trader -> risk -> PM.
Returns the same signal dict shape the digest CLI has always printed, plus
the full agent trace for explainability / immutable signal records."""
from core.data import ohlcv, fundamentals
from core.indicators import technicals
from core.factors import factors
from core.personas import committee
from core.engine import Scores, Candidate, signal
from .analysts import (fundamentals_analyst, technical_analyst,
                       news_analyst, sentiment_analyst)
from .debate import bull_bear_debate
from .trader import trader_proposal
from .risk_team import risk_review
from .portfolio_manager import portfolio_decision

def run_pipeline(ticker: str, market: str, llm=None,
                 capital: float = None, held: list = None,
                 quote: dict = None, market_open: bool = None,
                 df=None, fund: dict = None) -> dict:
    if df is None:
        df = ohlcv(ticker)
    tech = technicals(df)
    # Near-real-time entry: live Yahoo 1m quote only when the market is
    # open and the quote is fresh (<20m; NSE may lag ~15m). Otherwise
    # the daily close, labelled by date — never silently "real-time".
    from core.calendar import is_market_open
    from core.live import live_quote, resolve_entry
    if market_open is None:
        market_open = is_market_open(market)
    if quote is None and market_open:
        try:
            quote = live_quote(ticker)
        except Exception:
            quote = None  # stale-feed penalty via resolve_entry
    priced = resolve_entry(market, tech["price"], df.index[-1].date(),
                           quote, market_open)
    tech = dict(tech, price=priced["entry"])
    if fund is None:
        fund = fundamentals(ticker)
    fac = factors(df)
    reports = {
        "fundamentals": fundamentals_analyst(fund),
        "technical": technical_analyst(tech, fac),
        "news": news_analyst(market, ticker, fund.get("shortName") or ""),
        "sentiment": sentiment_analyst(market),
    }
    com = committee(fund, reports["fundamentals"]["score"], fac)
    debate = bull_bear_debate(reports, com, llm=llm)
    proposal = trader_proposal(tech, debate)
    scores = Scores(reports["fundamentals"]["score"],
                    reports["technical"]["score"],
                    reports["news"]["score"],
                    reports["sentiment"]["score"],
                    debate_modifier=debate["debate_modifier"],
                    stale_feeds=priced["stale_feeds"])
    candidate = Candidate(ticker, market, proposal["entry"], proposal["target"],
                          proposal["stop_loss"], adtv=tech["adtv"],
                          red_flags=reports["fundamentals"]["red_flags"],
                          extended=tech["price"] > tech["ema20"] * 1.08)
    risk = risk_review(candidate, scores, proposal)
    out = signal(candidate, scores, proposed=proposal["proposed_action"])
    if capital:
        pm = portfolio_decision(out, capital, held or [],
                                sector=fund.get("sector"))
        out["portfolio_manager"] = pm
        if out["action"] == "BUY" and pm["decision"] != "BUY":
            out["action"] = "HOLD"
            out["veto_reasons"] = out["veto_reasons"] + pm["reasons"]
    out.update({
        "fundamental_score": reports["fundamentals"]["score"],
        "technical_score": reports["technical"]["score"],
        "rsi": round(tech["rsi"], 1), "atr": round(tech["atr"], 4), "name": fund.get("shortName"),
        "sector": fund.get("sector"),
        "price_source": priced["price_source"],
        "quote_time": priced["quote_time"],
        "quote_age_seconds": priced["quote_age_seconds"],
        "price_label": priced["price_label"],
        "committee": com["committee_score"],
        "setups": __import__("core.setups", fromlist=["setup_tags"]).setup_tags(df),
        "votes": [(v["agent"], v["signal"]) for v in com["votes"]],
        "agents": reports, "debate": debate, "proposal": proposal,
        "risk_team": risk,
    })
    return out
