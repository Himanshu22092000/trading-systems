"""Corrupt trader inputs fail closed: never BUY on NaN levels, never crash."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.trader import trader_proposal

GOOD = {"price": 100.0, "atr": 2.0, "support": 95.0, "resistance": 110.0}

p = trader_proposal(GOOD, {"verdict": "bull"})
assert p["proposed_action"] == "BUY" and p["risk_reward"] > 0, p
assert trader_proposal(GOOD, {"verdict": "bear"})["proposed_action"] == "HOLD"

for bad in [
    {**GOOD, "atr": float("nan")},
    {**GOOD, "atr": float("inf")},
    {**GOOD, "atr": 0.0},
    {**GOOD, "atr": -2.0},
    {**GOOD, "price": float("inf")},
    {**GOOD, "price": float("nan")},
    {**GOOD, "price": -100.0},
    {**GOOD, "price": "not-a-number"},
    {**GOOD, "price": None},
    {},
    None,
]:
    p = trader_proposal(bad, {"verdict": "bull"})
    assert p["proposed_action"] == "HOLD", (bad, p)
    assert p["risk_reward"] == 0.0, (bad, p)

# Corrupt support/resistance fall back to ATR levels, still a valid BUY.
p = trader_proposal({**GOOD, "support": float("nan"),
                     "resistance": float("inf")}, {"verdict": "bull"})
assert p["proposed_action"] == "BUY", p
assert all(math.isfinite(p[k]) for k in ("entry", "target", "stop_loss")), p

# Missing/corrupt debate never crashes.
assert trader_proposal(GOOD, {})["proposed_action"] == "BUY"
assert trader_proposal(GOOD, None)["proposed_action"] == "BUY"

print("test_nonfinite_trader OK")
