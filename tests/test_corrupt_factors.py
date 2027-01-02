"""Corrupt factor inputs must score neutral/missing, not fake alpha.
Run: .venv/bin/python tests/test_corrupt_factors.py"""
import sys
sys.path.insert(0, ".")
import numpy as np
from core.factors import (factor_score, fundamental_factors, zscores,
                          rank_scores, composite_rank,
                          information_coefficient)

# Clean values still work.
assert factor_score({"momentum_60d": 0.25, "momentum_20d": 0.125}) == 75
assert fundamental_factors({"trailingPE": 20})["value_earnings_yield"] == 0.05
assert rank_scores({"A": 1.0, "B": 2.0}) == {"A": 50.0, "B": 100.0}

# Bool momentum read as +100% and faked the max-bonus 75; now neutral.
assert factor_score({"momentum_60d": True, "momentum_20d": True}) == 50
assert factor_score({"momentum_60d": np.bool_(True)}) == 50
assert factor_score(None) == 50
assert factor_score([("momentum_60d", 1)]) == 50

# Bool fundamentals: PE True gave yield 1.0 (top value), ROE True 1.0.
ff = fundamental_factors({"trailingPE": True, "returnOnEquity": True,
                          "marketCap": True, "debtToEquity": False})
assert ff == {"value_earnings_yield": None, "quality_roe": None,
              "quality_margin": None, "quality_low_leverage": None,
              "growth_revenue": None, "size_log_mcap": None}, ff
assert all(v is None for v in fundamental_factors(None).values())
assert all(v is None for v in fundamental_factors("x").values())

# Bool in cross-section ranked top (100) / extreme z; now missing.
assert rank_scores({"A": True, "B": 0.1, "C": 0.2})["A"] == 50.0
assert zscores({"A": True, "B": 0.1, "C": 0.2, "D": 0.3})["A"] == 0.0
assert zscores(None) == {} and rank_scores([1, 2]) == {}

# Corrupt containers abstain instead of crashing the scan.
assert composite_rank(None) == {}
r = composite_rank({"A": None, "B": {"momentum_60d": 0.1},
                    "C": {"momentum_60d": True}})
assert set(r) == {"A", "B", "C"} and r["C"] == r["A"]
assert information_coefficient(None, {}) is None
assert information_coefficient({}, None) is None

# Bool factor/return entries are not IC evidence: 7 real + 3 bool < 8.
fv = {chr(65 + i): float(i) for i in range(7)}
fv.update({"X": True, "Y": False, "Z": True})
fr = {chr(65 + i): i / 100 for i in range(7)}
fr.update({"X": 0.5, "Y": -0.5, "Z": True})
assert information_coefficient(fv, fr) is None
fv["H"], fr["H"] = 7.0, 0.07
assert information_coefficient(fv, fr) == 1.0
print("ok")
