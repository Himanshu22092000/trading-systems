"""Swarm pipeline for one ticker: analyst/persona pods fan out in
parallel, bull/bear debate, then trader -> risk -> PM gatekeepers, and
a swarm consensus (quorum + dissent penalty) that can only downgrade.
Returns the same signal dict shape the digest CLI has always printed,
plus the full agent trace and structured swarm votes for audit.
See docs/SWARM.md."""
from core.data import ohlcv, fundamentals
from core.indicators import technicals, is_circuit_hit, is_earnings_within_48h
from core.factors import factors
from core.personas import committee
from core.engine import Scores, Candidate, signal
from .analysts import (fundamentals_analyst, technical_analyst,
                       news_analyst, sentiment_analyst)
from .debate import bull_bear_debate
from .trader import trader_proposal
from .risk_team import risk_review
from .portfolio_manager import portfolio_decision

def _hold(ticker, market, reason):
    """Fail-closed signal shape for corrupt pipeline inputs: a HOLD the
    screener/digest can sort and print, never a crash or a BUY."""
    return {"ticker": ticker, "market": market, "action": "HOLD",
            "entry": None, "target": None, "stop_loss": None,
            "confidence": 0, "risk_reward": 0.0,
            "veto_reasons": [reason], "signal_date": None,
            "price_source": "invalid", "red_flags": [],
            "sector": None, "name": None}

