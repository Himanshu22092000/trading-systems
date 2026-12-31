"""Corrupt pipeline inputs must fail closed as HOLD, never crash/BUY.

An empty or column-less frame crashed technicals, a string index
crashed .date(), a non-dict fund crashed .get(), and a NaN close made
resolve_entry return entry=None, crashing the extended check.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
from agents.pipeline import run_pipeline

IDX = pd.bdate_range("2026-01-01", periods=80)

def frame(close=100.0):
    return pd.DataFrame(
        {"Open": close, "High": close + 1, "Low": close - 1,
         "Close": close, "Volume": 1e6}, index=IDX)

KW = dict(market_open=False, parallel_pods=False)

# Valid input still runs the full pipeline.
out = run_pipeline("TEST", "IN", df=frame(), fund={}, **KW)
assert out["action"] in ("BUY", "HOLD") and out["confidence"] > 0, out

# Corrupt frames: HOLD with a reason, sortable/printable shape.
for df in (frame().iloc[:0], frame().drop(columns=["Volume"]),
           frame(float("nan")), frame(-5.0),
           frame().set_axis([str(i) for i in range(80)]),
           "junk", 5):
    out = run_pipeline("TEST", "IN", df=df, fund={}, **KW)
    assert out["action"] == "HOLD" and out["confidence"] == 0, out
    assert out["veto_reasons"] == ["invalid_price_frame"], out
    assert out["ticker"] == "TEST" and out["entry"] is None, out

# Corrupt fundamentals: HOLD, never a crash.
for fund in ([], "x", 5):
    out = run_pipeline("TEST", "IN", df=frame(), fund=fund, **KW)
    assert out["action"] == "HOLD", out
    assert out["veto_reasons"] == ["invalid_fundamentals"], out

print("ok")
