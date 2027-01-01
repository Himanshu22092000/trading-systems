"""Corrupt parity inputs must never report a zero-diff pass."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, pandas as pd
from core.parity_replay import replay_frames, entry_fill_parity

n = 160
close = np.linspace(100, 120, n)
df = pd.DataFrame({"Open": close, "High": close * 1.01,
                   "Low": close * 0.99, "Close": close},
                  index=pd.date_range("2026-01-01", periods=n, freq="B"))

# Valid replay still passes, now with explicit ok.
rep = replay_frames({"T": df}, days=30, market="IN")
assert rep["diff_count"] == 0 and rep["ok"] is True, rep

# Empty / corrupt top-level inputs: fake pass before, fail now.
for frames, days, market in [({}, 30, "IN"), ("T", 30, "IN"),
                             (None, 30, "IN"), ({"T": df}, -5, "IN"),
                             ({"T": df}, 0, "IN"), ({"T": df}, True, "IN"),
                             ({"T": df}, "30", "IN"), ({"T": df}, 30, "XX"),
                             ({"T": df}, 30, None)]:
    rep = replay_frames(frames, days=days, market=market)
    assert rep["ok"] is False and rep["diff_count"] >= 1, rep

# Corrupt frames crash or fake-pass before; fail closed now.
bad_frames = [None, "x", df.assign(Close=np.nan), df.assign(High=np.inf),
              df.assign(Low=0), df.assign(Close=-1),
              df.drop(columns=["Low"]),
              df.assign(High=df["Low"] * 0.5),
              df.reset_index(drop=True),
              df.iloc[::-1]]
for bad in bad_frames:
    rep = replay_frames({"T": bad}, days=30)
    assert rep["ok"] is False and rep["diff_count"] >= 1, rep

# Insufficient bars is not a pass either (nothing was replayed).
rep = replay_frames({"T": df.iloc[:50]}, days=30)
assert rep["ok"] is False and rep["diff_count"] == 0, rep

# One good + one corrupt ticker cannot pass overall.
rep = replay_frames({"T": df, "BAD": None}, days=30)
assert rep["ok"] is False and rep["diff_count"] >= 1, rep

# Entry-fill parity: unknown market fails, valid still passes.
assert entry_fill_parity("XX")["ok"] is False
assert entry_fill_parity("IN")["ok"] is True
print("test_corrupt_parity_replay OK")
