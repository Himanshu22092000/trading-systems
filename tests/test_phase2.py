"""Gemini gaps + Phase 2 exits: ADTV slippage, fill metadata, partial/
full/trail variants, time-stop, thesis exits, stop-before-target.
Paper only, temp DBs, synthetic bars, no network."""
import sys, os, tempfile, sqlite3
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from config import MARKETS, EXIT, VALIDATION_FREEZE, PAPER_WINDOW, FILL_RULE
assert not VALIDATION_FREEZE and PAPER_WINDOW["min_closed_per_market"] == 20
assert "open_T+1" in FILL_RULE
# ADTV buckets: liquid cheaper, small/unknown conservative
assert MARKETS["IN"].slippage_for(2e9) == 0.0010
assert MARKETS["IN"].slippage_for(3e8) == 0.0015
assert MARKETS["IN"].slippage_for(1e8) == 0.0020
assert MARKETS["IN"].slippage_for(5e7) == 0.0030
assert MARKETS["IN"].slippage_for(None) == 0.0030
assert MARKETS["IN"].slippage_for(float("nan")) == 0.0030
assert MARKETS["US"].slippage_for(2e8) == 0.0005
assert MARKETS["US"].slippage_for(None) == 0.0015
# Config load proof: changing EXIT variant changes paper behaviour
import core.portfolio as pf

def buy(tk, variant, adtv=2e9, **kw):
    return {"market": "IN", "ticker": tk, "action": "BUY", "entry": 100.0,
            "target": 125.0, "stop_loss": 90.0, "confidence": 75,
            "veto_reasons": [], "adtv": adtv, "atr": 2.0,
            "exit_variant": variant, "price_source": "yahoo_1m",
            "quote_time": "2026-12-29T04:00:00+00:00",
            "quote_age_seconds": 900, **kw}

with tempfile.TemporaryDirectory() as tmp:
    pf.DATA = tmp
    r = pf.consider_signal(buy("AAA.NS", "partial"), sector="Tech")
    assert r["opened"] and r["slippage"] == 0.0010 and r["delayed_flag"], r
    pos = pf.open_positions("IN")[0]
    assert pos["fill_time"] and pos["fill_source"] == "yahoo_1m"
    assert pos["initial_stop"] == 90.0 and pos["exit_variant"] == "partial"
    q0 = pos["qty"]
    # Partial at 1.75R: entry fill 100.10, risk 10.10, trigger ~117.68
    closed = pf.check_exits("IN", {"AAA.NS": 118.0})
    assert ("AAA.NS", "partial_target", False) in closed, closed
    pos = pf.open_positions("IN")[0]
    assert pos["qty"] < q0 and pos["partial_done"] == 1
    assert pos["stop_loss"] >= pos["entry"]  # breakeven or trail above
    assert (pos["partial_pnl"] or 0) > 0
    # Thesis EMA50 exit on remainder (opt-in; default off per A/B)
    EXIT.thesis_ema50_exit = True
    closed = pf.check_exits("IN", {"AAA.NS": 114.0},
                            contexts={"AAA.NS": {"ema50": 115.0}})
    assert ("AAA.NS", "thesis_ema50", False) in closed, closed
    assert pf.open_positions("IN") == []
    EXIT.thesis_ema50_exit = False

with tempfile.TemporaryDirectory() as tmp:
    pf.DATA = tmp
    assert pf.consider_signal(buy("BBB.NS", "full_target"), sector="Tech")["opened"]
    assert pf.check_exits("IN", {"BBB.NS": 126.0})[0][1] == "target"
    assert pf.consider_signal(buy("CCC.NS", "trail_only"), sector="Tech")["opened"]
    # trail_only ignores target; time-stop dead money at 20 bars
    closed = pf.check_exits("IN", {"CCC.NS": 102.0},
                            contexts={"CCC.NS": {"bars_held": 30}})
    assert ("CCC.NS", "time_stop", False) in closed, closed
    pf.DATA = tempfile.mkdtemp()
    assert pf.consider_signal(buy("DDD.NS", "trail_only"), sector="Tech")["opened"]
    closed = pf.check_exits("IN", {"DDD.NS": 105.0},
                            contexts={"DDD.NS": {"red_flags": ["negative_fcf"]}})
    assert closed[0][1] == "thesis_red_flag", closed
    assert pf.consider_signal(buy("EEE.NS", "trail_only"), sector="Tech")["opened"]
    closed = pf.check_exits("IN", {"EEE.NS": 105.0},
                            contexts={"EEE.NS": {"news_impact": -3}})
    assert closed[0][1] == "thesis_severe_news", closed
    # Stop before target: price below stop closes stop even if target set
    pf.DATA = tempfile.mkdtemp()
    assert pf.consider_signal(buy("FFF.NS", "full_target"), sector="Tech")["opened"]
    assert pf.check_exits("IN", {"FFF.NS": 89.0})[0][1] == "stop"

# Backtest variants on same synthetic entries; stop-before-target bar
from core.backtest import backtest
n = 500
close = np.concatenate([np.linspace(50, 160, 350), np.linspace(160, 120, 150)])
df = pd.DataFrame({"Open": close, "High": close * 1.03, "Low": close * 0.97,
                   "Close": close, "Volume": np.full(n, 2e6)},
                  index=pd.date_range("2022-01-01", periods=n, freq="B"))
for variant in ("trail_only", "full_target", "partial"):
    r = backtest(df, "TEST", "IN", fundamental_score=80, exit_variant=variant)
    assert r["detail"], variant
    assert all(t["exit_variant"] == variant for t in r["detail"])
    assert all(t["fill_rule"].startswith("T_close") for t in r["detail"])
for ts in (15, 20, 30):
    r = backtest(df, "TEST", "IN", fundamental_score=80, time_stop_bars=ts)
    assert "detail" in r
print("test_phase2 OK")
