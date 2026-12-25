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
                 capital: float = None, held: list = None) -> dict:
    df = ohlcv(ticker)
    tech = technicals(df)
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
                    debate_modifier=debate["debate_modifier"])
    candidate = Candidate(ticker, market, proposal["entry"], proposal["target"],
                          proposal["stop_loss"], adtv=tech["adtv"],
                          red_flags=reports["fundamentals"]["red_flags"])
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
        "rsi": round(tech["rsi"], 1), "name": fund.get("shortName"),
        "sector": fund.get("sector"),
        "committee": com["committee_score"],
        "votes": [(v["agent"], v["signal"]) for v in com["votes"]],
        "agents": reports, "debate": debate, "proposal": proposal,
        "risk_team": risk,
    })
    return out
