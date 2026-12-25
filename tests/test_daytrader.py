"""Setups / timemachine / daily risk budget tests — no network."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.setups import setup_tags
from core.timemachine import odds
from core.risk import daily_risk_budget

idx = pd.bdate_range("2025-01-01", periods=120)
close = np.linspace(100, 160, 120)
df = pd.DataFrame({"Open": close, "High": close*1.01, "Low": close*0.99,
                   "Close": close, "Volume": [1e6]*120}, index=idx)
assert "breakout_20d_high" in setup_tags(df), setup_tags(df)
o = odds(df, 160, 150, 180, paths=500)
assert abs(o["target_first_pct"] + o["stop_first_pct"]
           + o["neither_pct"] - 100) < 0.2, o
assert odds(df, 160, 150, 180, paths=500) == o  # seed reproducible
assert daily_risk_budget([], 100000, 1000) == []
assert "max_new_positions_per_day" in daily_risk_budget([1,1,1], 100000, 10)
assert "daily_risk_budget" in daily_risk_budget([1500], 100000, 1000)
print("test_daytrader OK", o)