def run_pipeline(ticker: str, market: str, llm=None,
                 capital: float = None, held: list = None,
                 quote: dict = None, market_open: bool = None,
                 df=None, fund: dict = None,
                 parallel_pods: bool = True) -> dict:
    if df is None:
        df = ohlcv(ticker)
    # Corrupt frames/fundamentals fail closed: an empty or column-less
    # frame crashed technicals, a string index crashed .date(), a
    # non-dict fund crashed .get(), and a NaN close made resolve_entry
    # return entry=None which then crashed the extended check.
    try:
        valid_frame = (len(df) > 0 and all(
            c in df.columns
            for c in ("Open", "High", "Low", "Close", "Volume")))
        df.index[-1].date()
    except Exception:
        valid_frame = False
    if not valid_frame:
        return _hold(ticker, market, "invalid_price_frame")
    if fund is not None and not isinstance(fund, dict):
        return _hold(ticker, market, "invalid_fundamentals")
    try:
        tech = technicals(df)
    except Exception:
        return _hold(ticker, market, "invalid_price_frame")
    import math
    if not (math.isfinite(tech["price"]) and tech["price"] > 0
            and math.isfinite(tech["ema20"])):
        return _hold(ticker, market, "invalid_price_frame")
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
    if priced.get("entry") is None:
        return _hold(ticker, market, "invalid_entry_price")
    tech = dict(tech, price=priced["entry"])
    if fund is None:
        fund = fundamentals(ticker)
        if not isinstance(fund, dict):
            return _hold(ticker, market, "invalid_fundamentals")
    # Fundamentals parity: US live = EDGAR PIT adapter (backtest
    # source); India live .info vs lagged-annual diff logged.
    fund_source = "yahoo_info"
    if market == "US":
        from core.fundamentals_parity import us_edgar_live_adapter
        fund, fund_source = us_edgar_live_adapter(ticker, fund)
    else:
        try:
            from core.backtest import pit_fundamentals
            from core.fundamentals_parity import log_schema_diff
            _s, _f, pit_fund = pit_fundamentals(
                ticker, market, str(df.index[-1].date()),
                india_f_mode="pit_lagged")
            log_schema_diff(ticker, market, fund, pit_fund)
            fund_source = "yahoo_info+india_schema_diff_logged"
        except Exception:
            fund_source = "yahoo_info+india_schema_diff_failed"
    fac = factors(df)
    # Analyst pod: four independent agents in parallel. A failed agent
    # abstains with a neutral 50 report instead of crashing the scan;
    # the abstention is visible in the swarm votes.
    from core.swarm import run_pods, abstain as swarm_abstain
    tasks = {
        "fundamentals": lambda: fundamentals_analyst(fund),
        "technical": lambda: technical_analyst(tech, fac),
        "news": lambda: news_analyst(market, ticker, fund.get("shortName") or ""),
        "sentiment": lambda: sentiment_analyst(market),
    }
    if parallel_pods:
        pod = run_pods(tasks, workers=4, timeout=30)
    else:
        # Scan path: parallelism is across names (sector pods), so
        # agents run inline here to avoid nested-thread overhead.
        # Same votes/consensus either way — determinism test covers it.
        pod = {}
        for name, fn in tasks.items():
            try:
                pod[name] = fn()
            except Exception as e:
                pod[name] = e
    reports, abstentions = {}, []
    for name, r in pod.items():
        if isinstance(r, Exception):
            abstentions.append(swarm_abstain(name, "analyst", ticker, r))
            reports[name] = {"agent": name, "score": 50.0, "stance": "neutral",
                             "evidence": [f"abstain: {str(r)[:80]}"],
                             "red_flags": []}
        else:
            reports[name] = r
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
                          earnings_within_48h=is_earnings_within_48h(fund),
                          circuit_last_session=is_circuit_hit(df),
                          extended=tech["price"] > tech["ema20"] * 1.08)
    risk = risk_review(candidate, scores, proposal)
    out = signal(candidate, scores, proposed=proposal["proposed_action"])
    # Swarm consensus: structured votes from every pod + gatekeeper.
    # Quorum failure downgrades BUY -> HOLD; it can never upgrade past
    # the hard veto (veto_reasons feed the quorum check itself).
    from core.swarm import (analyst_votes, persona_votes, debate_vote,
                            gatekeeper_vote, consensus)
    votes = (analyst_votes(reports, ticker) + persona_votes(com, ticker)
             + [debate_vote(debate, ticker),
                gatekeeper_vote(risk, ticker, out["veto_reasons"])])
    # Replace votes of abstained analysts so failure is auditable.
    abstained = {a["agent"] for a in abstentions}
    votes = [v for v in votes
             if not (v["pod"] == "analyst" and v["agent"] in abstained)]
    votes += abstentions
    swarm = consensus(votes, veto_reasons=out["veto_reasons"])
    if out["action"] == "BUY" and not swarm["quorum_met"]:
        failed = [k for k, ok in swarm["quorum"].items() if not ok]
        out["action"] = "HOLD"
        out["veto_reasons"] = out["veto_reasons"] + \
            ["swarm_quorum_failed:" + ",".join(failed)]
    out["swarm"] = swarm
    if capital:
        pm = portfolio_decision(out, capital, held or [],
                                sector=fund.get("sector"))
        out["portfolio_manager"] = pm
        if out["action"] == "BUY" and pm["decision"] != "BUY":
            out["action"] = "HOLD"
            out["veto_reasons"] = out["veto_reasons"] + pm["reasons"]
    from core.books import split_books
    books = split_books(reports["fundamentals"]["score"],
                        reports["technical"]["score"], candidate,
                        out["action"], out["confidence"],
                        out["veto_reasons"],
                        debate_modifier=debate["debate_modifier"],
                        swarm_quorum_met=swarm.get("quorum_met"))
    out.update({
        "book_a": books["book_a"], "book_b": books["book_b"],
        "overlay_delta_confidence": books["overlay_delta_confidence"],
        "overlay_changed_action": books["overlay_changed_action"],
        "overlay_reasons": books["overlay_reasons"],
        "fund_source": fund_source,
        "technical_score": reports["technical"]["score"],
        "support": tech["support"], "resistance": tech["resistance"],
        # Shared execution contract: fill next daily bar open.
        "fill_timing": "next_open",
        "signal_date": str(df.index[-1].date()),
        "fundamental_score": reports["fundamentals"]["score"],
        "technical_score": reports["technical"]["score"],
        "rsi": round(tech["rsi"], 1), "atr": round(tech["atr"], 4), "name": fund.get("shortName"),
        "trail_only": True,  # legacy flag; exit_variant in config.EXIT
        "adtv": tech["adtv"], "ema50": tech["ema50"],
        "red_flags": reports["fundamentals"]["red_flags"],
        "news_score": reports["news"]["score"],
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
