import sys
sys.path.insert(0, ".")
import pandas as pd
from core.evaluation import (rank_ic_series, quantile_returns,
                             purged_walk_forward, deflated_sharpe,
                             bootstrap_ci, cost_sensitivity,
                             random_entry_monte_carlo, calibration)

def test_normal_unchanged():
    assert purged_walk_forward(1500)[0] == (504, 524, 650)
    assert 0 <= deflated_sharpe(0.1, 10, 100) <= 1
    assert bootstrap_ci([1, 2, 3, 4, 5], n=100)["mean_pct"] == 3.0
    df = pd.DataFrame({"Close": [100.0 + i * 0.1 for i in range(300)]})
    assert random_entry_monte_carlo(df, 5, runs=20) is not None

def test_corrupt_inputs_fail_closed():
    # bool is an int subclass: True read as Sharpe 1.0 -> DSR 1.0,
    # and as a +1% winning trade in cost/calibration/bootstrap.
    assert deflated_sharpe(True, 40, 500) is None
    assert deflated_sharpe("1", 40, 500) is None
    assert deflated_sharpe(0.1, True, 500) is None
    assert bootstrap_ci([True] * 10) is None
    assert bootstrap_ci(["1"] * 10) is None
    assert bootstrap_ci([1, 2, 3, 4, 5], n=0) is None
    assert cost_sensitivity([{"return_pct": True}], 0.4)["1x"] == {
        "total_return_pct": 0, "win_rate": None}
    assert cost_sensitivity(["x"], 0.4)["1x"]["win_rate"] is None
    assert cost_sensitivity([{"return_pct": 1}], 0.4,
                            multipliers="12") == {}
    assert calibration([{"confidence": 85, "return_pct": True}]) == {}
    assert calibration(["x"]) == {}
    assert calibration("x") == {}
    # test=0 looped forever; corrupt sizes abstain instead.
    assert purged_walk_forward(1500, test=0) == []
    assert purged_walk_forward("1500") == []
    assert purged_walk_forward(True) == []
    # q=0 / fractional q crashed; non-dict periods crashed RankIC.
    f = {i: i for i in range(20)}
    assert quantile_returns(f, f, q=0) == {"quantiles": None}
    assert quantile_returns(f, f, q=2.5) == {"quantiles": None}
    assert rank_ic_series({"d": [1, 2]}, {"d": {}}) == {
        "periods": 0, "rank_ic": None, "icir": None}
    assert rank_ic_series("x", {})["periods"] == 0
    # Negative trade/hold counts faked a 0.0 luck benchmark; runs=0
    # and a missing Close column crashed.
    df = pd.DataFrame({"Close": [100.0] * 300})
    assert random_entry_monte_carlo(df, -1, runs=10) is None
    assert random_entry_monte_carlo(df, 5, hold_days=-1) is None
    assert random_entry_monte_carlo(df, 5, runs=0) is None
    assert random_entry_monte_carlo(
        pd.DataFrame({"X": [1] * 300}), 5) is None
    assert random_entry_monte_carlo(
        pd.DataFrame({"Close": [True] * 300}), 5, runs=10) is None

if __name__ == "__main__":
    test_normal_unchanged()
    test_corrupt_inputs_fail_closed()
    print("ok")
