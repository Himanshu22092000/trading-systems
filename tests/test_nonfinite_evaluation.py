import sys
sys.path.insert(0, ".")
import pandas as pd
from core.evaluation import (quantile_returns, cost_sensitivity,
                             random_entry_monte_carlo, calibration)

NAN, INF = float("nan"), float("inf")

def test_normal_unchanged():
    f = {f"t{i}": i for i in range(20)}
    r = {f"t{i}": 0.01 * i for i in range(20)}
    q = quantile_returns(f, r)
    assert q["monotonic"] is True and q["spread_top_bottom_pct"] == 16.0, q
    assert cost_sensitivity([{"return_pct": 5}, {"return_pct": -1}], 0.42) == {
        "1x": {"total_return_pct": 4.0, "win_rate": 50.0},
        "2x": {"total_return_pct": 3.16, "win_rate": 50.0}}
    df = pd.DataFrame({"Close": [100.0 + i * 0.1 for i in range(300)]})
    mc = random_entry_monte_carlo(df, 5, runs=20)
    assert mc is not None and mc["p95_pct"] >= mc["median_pct"], mc
    cal = calibration([{"confidence": 82, "return_pct": 5},
                       {"confidence": 85, "return_pct": -5}])
    assert cal == {"80-89": {"n": 2, "win_rate": 50.0,
                             "avg_return_pct": 0.0}}, cal

def test_corrupt_inputs_fail_closed():
    # inf forward return previously: spread=inf, monotonic=True.
    f = {f"t{i}": i for i in range(20)}
    r = {f"t{i}": (INF if i == 19 else 0.01 * i) for i in range(20)}
    q = quantile_returns(f, r)
    assert q["spread_top_bottom_pct"] != INF, q
    # NaN trade previously poisoned total to NaN, counted in denominator.
    cs = cost_sensitivity([{"return_pct": 5}, {"return_pct": NAN}], 0.42)
    assert cs["1x"] == {"total_return_pct": 5.0, "win_rate": 100.0}, cs
    cs = cost_sensitivity([{"return_pct": 5}], INF)
    assert cs == {"1x": {"total_return_pct": None, "win_rate": None},
                  "2x": {"total_return_pct": None, "win_rate": None}}, cs
    # NaN/zero close previously gave p95 NaN/inf.
    for bad in (NAN, INF, 0.0, -1.0):
        df = pd.DataFrame({"Close": [100.0] * 300})
        df.loc[250, "Close"] = bad
        assert random_entry_monte_carlo(df, 5, runs=20) is None, bad
    # NaN return previously counted in n, avg NaN.
    cal = calibration([{"confidence": 85, "return_pct": NAN},
                       {"confidence": 85, "return_pct": 10}])
    assert cal == {"80-89": {"n": 1, "win_rate": 100.0,
                             "avg_return_pct": 10.0}}, cal

if __name__ == "__main__":
    test_normal_unchanged()
    test_corrupt_inputs_fail_closed()
    print("ok")
