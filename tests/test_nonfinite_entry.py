"""Corrupt daily close must fail closed in resolve_entry.
Run: .venv/bin/python tests/test_nonfinite_entry.py"""
import sys
sys.path.insert(0, ".")
from core.live import resolve_entry

# NaN/inf/zero/negative/None/non-numeric daily price: no entry, stale
# penalty even on a closed market (previously NaN entry, stale_feeds=0;
# None crashed with TypeError).
for bad in (float("nan"), float("inf"), float("-inf"), 0, -5, None, "x"):
    for market_open in (False, True):
        r = resolve_entry("IN", bad, "2026-12-30", None, market_open)
        assert r["entry"] is None, (bad, r)
        assert r["price_source"] == "invalid_daily_close", r
        assert r["stale_feeds"] == 1, r

# Fresh quote missing timestamp/age falls back to daily, never KeyError.
r = resolve_entry("IN", 1490.0, "2026-12-30",
                  {"is_fresh": True, "price": 1500.0}, True)
assert r["entry"] == 1490.0 and r["stale_feeds"] == 1, r
r = resolve_entry("IN", 1490.0, "2026-12-30",
                  {"is_fresh": True, "price": 1500.0,
                   "market_time": "2026-12-30T04:00:00+00:00",
                   "age_seconds": float("nan")}, True)
assert r["entry"] == 1490.0 and r["stale_feeds"] == 1, r

# Valid paths unchanged.
r = resolve_entry("IN", 1490.0, "2026-12-30", None, False)
assert r["entry"] == 1490.0 and r["stale_feeds"] == 0, r
print("test_nonfinite_entry OK")
