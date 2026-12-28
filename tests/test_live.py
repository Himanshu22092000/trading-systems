"""Live-quote tests, mocked HTTP — no network.
Run: .venv/bin/python tests/test_live.py"""
import sys, datetime
sys.path.insert(0, ".")
from zoneinfo import ZoneInfo
from core import live
from core.live import live_quote, resolve_entry, format_age
from core.calendar import is_market_open

NOW = datetime.datetime(2026, 12, 28, 9, 20, tzinfo=ZoneInfo("Asia/Kolkata"))
EPOCH = NOW.timestamp()

def payload(price, ts):
    return {"chart": {"result": [{
        "meta": {"regularMarketPrice": price, "regularMarketTime": ts,
                 "exchangeTimezoneName": "Asia/Kolkata"},
        "timestamp": [ts - 60, ts],
        "indicators": {"quote": [{"close": [price - 1, price]}]},
    }]}}

# fresh quote: 40s old, parsed from meta, labelled fresh
live._cache.clear()
live._fetch_json = lambda url, timeout=10: payload(1500.5, int(EPOCH - 40))
q = live_quote("RELIANCE.NS", now=NOW)
assert q["price"] == 1500.5 and q["age_seconds"] == 40 and q["is_fresh"], q
assert q["source"] == "yahoo_1m" and "2026-12-28" in q["market_time"], q

# 60s in-memory cache: second call must not refetch, age still advances
calls = []
live._fetch_json = lambda url, timeout=10: calls.append(url) or payload(1, int(EPOCH))
q2 = live_quote("RELIANCE.NS", now=NOW + datetime.timedelta(seconds=30))
assert calls == [] and q2["age_seconds"] == 70, (calls, q2)

# stale quote (Christmas: last trade 24 Dec) is never fresh
live._cache.clear()
live._fetch_json = lambda url, timeout=10: payload(
    1500.5, int(EPOCH - 4 * 86400))
q3 = live_quote("RELIANCE.NS", now=NOW)
assert not q3["is_fresh"] and q3["age_seconds"] == 4 * 86400, q3

# future-dated quote (bad feed/clock) is never fresh, despite age clamping
live._cache.clear()
live._fetch_json = lambda url, timeout=10: payload(1500.5, int(EPOCH + 3600))
q_future = live_quote("RELIANCE.NS", now=NOW)
assert not q_future["is_fresh"], q_future
assert resolve_entry("IN", 1490.0, "2026-12-24", q_future, True)["stale_feeds"] == 1

# non-positive / non-finite prices are bad data, never a fresh entry
for bad in (0, -1, float("inf"), float("nan")):
    live._cache.clear()
    live._fetch_json = lambda url, timeout=10, bad=bad: payload(bad, int(EPOCH))
    try:
        live_quote("BAD", now=NOW)
        raise AssertionError(f"bad price accepted: {bad}")
    except ValueError:
        pass
bad_q = dict(q, price=0)
assert resolve_entry("IN", 1490.0, "2026-12-24", bad_q, True)["stale_feeds"] == 1

# missing meta falls back to last 1m bar
live._cache.clear()
live._fetch_json = lambda url, timeout=10: {"chart": {"result": [{
    "meta": {}, "timestamp": [int(EPOCH - 120), int(EPOCH - 60)],
    "indicators": {"quote": [{"close": [10.0, 11.0]}]}}]}}
assert live_quote("X", now=NOW)["price"] == 11.0

# resolve_entry: open + fresh -> live entry, no penalty, timestamp label
r = resolve_entry("IN", 1490.0, "2026-12-24", q, market_open=True)
assert r["entry"] == 1500.5 and r["price_source"] == "yahoo_1m", r
assert r["stale_feeds"] == 0 and "yahoo_1m @" in r["price_label"], r

# open + stale/missing -> daily close, labelled, stale penalty applies
r = resolve_entry("IN", 1490.0, "2026-12-24", q3, market_open=True)
assert r["entry"] == 1490.0 and r["price_source"] == "daily_close", r
assert r["stale_feeds"] == 1 and r["price_label"] == "price@2026-12-24 close", r
assert resolve_entry("IN", 1490.0, "2026-12-24", None, True)["stale_feeds"] == 1

# closed market -> daily close is correct, NO penalty, date-labelled,
# even if a quote object exists
r = resolve_entry("IN", 1490.0, "2026-12-24", q, market_open=False)
assert r["entry"] == 1490.0 and r["stale_feeds"] == 0, r
assert r["price_label"] == "price@2026-12-24 close", r

# session calendar: open/holiday/early-close/DST-aware
ist, et = ZoneInfo("Asia/Kolkata"), ZoneInfo("America/New_York")
assert is_market_open("IN", datetime.datetime(2026, 12, 28, 9, 20, tzinfo=ist))
assert not is_market_open("IN", datetime.datetime(2026, 12, 25, 10, 0, tzinfo=ist))
assert not is_market_open("IN", datetime.datetime(2026, 12, 28, 9, 0, tzinfo=ist))
assert is_market_open("US", datetime.datetime(2026, 12, 28, 9, 35, tzinfo=et))
assert not is_market_open("US", datetime.datetime(2026, 12, 24, 14, 0, tzinfo=et))
assert format_age(40) == "40s old" and format_age(900) == "15m old"

print("test_live OK")
