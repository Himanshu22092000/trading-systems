"""Bool/string stress-gate inputs must fail closed, not parse as numbers.
Run: .venv/bin/python tests/test_corrupt_turbulence.py"""
import sys
sys.path.insert(0, ".")
import numpy as np
from core.turbulence import (turbulence_index, turbulence_gate,
                             dissimilarity_index, regime_gate)

rng = np.random.default_rng(1)
r = rng.normal(0, 0.01, (150, 5))

# valid behaviour unchanged
assert turbulence_gate(r)["blocked"] is False
assert regime_gate(list(np.linspace(100, 200, 300)))["regime"] == "bull"
assert dissimilarity_index([0, 0], rng.normal(0, 1, (100, 2))) < 3

# bool returns read as constant 1.0 returns: turbulence 0.0, gate open
assert turbulence_index(np.ones((150, 5), dtype=bool)) == float("inf")
assert turbulence_gate(np.ones((150, 5), dtype=bool))["blocked"] is True
# string returns parsed by float() as a calm, trusted feed
assert turbulence_index(r.astype(str)) == float("inf")
assert turbulence_gate(r.astype(str))["blocked"] is True
# string threshold parsed as a bound nothing could breach
g = turbulence_gate(r, threshold="100000")
assert g["blocked"] is True and g["threshold"] is None
# string closes faked a bull regime / risk_on
g = regime_gate(["100"] * 99 + ["200"])
assert g["regime"] == "unknown" and g["risk_on"] is False
g = regime_gate([True] * 100)
assert g["regime"] == "unknown" and g["risk_on"] is False
# bool/string features read as in-distribution (DI 0.0)
assert dissimilarity_index([True, False], [[True, False]] * 40) == float("inf")
assert dissimilarity_index(["0", "0"], [["0", "0"]] * 40) == float("inf")
print("ok")
