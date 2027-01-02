"""Corrupt backtest params must fail closed: scan_step/step=0 looped
forever, bool entry_conf read as a 1-point bar, inflated/string scores
faked or crashed confidence, unknown modes silently ran a different
system than the label claimed.
Run: .venv/bin/python tests/test_corrupt_backtest.py"""
import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.backtest import backtest, hist_confidence, walk_forward_splits

n = 400
close = np.linspace(50, 160, n)
df = pd.DataFrame({"Open": close, "High": close * 1.02,
                   "Low": close * 0.98, "Close": close,
                   "Volume": np.full(n, 1e7)},
                  index=pd.date_range("2023-01-02", periods=n, freq="B"))

# valid behaviour unchanged
assert "detail" in backtest(df, "TEST", "US", fundamental_score=85)
assert hist_confidence(80, 80) == 74
assert walk_forward_splits(600)[0] == (252, 315)

# inflated / bool / string scores never fake confidence
for bad in (1000, -5, True, "80", None, float("nan")):
    assert hist_confidence(bad, 80) == 0, bad
    assert hist_confidence(80, bad) == 0, bad
assert hist_confidence(80, 80, debate_modifier=True) == 0
assert hist_confidence(80, 80, debate_modifier="5") == 0

def raises(kw, market="US"):
    try:
        backtest(df, "TEST", market, **kw)
    except ValueError:
        return
    raise AssertionError(f"{kw} market={market} did not raise")

for kw in ({"scan_step": 0}, {"scan_step": -1}, {"scan_step": True},
           {"scan_step": 1.5}, {"hold_days": 0}, {"hold_days": -10},
           {"hold_days": True}, {"entry_conf": True},
           {"entry_conf": -100}, {"entry_conf": 101},
           {"entry_conf": "65"}, {"fundamental_score": 1000},
           {"fundamental_score": True}, {"fundamental_score": "85"},
           {"max_extension": float("nan")}, {"max_extension": -0.5},
           {"trail_atr": float("nan")}, {"trail_atr": -1},
           {"regime_ema": 0}, {"regime_ema": "50"},
           {"time_stop_bars": -1}, {"signal_start": True},
           {"factor_mode": "bogus"}, {"stop_mode": "bogus"},
           {"india_f_mode": "bogus"}, {"exit_variant": "bogus"},
           {"target_r_floor": float("nan")},
           {"target_r_cap": 1.0}):  # cap below default floor 2.0
    raises(kw)
raises({"fundamental_score": 85}, market="XX")

# walk-forward splits: step=0 looped forever, corrupt sizes crashed
for args in ((600, 252, 63, 0), (600, 252, 63, -1), (600, -1),
             (600, 252, 0), ("600",), (600, True), (600, 252, 63, 1.5)):
    try:
        walk_forward_splits(*args)
    except ValueError:
        continue
    raise AssertionError(f"walk_forward_splits{args} did not raise")

print("test_corrupt_backtest: all pass")
