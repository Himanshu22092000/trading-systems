"""DD-halt permanent-lockout regression (found 30 Dec 2026).

Old rule: halt at >=15% DD, unhalt only on recovery to <=5%. Once
halted positions close, equity is flat and can never recover, so
entries were blocked forever (US sim took no trades after 2022).
Fix: 30-day cooling-off, then rebase active peak to current equity
(core.risk.DrawdownHalt, shared by paper + backtest).
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.risk import drawdown_state, DrawdownHalt

# Flat equity after a -16% halt: still halted before cooling-off ends
assert drawdown_state([100, 84] + [84] * 29)["halted"] is True
# ...and resumes after it (this was permanently True before the fix)
s = drawdown_state([100, 84] + [84] * 500)
assert s["halted"] is False and s["rebases"] == 1, s
assert s["peak"] == 84.0  # active peak rebased
# True drawdown from all-time high is still reported, not hidden
assert s["all_time_peak"] == 100.0
assert s["drawdown_from_all_time_pct"] == 16.0, s

# Calendar days when dates are supplied (sparse paper snapshots):
# halt 1 Jan, still halted 30 Jan (29d), rebased 31 Jan (30d)
d = ["2025-12-31", "2026-01-01", "2026-01-30"]
assert drawdown_state([100, 84, 84], dates=d)["halted"] is True
s = drawdown_state([100, 84, 84],
                   dates=["2025-12-31", "2026-01-01", "2026-01-31"])
assert s["halted"] is False and s["last_rebase"] == "2026-01-31", s

# Recovery hysteresis unchanged: partial recovery still halts,
# recovery to <=5% unhalts with no rebase
assert drawdown_state([100, 84, 90])["halted"] is True
s = drawdown_state([100, 84, 96])
assert s["halted"] is False and s["rebases"] == 0, s
assert drawdown_state([100, 90])["halted"] is False

# After a rebase, a fresh 15% fall from the rebased peak re-halts
s = drawdown_state([100, 84] + [84] * 30 + [71])
assert s["halted"] is True and s["rebases"] == 1, s
# A smaller fall from the rebased peak does not
assert drawdown_state([100, 84] + [84] * 30 + [80])["halted"] is False

# Ablation switch reproduces the old permanent lockout exactly
assert drawdown_state([100, 84] + [84] * 500,
                      rebase_after_days=None)["halted"] is True

# Invalid config fails closed; corrupt points are ignored
assert drawdown_state([100, 90], halt_pct=float("nan"))["halted"] is True
assert drawdown_state([100, float("nan"), 0, -5, 90])["halted"] is False
assert drawdown_state([])["halted"] is False

# Incremental tracker (backtest) == whole-curve scan (paper)
curve = [100, 110, 92, 92, 95, 80] + [80] * 40 + [70]
tracker = DrawdownHalt(15.0, 5.0, 30)
for v in curve:
    state = tracker.update(v)
assert state == drawdown_state(curve), (state, drawdown_state(curve))

# Backtest integration: -18% first trade halts entries; a trade
# inside the cooling-off is skipped, one after it is taken again
# (before the fix both were skipped, forever).
import pandas as pd, numpy as np
from core.backtest import portfolio_equity
idx = pd.bdate_range("2026-01-01", "2026-03-31")
df = pd.DataFrame({"Open": 100.0, "High": 100.0, "Low": 100.0,
                   "Close": 100.0, "Volume": 2e6}, index=idx)
def trade(entry, exit_, ret):
    return {"ticker": "TEST", "entry_day": entry, "exit_day": exit_,
            "entry": 100.0, "stop": 90.0, "return_pct": ret,
            "reason": "time"}
trades = [trade("2026-01-05", "2026-01-06", -20.0),   # 90% pos -> -18% equity
          trade("2026-01-20", "2026-01-21", 5.0),     # inside cooling-off
          trade("2026-02-16", "2026-02-17", 5.0)]     # after rebase
eq = portfolio_equity({"TEST": df}, trades, "2026-01-01", "2026-03-31",
                      position_pct=90.0, live_clamps=True)
taken_days = [t["entry_day"] for t in eq["taken_trades"]]
assert taken_days == ["2026-01-05", "2026-02-16"], taken_days
assert eq["dd_halt_rebases"] == 1, eq["dd_halt_rebases"]

print("test_dd_halt_rebase OK")
