"""Corrupt stage-1 values must not pass the screener prefilter.
Run: .venv/bin/python tests/test_nonfinite_screener.py"""
import math, sys
sys.path.insert(0, ".")
from core.screener import stage1_eligible, MIN_ADTV, MIN_PRICE

good = {"adtv": MIN_ADTV["IN"] * 2, "price": 100.0}
assert stage1_eligible(good, 80.0, "IN", 120)
assert not stage1_eligible(good, 80.0, "IN", 59)          # too few bars
assert not stage1_eligible({"adtv": 1.0, "price": 100.0}, 80.0, "IN", 120)
assert not stage1_eligible(
    {"adtv": MIN_ADTV["IN"] * 2, "price": MIN_PRICE["IN"] - 1}, 80.0, "IN", 120)

# inf ADTV previously passed `>= floor` and could take a shortlist slot
# on a high pre-score; NaN/inf price or pre-score likewise fail closed.
for bad_tech, bad_pre in [
        ({"adtv": math.inf, "price": 100.0}, 95.0),
        ({"adtv": math.nan, "price": 100.0}, 95.0),
        ({"adtv": MIN_ADTV["IN"] * 2, "price": math.inf}, 95.0),
        ({"adtv": MIN_ADTV["IN"] * 2, "price": math.nan}, 95.0),
        (good, math.inf), (good, math.nan), (good, None),
        ({"price": 100.0}, 80.0), ({"adtv": "x", "price": 100.0}, 80.0)]:
    assert not stage1_eligible(bad_tech, bad_pre, "IN", 120), (bad_tech, bad_pre)

print("test_nonfinite_screener OK")
