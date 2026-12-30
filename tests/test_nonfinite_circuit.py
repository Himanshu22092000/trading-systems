import sys
sys.path.insert(0, ".")
import pandas as pd
from core.indicators import is_circuit_hit

NAN, INF = float("nan"), float("inf")

def _df(prev=100.0, last=102.0, hi=103.0, lo=101.0):
    return pd.DataFrame({"Close": [prev, last], "High": [101.0, hi],
                         "Low": [99.0, lo]})

def test_normal_bars_unchanged():
    assert is_circuit_hit(_df()) is False
    assert is_circuit_hit(_df(last=121.0, hi=122.0, lo=120.0)) is True
    assert is_circuit_hit(_df(last=105.0, hi=105.0, lo=105.0)) is True
    assert is_circuit_hit(_df().iloc[:1]) is False

def test_corrupt_bars_fail_closed():
    # NaN close -> NaN ret -> both thresholds False, veto never bound.
    for bad in (NAN, INF, -INF, 0.0, -5.0):
        assert is_circuit_hit(_df(last=bad)) is True, bad
        assert is_circuit_hit(_df(prev=bad)) is True, bad
    for bad in (NAN, INF, -INF):
        assert is_circuit_hit(_df(hi=bad)) is True, bad
        assert is_circuit_hit(_df(lo=bad)) is True, bad
    assert is_circuit_hit(_df(hi=100.0, lo=101.0)) is True  # high < low

if __name__ == "__main__":
    test_normal_bars_unchanged()
    test_corrupt_bars_fail_closed()
    print("ok")
