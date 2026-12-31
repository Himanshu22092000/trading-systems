"""Corrupt ablation panel rows must be excluded, not fake IC evidence.
Run: .venv/bin/python tests/test_nonfinite_ablation.py"""
import math, sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.ablation import ablate, confidence_buckets, dsr_for, SIGNALS

def panel(n_periods=6):
    rows = []
    for per in range(n_periods):
        for i in range(30):
            r = {s: float(i) for s in SIGNALS}
            r.update(period=per, fwd=i / 1000, cost=0.004, confidence=70.0)
            rows.append(r)
    return pd.DataFrame(rows)

clean = panel()
base = ablate(clean)["momentum_20d"]
assert base["n_obs"] == 180 and base["pooled"]["rank_ic"] == 1.0
assert confidence_buckets(clean)["65-74_pooled"]["n"] == 180

# dropna keeps inf: inf signal ranked top, inf fwd made avg_net_pct=inf,
# NaN cost poisoned net. Corrupt rows now excluded everywhere.
bad = panel()
bad.loc[0, "momentum_20d"] = np.inf
bad.loc[1, "fwd"] = np.inf
bad.loc[2, "cost"] = np.nan
bad.loc[3, "confidence"] = np.inf
out = ablate(bad)["momentum_20d"]
assert out["n_obs"] == 179, out
assert math.isfinite(out["pooled"]["topq_net_pct_per_period"]), out
cb = confidence_buckets(bad)["65-74_pooled"]
assert cb["n"] == 177 and math.isfinite(cb["avg_net_pct"]), cb

# DSR path: corrupt rows in every period must not yield inf/nan Sharpe.
big = panel(35)
big.loc[big.period == 0, "combined_ft"] = np.inf
big.loc[1, "fwd"] = np.inf
d = dsr_for(big)
assert d["periods"] == 34, d
assert d["sharpe_annualised"] is None or math.isfinite(d["sharpe_annualised"]), d
print("ok")
