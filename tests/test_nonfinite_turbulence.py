"""Corrupt stress-gate inputs must fail closed, never open or crash.
Run: .venv/bin/python tests/test_nonfinite_turbulence.py"""
import math, sys
sys.path.insert(0, ".")
import numpy as np
from core.turbulence import (turbulence_index, turbulence_gate,
                             dissimilarity_index, regime_gate)

rng = np.random.default_rng(1)
r = rng.normal(0, 0.01, (150, 5))

# valid behaviour unchanged
assert turbulence_gate(r)["blocked"] is False
assert turbulence_gate(r, threshold=0.0)["blocked"] is True
assert regime_gate(list(np.linspace(100, 200, 300)))["regime"] == "bull"
assert dissimilarity_index([0, 0], rng.normal(0, 1, (100, 2))) < 3

# corrupt threshold previously compared False -> blocked=False ("normal")
for bad_thr in (math.nan, math.inf, -1.0, "high", object()):
    g = turbulence_gate(r, threshold=bad_thr)
    assert g["blocked"] is True and g["threshold"] is None, bad_thr

# corrupt returns: index is inf (never NaN), gate blocks, no crash on junk
bad = r.copy(); bad[-1, 0] = np.nan
assert turbulence_index(bad) == float("inf")
assert turbulence_gate(bad)["blocked"] is True
assert turbulence_gate([["x"] * 5] * 150)["blocked"] is True
assert turbulence_index("junk") == 0.0

# mismatched / scalar / junk feature vectors are OOD, not a crash
hist = rng.normal(0, 1, (100, 3))
assert dissimilarity_index([1, 2], hist) == float("inf")
assert dissimilarity_index(1.0, hist) == float("inf")
assert dissimilarity_index(["a", "b", "c"], hist) == float("inf")

# corrupt regime history: negative bars once gave risk_on=True
assert regime_gate([-100.0] * 59 + [110.0])["risk_on"] is False
assert regime_gate([100.0] * 59 + [0.0])["risk_on"] is False
assert regime_gate(["x"] * 70)["risk_on"] is False
assert regime_gate([[100.0]] * 70)["risk_on"] is False

# corrupt lookback: crashed, or NaN turbulence failing the gate open
for bad_lb in ("x", None, math.nan, 1.5, 0, True, -5, 29):
    assert turbulence_index(r, lookback=bad_lb) == float("inf"), bad_lb
assert math.isfinite(turbulence_index(r, lookback=30))
assert turbulence_gate(r, threshold=True)["blocked"] is True
assert dissimilarity_index([], np.empty((40, 0))) == float("inf")

print("test_nonfinite_turbulence: all pass")
