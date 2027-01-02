"""Corrupt persona score inputs fail closed to neutral.
Run: .venv/bin/python tests/test_corrupt_personas.py"""
import sys
sys.path.insert(0, ".")
from core.personas import buffett, committee, _vote

# valid unchanged
assert buffett({"returnOnEquity": 0.2, "debtToEquity": 10}, 60)["score"] == 75
assert buffett({}, 0)["score"] == 0
assert buffett({}, 100)["score"] == 100

# bool fs previously read as score 1: SELL with confidence 98
for bad in (True, False, -1, 101, 1000, "90", None):
    v = buffett({}, bad)
    assert v["score"] == 50 and v["signal"] == "HOLD" and v["confidence"] == 0, (bad, v)
# fund bonuses still apply on the neutral base
assert buffett({"returnOnEquity": 0.2, "debtToEquity": 10}, True)["score"] == 65

# committee with corrupt fs stays neutral, no fake bearish tilt
c = committee({}, True, {"volatility_20d": 0.2, "distance_52w_high": -0.05})
assert c["votes"][0]["score"] == 50 and c["debate_modifier"] >= 0

# _vote itself: bool neutral, out-of-range clamped not amplified
assert _vote("x", True, "y")["score"] == 50
assert _vote("x", 1000, "y")["score"] == 100
assert _vote("x", -1000, "y")["score"] == 0

print("test_corrupt_personas: all pass")
