import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.backtest import backtest

n = 400
close = np.linspace(50, 160, n)
df = pd.DataFrame({"Open": close, "High": close * 1.02,
                   "Low": close * 0.98, "Close": close,
                   "Volume": np.full(n, 1e7)},
                  index=pd.date_range("2023-01-02", periods=n, freq="B"))

def test_valid_cost_mult_unchanged():
    for cm in (0.0, 1.0, 2.0):
        r = backtest(df, "TEST", "US", fundamental_score=85, cost_mult=cm)
        assert "detail" in r

def test_corrupt_cost_mult_fails_closed():
    # Negative cost_mult was a rebate inflating every return; NaN
    # poisoned returns, inf gave -inf. Must raise, never report.
    for cm in (-1.0, -0.5, float("nan"), float("inf"), float("-inf"), "x", None):
        try:
            backtest(df, "TEST", "US", fundamental_score=85, cost_mult=cm)
        except ValueError:
            continue
        raise AssertionError(f"cost_mult={cm!r} did not raise")

if __name__ == "__main__":
    test_valid_cost_mult_unchanged()
    test_corrupt_cost_mult_fails_closed()
    print("test_nonfinite_cost_mult OK")
