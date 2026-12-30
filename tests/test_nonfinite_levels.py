import math, sys
sys.path.insert(0, ".")
from core.execution import trader_levels
from core.risk import kelly_fraction

NAN, INF = float("nan"), float("inf")

def test_trader_levels_normal_unchanged():
    assert trader_levels(100, 2, 92, 118) == (94, 118, 6)
    assert trader_levels(100, 5, 90, 120) == (90, 120, 10)

def test_trader_levels_nonfinite_entry_or_atr_fails_closed():
    for entry, atr in [(NAN, 5), (INF, 5), (100, NAN), (100, INF),
                       (100, 0), (100, -1), (0, 5), (None, 5), (100, None)]:
        stop, target, risk = trader_levels(entry, atr, 90, 120)
        assert math.isnan(stop) and math.isnan(target) and math.isnan(risk)

def test_trader_levels_nonfinite_support_resistance_falls_back():
    # Absent support -> 2ATR stop; absent resistance -> 2R target floor.
    assert trader_levels(100, 5, NAN, 120) == (90, 120, 10)
    assert trader_levels(100, 5, INF, 120) == (90, 120, 10)
    assert trader_levels(100, 5, 90, NAN) == (90, 120, 10)
    stop, target, risk = trader_levels(100, 5, NAN, NAN)
    assert (stop, target, risk) == (90, 120, 10)
    assert all(math.isfinite(v) for v in (stop, target, risk))

def test_kelly_nonfinite_is_zero_not_max():
    for args in [(NAN, 2, 1), (0.6, NAN, 1), (0.6, 2, NAN),
                 (INF, 2, 1), (0.6, INF, 1), (0.6, 2, INF),
                 (1.5, 2, 1), (0.6, 0, 1), (0.6, -1, 1)]:
        assert kelly_fraction(*args) == 0.0
    assert kelly_fraction(0.6, 2, 1, cap=NAN) == 0.0
    assert 0 < kelly_fraction(0.6, 2, 1) <= 0.10

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_nonfinite_levels ok")
