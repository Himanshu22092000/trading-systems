"""Corrupt earnings timestamp must fail closed in is_earnings_within_48h.
Run: .venv/bin/python tests/test_nonfinite_earnings.py"""
import sys
sys.path.insert(0, ".")
from core.indicators import is_earnings_within_48h as f

now = 1_700_000_000.0
# Valid behaviour unchanged.
assert f({"earningsTimestamp": now + 24 * 3600}, now_ts=now)
assert f({"earningsTimestampStart": now - 47 * 3600}, now_ts=now)
assert not f({"earningsTimestamp": now + 72 * 3600}, now_ts=now)
assert not f({}, now_ts=now)
assert not f({"earningsTimestamp": None}, now_ts=now)
assert not f(None, now_ts=now)

# Present-but-corrupt timestamp previously returned False (abs(NaN-now)
# <= 48h is False), silently disabling the earnings veto.
for bad in (float("nan"), float("inf"), float("-inf"), "soon", object()):
    assert f({"earningsTimestamp": bad}, now_ts=now), bad
    assert f({"earningsTimestampStart": bad}, now_ts=now), bad
# Corrupt second key cannot be waved through by a valid far first key.
assert f({"earningsTimestamp": now + 72 * 3600,
          "earningsTimestampStart": float("nan")}, now_ts=now)
# Corrupt clock with a real timestamp present also fails closed.
assert f({"earningsTimestamp": now}, now_ts=float("nan"))
assert f({"earningsTimestamp": now}, now_ts="x")

print("test_nonfinite_earnings OK")
