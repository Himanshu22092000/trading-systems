"""Corrupt reflection inputs fail closed — no network, no evidence run."""
import sys; sys.path.insert(0, ".")
from core.reflection import deterministic_hypothesis, _split_half_pf, _gate_passed

nan, inf = float("nan"), float("inf")
cfg = {"entry_conf": 60, "trail_atr": 3.0}
base = {"closed": 100, "win_rate": 50, "avg_win_pct": 5, "avg_loss_pct": -3}

# NaN closed count must not bypass the minimum-sample guard
assert deterministic_hypothesis({**base, "closed": nan, "win_rate": 0}, cfg) is None
assert deterministic_hypothesis({**base, "closed": "100", "win_rate": 0}, cfg) is None
# inf avg loss must not force a trail hypothesis; corrupt config likewise
assert deterministic_hypothesis({**base, "avg_loss_pct": -inf}, cfg) is None
assert deterministic_hypothesis({**base, "win_rate": 30},
                                {"entry_conf": nan, "trail_atr": 3.0}) is None
# valid paths unchanged
assert deterministic_hypothesis({**base, "win_rate": 30}, cfg)["variable"] == "entry_conf"
assert deterministic_hypothesis({**base, "avg_loss_pct": -8}, cfg)["variable"] == "trail_atr"

# split-half PF ignores corrupt rows instead of returning inf/NaN
trades = [{"entry_day": "2025-01-01", "return_pct": 4},
          {"entry_day": "2025-02-01", "return_pct": -2},
          {"entry_day": "2025-03-01", "return_pct": inf},
          {"entry_day": "2025-04-01", "return_pct": nan},
          {"entry_day": "2025-05-01", "return_pct": None}]
assert _split_half_pf(trades, "2024-06-01") == 2.0

# evidence gate: inf/NaN/zero PF never passes; valid improvement does
good = {"IN": {"alt_pf": 1.5, "base_pf": 1.2, "alt_h2_pf": 1.4, "base_h2_pf": 1.1},
        "US": {"alt_pf": 1.3, "base_pf": 1.3, "alt_h2_pf": None, "base_h2_pf": 1.0}}
assert _gate_passed(good)
for bad_pf in (inf, nan, 0, None, "1.5"):
    bad = {**good, "IN": {**good["IN"], "alt_pf": bad_pf}}
    assert not _gate_passed(bad), bad_pf
bad_h2 = {**good, "IN": {**good["IN"], "alt_h2_pf": inf}}
assert not _gate_passed(bad_h2)
assert not _gate_passed({})
print("test_nonfinite_reflection OK")
