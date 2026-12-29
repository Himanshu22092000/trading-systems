"""Gemini Phase A parity: shared execution contract, pending
next-open fills, sector/turbulence clamps in sim, Book A/B split,
EDGAR adapter/schema-diff/earnings CF, parity replay zero-diff.
Synthetic/temp only, no network, zero strategy tuning."""
import sys, os, tempfile, json
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.execution import evaluate_exit_bar, trader_levels, entry_fill

# Stop-first + gap-through: bar gaps below stop, high above target
dec = evaluate_exit_bar(
    {"entry": 100, "stop_loss": 90, "initial_stop": 90, "target": 130,
     "atr": 2, "variant": "full_target"},
    {"open": 85, "high": 135, "low": 84, "close": 120}, {})
assert dec["action"] == "stop" and dec["raw_price"] == 85 and dec["gap_through"], dec
# Intrabar stop even though close recovered (snapshot would miss)
dec = evaluate_exit_bar(
    {"entry": 100, "stop_loss": 90, "initial_stop": 90, "target": 130,
     "atr": 2, "variant": "trail_only"},
    {"open": 100, "high": 105, "low": 89, "close": 104}, {})
assert dec["action"] == "stop" and dec["raw_price"] == 90, dec
# Trail update from close
dec = evaluate_exit_bar(
    {"entry": 100, "stop_loss": 90, "initial_stop": 90, "target": 130,
     "atr": 2, "variant": "trail_only"},
    {"open": 110, "high": 112, "low": 108, "close": 110}, {})
assert dec["action"] == "none" and dec["new_stop"] == 102, dec
assert trader_levels(100, 2, 92, 118) == (94, 118, 6)
assert abs(entry_fill(101, 0.001) - 101.101) < 1e-9

# Pending next-open: queued, no same-day fill, fills next bar open
from core.parity_replay import entry_fill_parity, replay_frames
ef = entry_fill_parity("IN")
assert ef["ok"] and ef["queued"]["pending"], ef

# Parity replay zero-diff on synthetic frames (gap, trail, stop)
n = 160
rng = np.random.default_rng(7)
close = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.015, n)))
df = pd.DataFrame({"Open": close * 0.999, "High": close * 1.02,
                   "Low": close * 0.98, "Close": close,
                   "Volume": np.full(n, 2e6)},
                  index=pd.date_range("2026-01-01", periods=n, freq="B"))
rep = replay_frames({"TEST": df}, days=30, market="IN")
assert rep["diff_count"] == 0, rep["diffs"]

# Sector + turbulence clamps bind in equity sim
from core.backtest import portfolio_equity
from core.clamps import sector_cap_reason, turbulence_blocked_dates
assert sector_cap_reason([{"sector": "Tech", "value": 24}], 100, 2,
                         "Tech", 25) == ["sector_cap"]
assert sector_cap_reason([{"sector": "Tech", "value": 24}], 100, 2,
                         "Finance", 25) == []
frames = {f"T{i}": df.assign(Close=close * (1 + i * 0.01)) for i in range(5)}
blocked = turbulence_blocked_dates(frames)
assert isinstance(blocked, dict)
trades = [{"ticker": "T0", "entry_day": str(df.index[130].date()),
           "exit_day": str(df.index[140].date()), "entry": 100,
           "stop": 90, "return_pct": 5.0, "reason": "time"}]
eq = portfolio_equity(frames, trades, str(df.index[125].date()),
                      str(df.index[145].date()), sizing_mode="risk",
                      sector_map={"T0": "Tech"}, max_sector_pct=25,
                      turbulence_blocked={trades[0]["entry_day"]: True})
assert eq["taken_trades"] == [] and eq["skipped_concurrency_cap"] == 1, eq

# Book A/B: overlay can change action, Book A is F/T only
from core.books import split_books, book_a
from core.engine import Candidate
cand = Candidate("AAA", "US", 100, 125, 90, adtv=1e8)
books = split_books(80, 80, cand, "HOLD", 60,
                    ["swarm_quorum_failed:x"], debate_modifier=-5,
                    swarm_quorum_met=False)
assert books["book_a"]["action"] == "BUY", books
assert books["overlay_changed_action"] and books["overlay_reasons"], books
assert book_a(40, 90, cand)["action"] == "HOLD"

# Fundamentals parity helpers (cache-only earnings, schema diff)
from core.fundamentals_parity import (schema_diff, entry_near_filing,
                                      edgar_filing_dates,
                                      us_edgar_live_adapter)
d = schema_diff("AAA.NS", "IN", {"returnOnEquity": 0.2, "sector": "Tech"},
                {"returnOnEquity": 0.1, "pit": "lagged_annual_approx"})
assert d["live_score"] != d["pit_score"] or d["score_diff"] == 0
assert entry_near_filing("NOSUCHTICKERXYZ", "2026-01-01") is None
dates = edgar_filing_dates("AAPL")
if dates:  # cache present in repo data dir
    assert entry_near_filing("AAPL", dates[-1]) is True
fund, src = us_edgar_live_adapter("NOSUCHTICKERXYZ",
                                  {"sector": "Tech", "trailingPE": 20})
assert fund["sector"] == "Tech" and "yahoo" in src, (fund, src)

# Paper record carries Book A/B columns
import core.paper as paper
with tempfile.TemporaryDirectory() as tmp:
    paper.DB = os.path.join(tmp, "paper.db")
    sig = {"market": "US", "ticker": "AAA", "action": "BUY", "entry": 100,
           "target": 125, "stop_loss": 90, "confidence": 70,
           "risk_reward": 2.5, "veto_reasons": [],
           "fundamental_score": 80, "technical_score": 75,
           "book_a": {"action": "BUY", "confidence": 77},
           "book_b": {"action": "BUY", "confidence": 70},
           "overlay_delta_confidence": -7,
           "overlay_changed_action": False, "fund_source": "edgar"}
    assert paper.record(sig)
    c = paper._db()
    row = c.execute("SELECT book_a_action,book_a_confidence,overlay_delta,"
                    "fund_source FROM signals").fetchone()
    assert row == ("BUY", 77, -7, "edgar"), row
print("phase A parity tests pass")
