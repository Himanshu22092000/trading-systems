import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.data import validate_ohlcv

NAN, INF = float("nan"), float("inf")

def _good():
    return pd.DataFrame({"Open": [1.0]*250, "High": [1.1]*250,
                         "Low": [0.9]*250, "Close": [1.0]*250,
                         "Volume": [100.0]*250})

def test_normal_bars_unchanged():
    assert validate_ohlcv(_good()) == []
    assert "warmup_bars:10<200" in validate_ohlcv(_good().head(10))
    zero_vol = _good(); zero_vol.loc[5, "Volume"] = 0  # halted bar: legit
    assert validate_ohlcv(zero_vol) == []
    no_vol = _good().drop(columns=["Volume"])
    assert validate_ohlcv(no_vol) == []

def test_corrupt_bars_fail_closed():
    # Each of these previously returned [] (clean).
    for col, bad, label in [
            ("High", INF, "non_finite_prices"),
            ("Low", -INF, "non_finite_prices"),
            ("Open", 0.0, "non_positive_prices"),
            ("Low", -0.5, "non_positive_prices"),
            ("Volume", -100.0, "invalid_volume"),
            ("Volume", NAN, "invalid_volume"),
            ("Volume", INF, "invalid_volume")]:
        d = _good(); d.loc[5, col] = bad
        assert label in validate_ohlcv(d), (col, bad, validate_ohlcv(d))
    # All-inf Close: pct_change is NaN, so only the finite check binds.
    d = _good(); d["Close"] = INF
    assert "non_finite_prices" in validate_ohlcv(d)
    # NaN label kept for compatibility; non-numeric coerces to NaN.
    d = _good(); d.loc[5, "Close"] = NAN
    assert "nan_prices" in validate_ohlcv(d)
    d = _good().astype(object); d.loc[5, "Close"] = "oops"
    assert "nan_prices" in validate_ohlcv(d)
    # Missing column flagged, not a KeyError crash.
    assert any(p.startswith("missing_columns")
               for p in validate_ohlcv(_good().drop(columns=["Close"])))

def test_corrupt_args_fail_closed():
    # NaN min_bars: warmup comparison False, so it never bound;
    # non-DataFrame crashed on .columns.
    for bad in (NAN, INF, -1, 2.5, True, "200", None):
        assert validate_ohlcv(_good(), min_bars=bad) == ["invalid_min_bars"], bad
    assert validate_ohlcv([1, 2, 3]) == ["invalid_frame"]
    assert validate_ohlcv(_good(), min_bars=0) == []

if __name__ == "__main__":
    test_normal_bars_unchanged()
    test_corrupt_bars_fail_closed()
    test_corrupt_args_fail_closed()
    print("ok")
