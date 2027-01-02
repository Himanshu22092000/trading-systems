"""Corrupt screener inputs must fail closed, not pass/crash.
Run: .venv/bin/python tests/test_corrupt_screener.py"""
import sys
sys.path.insert(0, ".")
from core.screener import stage1_eligible, scan, MIN_ADTV

good = {"adtv": MIN_ADTV["IN"] * 2, "price": 100.0}
assert stage1_eligible(good, 80.0, "IN", 120)

# Bool/string values previously read as numbers (pre_score=True eligible,
# string ADTV/price/pre parsed); unknown market and string n_bars crashed.
for tech, pre, market, n in [
        (good, True, "IN", 120),
        ({"adtv": str(MIN_ADTV["IN"] * 2), "price": "100"}, "80", "IN", 120),
        ({"adtv": True, "price": 100.0}, 80.0, "IN", 120),
        (good, 80.0, "XX", 120), (good, 80.0, None, 120),
        (good, 80.0, "IN", "120"), (good, 80.0, "IN", True),
        (good, 80.0, "IN", 60.5), (good, 80.0, "IN", None),
        (None, 80.0, "IN", 120), ([1, 2], 80.0, "IN", 120)]:
    assert not stage1_eligible(tech, pre, market, n), (tech, pre, market, n)

# Corrupt scan args abstain instead of crashing / scanning garbage:
# unknown market, bare-string universe (per-character), negative or
# bool shortlist_n/workers (negative silently dropped eligible tail).
assert scan(["RELIANCE.NS"], "XX") == []
assert scan("RELIANCE.NS", "IN") == []
assert scan(None, "IN") == []
assert scan(["RELIANCE.NS"], "IN", shortlist_n=-1) == []
assert scan(["RELIANCE.NS"], "IN", shortlist_n=True) == []
assert scan(["RELIANCE.NS"], "IN", workers=0) == []
assert scan(["RELIANCE.NS"], "IN", workers="10") == []

print("test_corrupt_screener OK")
