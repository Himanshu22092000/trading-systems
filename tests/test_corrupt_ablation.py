"""Corrupt ablation inputs must abstain, not fake Phase 3 IC evidence.
Run: .venv/bin/python tests/test_corrupt_ablation.py"""
import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.ablation import collect, ablate, confidence_buckets, dsr_for, SIGNALS

def panel(n_periods=6):
    rows = []
    for per in range(n_periods):
        for i in range(30):
            r = {s: float(i) for s in SIGNALS}
            r.update(period=per, fwd=i / 1000, cost=0.004, confidence=70.0)
            rows.append(r)
    return pd.DataFrame(rows)

clean = panel()
assert ablate(clean)["momentum_20d"]["pooled"]["rank_ic"] == 1.0

# Mixed bool fwd: True read as +100% return, faking top-quintile gains.
bad = panel(); bad["fwd"] = bad["fwd"].astype(object); bad.loc[29, "fwd"] = True
out = ablate(bad)["momentum_20d"]["pooled"]
assert out["topq_net_pct_per_period"] < 2.3, out  # clean 2.25, fake 4.947
# Bool signal column: n_obs must not count True as signal 1.0.
bad = panel(); bad["momentum_20d"] = True
assert ablate(bad)["momentum_20d"]["n_obs"] == 0
# Bool/string period collapses or crashes period split.
bad = panel(); bad["period"] = True
assert ablate(bad) == {}
bad = panel(); bad["period"] = "x"
assert ablate(bad) == {} and confidence_buckets(bad) == {}
# Structurally corrupt panels abstain instead of crashing.
assert ablate(None) == {} and ablate(pd.DataFrame({"period": [0]})) == {}
assert confidence_buckets(None) == {}
assert dsr_for(clean, signal="nope")["dsr"] is None
for nt in (True, 0, -5, "x", 1.5):
    assert dsr_for(panel(36), n_trials=nt)["note"] == "invalid n_trials"

# collect: corrupt args abstain (horizon=True made overlapping 1-bar
# periods against 20d forwards; warmup<0 bypassed indicator history).
idx = pd.bdate_range("2020-01-01", periods=400)
df = pd.DataFrame({"Close": 100.0 + np.arange(400) * 0.1,
                   "Volume": 1e6}, index=idx)
assert len(collect({"AAA": df}, "US")) > 0
for kw in ({"horizon": True}, {"horizon": 0}, {"horizon": -20},
           {"warmup": True}, {"warmup": -5}, {"warmup": "x"}):
    assert collect({"AAA": df}, "US", **kw).empty, kw
assert collect({"AAA": df}, "XX").empty
assert collect([df], "US").empty
assert collect({"AAA": "junk"}, "US").empty
bool_df = pd.DataFrame({"Close": True, "Volume": 1e6}, index=idx)
assert collect({"AAA": bool_df}, "US").empty
# fund_tickers as a bare string must not become a set of characters
# (would trigger PIT lookups for single-letter tickers).
assert len(collect({"A": df}, "US", fund_tickers="A")) > 0
print("ok")
