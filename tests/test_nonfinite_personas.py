"""Corrupt persona inputs must fail closed, never earn bonuses or crash.
Run: .venv/bin/python tests/test_nonfinite_personas.py"""
import math, sys
sys.path.insert(0, ".")
from core.personas import buffett, graham, lynch, taleb, committee

INF, NAN = math.inf, math.nan
FAC = {"volatility_20d": 0.2, "distance_52w_high": -0.05}

# valid behaviour unchanged
assert buffett({"returnOnEquity": 0.2, "debtToEquity": 10}, 60)["score"] == 75
assert graham({"trailingPE": 10, "debtToEquity": 10}, 50)["score"] == 85
assert lynch({"revenueGrowth": 0.2, "trailingPE": 10}, 50)["score"] == 85
assert taleb(FAC)["score"] == 60

# inf fundamentals previously earned bullish bonuses (Buffett 75, Lynch 85)
assert buffett({"returnOnEquity": INF, "debtToEquity": 10}, 60)["score"] == 65
assert lynch({"revenueGrowth": INF, "trailingPE": 10}, 50)["score"] == 50
assert graham({"trailingPE": INF, "debtToEquity": NAN}, 50)["score"] == 50

# non-numeric / bool / missing values are missing data, not a crash
for bad in ("high", None, True, [1], object()):
    assert buffett({"returnOnEquity": bad, "debtToEquity": bad}, 60)["score"] == 60
    assert graham({"trailingPE": bad, "debtToEquity": bad}, 50)["score"] == 50
    assert lynch({"revenueGrowth": bad, "trailingPE": bad}, 50)["score"] == 50
    assert taleb({"volatility_20d": bad, "distance_52w_high": 0})["score"] == 50
assert taleb({})["score"] == 50
assert taleb(None)["score"] == 50

# committee survives a wholly corrupt feed and stays neutral-ish
c = committee({"returnOnEquity": INF, "trailingPE": "x",
               "revenueGrowth": NAN, "debtToEquity": None}, NAN, {})
assert all(math.isfinite(v["score"]) for v in c["votes"])
assert c["committee_score"] == 50.0 and c["debate_modifier"] == 0.0

print("test_nonfinite_personas: all pass")
