"""Cost models: corrupt inputs fail closed, valid costs unchanged."""
import sys; sys.path.insert(0, ".")
import math
from india.costs import round_trip_cost_pct as in_cost
from us.costs import round_trip_cost_pct as us_cost

assert in_cost(1000, 100) == 0.538          # valid India cost unchanged
assert us_cost(100, 10) == 0.203             # valid US cost unchanged
assert in_cost() > 0 and us_cost() > 0

def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False

for args in [(0, 100), (1000, 0), (-100, 100), (1000, -1),
             (math.nan, 100), (math.inf, 100),
             (1000, 100, math.nan), (1000, 100, -0.1)]:
    assert raises(in_cost, *args), args     # was crash / NaN / fake cost
for kwargs in [dict(price=0), dict(qty=0), dict(price=-1),
               dict(qty=math.nan), dict(slippage_pct=math.inf),
               dict(fx_spread_pct=-0.1), dict(fx_spread_pct=math.nan)]:
    assert raises(us_cost, **kwargs), kwargs
print("test_costs OK")
