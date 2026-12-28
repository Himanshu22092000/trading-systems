"""Expansion tests: risk, portfolio, factors, metrics, calendar, agents,
walk-forward, EDGAR PIT parsing. Run: .venv/bin/python tests/test_expansion.py"""
import sys, os, datetime
sys.path.insert(0, ".")
import pandas as pd, numpy as np

from core.risk import (position_size, exposure_check, drawdown_state,
                       correlation, kelly_fraction, daily_risk_budget)
from core.metrics import trade_metrics, equity_metrics
from core.factors import zscores, rank_scores, composite_rank, information_coefficient
from core.calendar import is_trading_day, next_trading_day, market_status
from core.backtest import walk_forward_splits
from core.data import _pit_value

# position sizing: 1% of 10L = 10k risk; entry 100 stop 90 -> 1000 qty by risk,
# but 15% notional cap = 1.5L -> 1500 qty, so risk binds at 1000
s = position_size(1_000_000, 100, 90)
assert s.allowed and s.quantity == 1000 and s.risk_amount == 10_000, s
# notional cap binds when stop is tight
s2 = position_size(10_000, 500, 499)
assert s2.quantity == 3, s2  # 15% of 10k = 1500 / 500
assert not position_size(10_000, 100, 100).allowed
# exposure / sector / count caps
held = [{"ticker": "A", "sector": "Tech", "value": 2000}]
assert "sector_cap" in exposure_check(held, 10_000, 1000, "Tech")
assert exposure_check(held, 10_000, 500, "Energy") == []
# risk clamps fail closed on invalid inputs (NaN used to crash position_size;
# zero/NaN capital used to skip exposure/daily caps and allow the entry)
assert not position_size(100_000, 100, 0).allowed
assert not position_size(100_000, 100, -10).allowed
assert not position_size(float("nan"), 100, 90).allowed
assert not position_size(100_000, float("inf"), 90).allowed
assert exposure_check([], 0, 50_000, "Tech") == ["invalid_capital_or_value"]
assert exposure_check([], float("nan"), 50_000, "Tech")
assert daily_risk_budget([], 0, 50_000) == ["invalid_capital_or_value"]
# drawdown halt
assert drawdown_state([100, 120, 100])["halted"] is True
assert drawdown_state([100, 110, 108])["halted"] is False
assert correlation([1, 2, 3]*10, [1, 2, 3]*10) == 1.0
assert 0 <= kelly_fraction(0.55, 2, 1) <= 0.10
# metrics
m = trade_metrics([{"return_pct": 10}, {"return_pct": -5}, {"return_pct": 20}])
assert m["win_rate"] == 66.7 and m["profit_factor"] == 6.0, m
e = equity_metrics([100, 110, 99, 120, 130])
assert e["max_drawdown_pct"] == 10.0 and e["sharpe"] is not None, e
# corrupt equity curves fail closed (None), never NaN sharpe / 0 drawdown / crash
for bad in ([100, float("nan"), 110, 120], [100, 0, 110, 120],
            [100, 110, 90, -10], [100, float("inf"), 110, 120]):
    eb = equity_metrics(bad)
    assert eb["sharpe"] is None and eb["max_drawdown_pct"] is None, (bad, eb)
assert equity_metrics([100, 110, 120], periods_per_year=0)["sharpe"] is None
# non-finite trade returns are corrupt records, excluded not counted
mt = trade_metrics([{"return_pct": 10}, {"return_pct": float("nan")},
                    {"return_pct": -5}])
assert mt["trades"] == 2 and mt["win_rate"] == 50.0, mt
# cross-sectional factors
z = zscores({"a": 1, "b": 2, "c": 3, "d": None})
assert z["c"] > z["a"] and z["d"] == 0.0
r = rank_scores({"a": 1, "b": 9})
assert r["b"] == 100.0
comp = composite_rank({t: {"momentum_60d": i/10, "quality_roe": 0.1}
                       for i, t in enumerate("abcde")})
assert comp["e"] > comp["a"], comp
ic = information_coefficient({t: i for i, t in enumerate("abcdefgh")},
                             {t: i*2 for i, t in enumerate("abcdefgh")})
assert ic == 1.0
# calendar: Christmas 2026 Friday closed both; Mon 28 Dec open both
assert not is_trading_day("IN", datetime.date(2026, 12, 25))
assert not is_trading_day("US", datetime.date(2026, 12, 25))
assert is_trading_day("IN", datetime.date(2026, 12, 28))
assert next_trading_day("US", datetime.date(2026, 12, 25)) == datetime.date(2026, 12, 28)
assert market_status("US", datetime.date(2026, 12, 24))["early_close"]
# walk-forward splits are ordered and non-overlapping in test windows
splits = walk_forward_splits(600)
assert splits and all(a < b for a, b in splits)
# EDGAR PIT: only facts filed <= as_of are visible (no look-ahead)
facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
    {"filed": "2025-02-01", "form": "10-K", "val": 100},
    {"filed": "2026-02-01", "form": "10-K", "val": 200}]}}}}}
assert _pit_value(facts, "Revenues", "2025-06-01") == 100
assert _pit_value(facts, "Revenues", "2026-06-01") == 200
assert _pit_value(facts, "Revenues", "2024-01-01") is None
# agents: debate modifier bounded, trader levels sane, PM downgrades
from agents.debate import bull_bear_debate
from agents.trader import trader_proposal
from agents.portfolio_manager import portfolio_decision
reports = {k: {"agent": k, "score": sc, "stance": "x",
               "evidence": ["e"], "red_flags": []}
           for k, sc in [("fundamentals", 80), ("technical", 75),
                         ("news", 60), ("sentiment", 55)]}
committee = {"votes": [], "committee_score": 70, "debate_modifier": 4}
d = bull_bear_debate(reports, committee)
assert -10 <= d["debate_modifier"] <= 10 and len(d["rounds"]) == 2
tech = {"price": 100, "atr": 2, "support": 94, "resistance": 112}
p = trader_proposal(tech, d)
assert p["stop_loss"] < 100 < p["target"] and p["risk_reward"] >= 1.8, p
pm = portfolio_decision({"action": "BUY", "entry": 100, "stop_loss": 95,
                         "veto_reasons": []}, 10_000,
                        [{"ticker": "X", "sector": "Tech", "value": 9000}],
                        sector="Tech")
assert pm["decision"] == "HOLD", pm  # gross exposure cap
print("expansion tests pass")
