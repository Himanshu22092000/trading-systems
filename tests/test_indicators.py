"""Indicator edge tests — RSI degenerate series, no network.
Run: .venv/bin/python tests/test_indicators.py"""
import sys
sys.path.insert(0, ".")
import pandas as pd
from core.indicators import rsi, technical_score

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

print("test_indicators OK")
