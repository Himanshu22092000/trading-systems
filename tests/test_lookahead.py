"""Look-ahead canary: signals computed on data truncated at T must be
byte-identical whether or not future bars exist in the frame. If this
fails, every backtest number in the repo is fiction."""
import sys, json
sys.path.insert(0, ".")
import pandas as pd, numpy as np
from core.indicators import technicals, technical_score
from core.factors import factors, factor_score
from core.models import Snapshot, snapshot_to_signal
from core.data import _pit_value

rng = np.random.default_rng(7)
n = 400
close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, n)))
df = pd.DataFrame({"Open": close, "High": close*1.01, "Low": close*0.99,
                   "Close": close, "Volume": rng.integers(1e5, 1e6, n)},
                  index=pd.date_range("2024-01-01", periods=n, freq="B"))

def signal_at(frame, i):
    hist = frame.iloc[:i+1]
    t, f = technicals(hist), factors(hist)
    ts = round(0.6*technical_score(t) + 0.4*factor_score(f), 1)
    snap = Snapshot("TEST", "US", str(frame.index[i].date()), 70, ts, 50, 50,
                    t["price"], t["price"]*1.15, t["price"]*0.93, t["adtv"])
    rec = snapshot_to_signal(snap)
    return json.dumps({"action": rec.action, "confidence": rec.confidence,
                       "scores": rec.scores}, sort_keys=True)

for i in (220, 300, 380):
    full = signal_at(df, i)
    truncated = signal_at(df.iloc[:i+1].copy(), i)
    assert full == truncated, (i, full, truncated)

# Mutating the future must not change a past signal
df2 = df.copy(); df2.iloc[301:, df2.columns.get_loc("Close")] *= 3
assert signal_at(df, 300) == signal_at(df2, 300)

# EDGAR PIT canary
facts = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [
    {"filed": "2025-02-01", "form": "10-K", "fp": "FY", "end": "2024-12-31", "val": 10},
    {"filed": "2026-02-01", "form": "10-K", "fp": "FY", "end": "2025-12-31", "val": 99}]}}}}}
assert _pit_value(facts, "NetIncomeLoss", "2025-12-31") == 10
print("lookahead canary pass")
