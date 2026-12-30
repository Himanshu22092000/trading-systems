import sys
sys.path.insert(0, ".")
from core.risk import correlation_check, daily_risk_budget

NAN, INF = float("nan"), float("inf")
BASE = [0.01, -0.02, 0.015, 0.005, -0.01] * 4

def test_normal_correlation_unchanged():
    reasons, _ = correlation_check(BASE, {"X": [-x for x in BASE]})
    assert reasons == []
    reasons, corrs = correlation_check(BASE, {"X": list(BASE)})
    assert corrs["X"] == 1.0 and reasons == ["correlation_cap:X:1.0"]
    assert daily_risk_budget([100], 100_000, 500) == []
    assert daily_risk_budget([1500], 100_000, 600) == ["daily_risk_budget"]

def test_corrupt_returns_fail_closed():
    # NaN return -> NaN correlation -> NaN > cap is False, cap never bound.
    for bad in (NAN, INF, -INF):
        held = list(BASE); held[-1] = bad
        reasons, _ = correlation_check(BASE, {"X": held})
        assert reasons == ["invalid_correlation:X"], (bad, reasons)
        new = list(BASE); new[0] = bad
        reasons, _ = correlation_check(new, {"X": list(BASE)})
        assert reasons == ["invalid_correlation:X"], (bad, reasons)
    reasons, _ = correlation_check(BASE, {"X": list(BASE)}, cap=NAN)
    assert reasons == ["invalid_correlation:X"]

def test_corrupt_daily_budget_fails_closed():
    # NaN already-taken amount poisoned the sum; budget never bound.
    for bad in (NAN, INF, -500, None):
        assert daily_risk_budget([bad], 100_000, 500) == \
            ["invalid_capital_or_value"], bad
    assert daily_risk_budget([100], 100_000, 500,
                             max_daily_risk_pct=NAN) == \
        ["invalid_capital_or_value"]

if __name__ == "__main__":
    test_normal_correlation_unchanged()
    test_corrupt_returns_fail_closed()
    test_corrupt_daily_budget_fails_closed()
    print("test_nonfinite_correlation OK")
