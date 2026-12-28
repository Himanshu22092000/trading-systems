"""Indicator edge tests — RSI degenerate series, no network.
Run: .venv/bin/python tests/test_indicators.py"""
import sys
sys.path.insert(0, ".")
import pandas as pd
from core.indicators import fundamental_score, rsi, technical_score, volume_z
from core.factors import factors

# degenerate series must not be NaN
assert rsi(pd.Series([100.0] * 20)).iloc[-1] == 50.0          # flat = neutral
assert rsi(pd.Series(range(100, 120), dtype=float)).iloc[-1] == 100.0  # all up
assert rsi(pd.Series(range(120, 100, -1), dtype=float)).iloc[-1] == 0.0  # all down

# mixed series stays in (0, 100) and finite
mixed = pd.Series([100, 102, 101, 103, 105, 104, 106, 108, 107, 109,
                   111, 110, 112, 114, 113, 115, 117, 116, 118, 120], dtype=float)
v = rsi(mixed).iloc[-1]
assert 0 < v < 100, v

# overbought RSI now actually penalises technical_score (was NaN -> no-op)
base = {"price": 110, "ema20": 105, "ema50": 100, "ema200": 90,
        "macd_hist": 1.0, "volume_z": 0.0}
assert technical_score({**base, "rsi": 100.0}) < technical_score({**base, "rsi": 55.0})

# volume_z: undefined cases are 0.0, not NaN (single bar / constant / NaN vol)
import numpy as np
assert volume_z(pd.Series([1000.0])) == 0.0
assert volume_z(pd.Series([1000.0] * 20)) == 0.0
assert volume_z(pd.Series([1000.0] * 19 + [np.nan])) == 0.0
normal = pd.Series([1000.0] * 19 + [3000.0])
assert volume_z(normal) > 1  # real spike still registers

# factors() inherits the guard
df = pd.DataFrame({"Open": [100.0] * 20, "High": [101.0] * 20,
                   "Low": [99.0] * 20, "Close": [100.0] * 20,
                   "Volume": [1000.0] * 20})
assert factors(df)["volume_z_20d"] == 0.0

# fundamental_score: non-finite values are missing, not good/bad signals
assert fundamental_score({"returnOnEquity": float("nan")}) == fundamental_score({})
assert fundamental_score({"returnOnEquity": float("inf")}) == fundamental_score({})
assert fundamental_score({"freeCashflow": float("-inf")}) == fundamental_score({})
assert fundamental_score({"returnOnEquity": 0.20})[0] == 65  # real value still scores

print("test_indicators OK")
