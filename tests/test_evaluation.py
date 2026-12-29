"""Evaluation honesty: corrupt/constant inputs fail closed, never NaN
metrics that hide whether a factor has edge. Paper only, no network."""
import sys, math
sys.path.insert(0, ".")
from core.evaluation import rank_ic_series, deflated_sharpe, bootstrap_ci

# Constant factor period (corr=NaN) must not poison a perfect period
f = {"2026-01-01": {f"T{i}": 1.0 for i in range(10)},
     "2026-01-02": {f"T{i}": float(i) for i in range(10)}}
r = {"2026-01-01": {f"T{i}": float(i) for i in range(10)},
     "2026-01-02": {f"T{i}": float(i) for i in range(10)}}
out = rank_ic_series(f, r)
assert out["periods"] == 1 and out["rank_ic"] == 1.0, out

# inf factor values are excluded, not ranked as top
f2 = {"2026-01-02": {**{f"T{i}": float(i) for i in range(9)},
                     "TX": float("inf")}}
r2 = {"2026-01-02": {**{f"T{i}": float(i) for i in range(9)}, "TX": -99.0}}
out = rank_ic_series(f2, r2)
assert out["rank_ic"] == 1.0, out

# Non-finite Sharpe / returns -> None, not NaN
assert deflated_sharpe(float("nan"), 10, 100) is None
assert deflated_sharpe(float("inf"), 10, 100) is None
assert deflated_sharpe(0.1, 10, 100, sr_std=float("nan")) is None
assert bootstrap_ci([1, 2, float("nan"), 3, 4, 5], n=100) is None
# Valid inputs unchanged in kind
assert 0 <= deflated_sharpe(0.1, 10, 100) <= 1
assert bootstrap_ci([1, 2, 3, 4, 5], n=100)["mean_pct"] == 3.0
print("test_evaluation OK")
