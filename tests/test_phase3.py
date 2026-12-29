"""Phase 3 ablation tests: synthetic panel, known IC sign, embargo split."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, pandas as pd
from core.ablation import ablate, confidence_buckets, _nw_t, collect

# Perfect factor: fwd = factor rank; anti factor: reversed
rows = []
for per in range(12):
    for j in range(40):
        rows.append({"ticker": f"T{j}", "period": per, "date": "2024-01-01",
                     "fwd": j / 1000.0, "cost": 0.004,
                     "fundamental": float(j), "technical": float(40 - j),
                     "momentum_20d": float(j), "momentum_60d": float(j),
                     "momentum_120d": float(j), "reversal_20d": float(-j),
                     "neg_volatility_60d": float(j),
                     "distance_52w_high": float(j),
                     "combined_ft": float(j),
                     "confidence": 80 if j >= 20 else 70})
panel = pd.DataFrame(rows)
out = ablate(panel)
assert out["fundamental"]["pooled"]["rank_ic"] == 1.0, out["fundamental"]
assert out["technical"]["pooled"]["rank_ic"] == -1.0, out["technical"]
assert out["fundamental"]["half1"]["periods"] == 5, out["fundamental"]
assert out["fundamental"]["half2"]["periods"] == 5, out["fundamental"]
assert out["fundamental"]["pooled"]["net_pf"] is None or \
    out["fundamental"]["pooled"]["net_pf"] > 1
assert _nw_t([0.1] * 10) is None or _nw_t([0.1, 0.2, 0.1, 0.2]) > 0
b = confidence_buckets(panel)
assert b["75-85_pooled"]["n"] == 240 and b["65-74_pooled"]["n"] == 240, b
assert b["75-85_pooled"]["avg_net_pct"] > b["65-74_pooled"]["avg_net_pct"]

# collect(): liquid gate + non-overlapping periods on synthetic bars
idx = pd.date_range("2020-01-01", periods=400, freq="B")
df = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0,
                   "Close": np.linspace(100, 140, 400),
                   "Volume": 1_000_000.0}, index=idx)
p = collect({"AAA.NS": df}, "IN")
assert len(p) == 6, len(p)  # (400-260-20)//20 = 6 periods
assert p["fundamental"].isna().all()  # no PIT sample -> dropped, not faked
print("test_phase3 OK")
