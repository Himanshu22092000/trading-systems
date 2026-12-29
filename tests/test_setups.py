"""setup_tags: corrupt bars fail closed (no tags), clean data unchanged."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.setups import setup_tags

BASE = list(np.linspace(100, 120, 80))
def tags(closes):
    return setup_tags(pd.DataFrame({"Close": closes}))

assert "breakout_20d_high" in tags(BASE)          # clean still tagged
c = BASE.copy(); c[-1] = float("inf")
assert tags(c) == []                              # inf is not a breakout
for bad in (float("nan"), 0.0, -5.0):
    c = BASE.copy(); c[-10] = bad
    assert tags(c) == [], bad                     # corrupt bar: no tags
c = BASE.copy(); c[0] = float("nan")              # outside last-60 window
assert "breakout_20d_high" in tags(c)
assert tags(BASE[:59]) == []                      # short series
print("test_setups OK")
