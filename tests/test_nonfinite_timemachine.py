import sys, math
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.timemachine import odds

NAN, INF = float("nan"), float("inf")

def _df():
    rng = np.random.default_rng(1)
    return pd.DataFrame(
        {"Close": 100 * np.cumprod(1 + rng.normal(0, 0.01, 300))})

def test_normal_unchanged():
    r = odds(_df(), 100, 95, 115)
    assert "error" not in r, r
    assert all(math.isfinite(r[k]) for k in
               ("target_first_pct", "stop_first_pct", "neither_pct", "avg_r"))
    total = r["target_first_pct"] + r["stop_first_pct"] + r["neither_pct"]
    assert abs(total - 100.0) < 0.2, r

def test_corrupt_inputs_fail_closed():
    # NaN entry used to report neither=100%/avg_r=NaN as real odds; inf
    # target and NaN stop silently distorted them; an inf/zero close in
    # the bootstrap window inflated target-first odds; paths=0 gave NaN
    # percentages instead of an error.
    df = _df()
    for entry, stop, target in [(NAN, 95, 115), (100, NAN, 115),
                                (100, 95, NAN), (INF, 95, 115),
                                (100, -INF, 115), (100, 95, INF),
                                (0, -5, 115), (100, 0, 115),
                                (None, 95, 115), ("x", 95, 115)]:
        assert "error" in odds(df, entry, stop, target), (entry, stop, target)
    for bad in (NAN, INF, 0, -10):
        corrupt = df.copy()
        corrupt.loc[corrupt.index[-5], "Close"] = bad
        assert "error" in odds(corrupt, 100, 95, 115), bad
    for kw in ({"paths": 0}, {"paths": -10}, {"hold_days": 0},
               {"hold_days": -1}, {"paths": NAN}, {"hold_days": INF}):
        assert "error" in odds(df, 100, 95, 115, **kw), kw
    # Corrupt seed crashed default_rng; bool entry/hold read as 1/1 day;
    # fractional hold_days silently truncated.
    for kw in ({"seed": "x"}, {"seed": -1}, {"seed": 1.5},
               {"seed": True}, {"hold_days": True}, {"paths": True},
               {"hold_days": 2.9}, {"paths": 10.5}):
        assert "error" in odds(df, 100, 95, 115, **kw), kw
    assert "error" in odds(df, True, 0.5, 2)
    assert "error" in odds(None, 100, 95, 115)
    assert "error" in odds(pd.DataFrame({"Close": [100.0] * 30}),
                           100, 95, 115)

if __name__ == "__main__":
    test_normal_unchanged()
    test_corrupt_inputs_fail_closed()
    print("test_nonfinite_timemachine OK")
