"""Corrupt next-open/slippage must fail closed in entry_fill.
Run: .venv/bin/python tests/test_nonfinite_entry_fill.py"""
import math, sys
sys.path.insert(0, ".")
from core.execution import entry_fill

# Valid fills unchanged, incl. zero slippage (zero-cost stress).
assert abs(entry_fill(101, 0.001) - 101.101) < 1e-9
assert entry_fill(100, 0) == 100.0

# Corrupt open: NaN/inf/zero/negative/None/non-numeric -> NaN entry,
# which engine/backtest gates reject (previously 0/-5.005 cheap fills).
for bad in (float("nan"), float("inf"), float("-inf"), 0, -5, None, "x"):
    assert math.isnan(entry_fill(bad, 0.001)), bad

# Corrupt slippage: negative was a rebate (entry 50 on open 100),
# >=1 doubled/negated the fill, NaN/inf poisoned it.
for bad in (float("nan"), float("inf"), -0.5, 1, 2, None, "x"):
    assert math.isnan(entry_fill(100, bad)), bad

print("test_nonfinite_entry_fill OK")
