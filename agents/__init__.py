"""Multi-agent layer (TradingAgents design, our implementation).

Pipeline: 4 analysts -> bull/bear debate -> trader -> risk team ->
portfolio manager. Every agent is deterministic by default and returns a
structured, JSON-serialisable report. An optional LLM callable may be
injected (llm=fn(prompt)->str) to enrich reasoning text, but it can never
change scores, levels, or override the runtime veto in core.engine/core.risk.
No API key is required or read by this package.
"""
from .analysts import (fundamentals_analyst, technical_analyst, news_analyst,
                       sentiment_analyst)
from .debate import bull_bear_debate
from .trader import trader_proposal
from .risk_team import risk_review
from .portfolio_manager import portfolio_decision
from .pipeline import run_pipeline

__all__ = ["fundamentals_analyst", "technical_analyst", "news_analyst",
           "sentiment_analyst", "bull_bear_debate", "trader_proposal",
           "risk_review", "portfolio_decision", "run_pipeline"]
