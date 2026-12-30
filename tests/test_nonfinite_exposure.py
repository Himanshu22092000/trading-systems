import sys
sys.path.insert(0, ".")
from core.risk import exposure_check
from core.clamps import sector_cap_reason

NAN, INF = float("nan"), float("inf")
HELD = [{"ticker": "X", "sector": "Tech", "value": 1000}]

def test_normal_exposure_unchanged():
    assert exposure_check(HELD, 100_000, 5000, "Tech") == []
    assert "sector_cap" in exposure_check(HELD, 10_000, 5000, "Tech")
    assert sector_cap_reason(HELD, 100_000, 5000, "Tech") == []
    # Unknown sector still cannot bind (labelled behaviour, unchanged).
    assert sector_cap_reason(HELD, 100_000, 5000, None) == []

def test_corrupt_position_value_fails_closed():
    # NaN value poisoned gross/sector sums so no cap ever bound; a
    # negative value offset real exposure.
    for bad in (NAN, INF, -90_000, None):
        held = [{"ticker": "X", "sector": "Tech", "value": bad}]
        assert exposure_check(held, 100_000, 90_000, "Tech"), bad
        assert sector_cap_reason(held, 100_000, 90_000, "Tech"), bad

def test_corrupt_equity_or_caps_fail_closed():
    for bad in (NAN, INF, 0, -1):
        assert sector_cap_reason(HELD, bad, 5000, "Tech"), bad
    assert sector_cap_reason(HELD, 100_000, NAN, "Tech")
    assert sector_cap_reason(HELD, 100_000, 5000, "Tech", NAN)
    assert exposure_check(HELD, 100_000, 5000, "Tech", max_gross_pct=NAN)
    assert exposure_check(HELD, 100_000, 5000, "Tech", max_positions=NAN)

if __name__ == "__main__":
    test_normal_exposure_unchanged()
    test_corrupt_position_value_fails_closed()
    test_corrupt_equity_or_caps_fail_closed()
    print("test_nonfinite_exposure OK")
