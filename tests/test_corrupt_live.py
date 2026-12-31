"""Corrupt live-quote inputs must fail closed.

A bool price parsed as a fresh 1.0 entry, inf/string timestamps and
corrupt payload structure crashed the parse, format_age printed
"nand old", a non-dict quote crashed resolve_entry, and a bare-string
ticker list fetched one quote per character.
Run: .venv/bin/python tests/test_corrupt_live.py"""
import sys, math
sys.path.insert(0, ".")
from core import live
from core.live import _parse, format_age, live_quotes, resolve_entry

NOW = 1767000000

def payload(meta, **kw):
    result = {"meta": meta}
    result.update(kw)
    return {"chart": {"result": [result]}}

# bool price / bool or corrupt timestamp: never a fresh quote
for meta in ({"regularMarketPrice": True, "regularMarketTime": NOW},
             {"regularMarketPrice": 10, "regularMarketTime": True},
             {"regularMarketPrice": 10, "regularMarketTime": math.inf},
             {"regularMarketPrice": 10, "regularMarketTime": "soon"},
             {"regularMarketPrice": "10", "regularMarketTime": NOW}):
    try:
        _parse("X", payload(meta), NOW)
        raise AssertionError(f"corrupt meta accepted: {meta}")
    except ValueError:
        pass

# corrupt structure is ValueError (caller fallback), not a crash type
for bad in (None, "x", {}, {"chart": []}, {"chart": {"result": []}},
            {"chart": {"result": [None]}},
            payload({}, timestamp=[NOW], indicators="bad"),
            payload({}, timestamp="bad",
                    indicators={"quote": [{"close": [10.0]}]}),
            payload({}, timestamp=[True],
                    indicators={"quote": [{"close": [True]}]})):
    try:
        _parse("X", bad, NOW)
        raise AssertionError(f"corrupt payload accepted: {bad}")
    except ValueError:
        pass

# valid meta still parses; corrupt meta falls back to last valid bar
q = _parse("X", payload({"regularMarketPrice": 10.5,
                         "regularMarketTime": NOW - 30}), NOW)
assert q["price"] == 10.5 and q["is_fresh"] and q["age_seconds"] == 30, q
q = _parse("X", payload({"regularMarketPrice": True},
                        timestamp=[NOW - 60, "bad", NOW - 30],
                        indicators={"quote": [{"close": [9.0, 1.0, 11.0]}]}),
           NOW)
assert q["price"] == 11.0 and q["age_seconds"] == 30, q

# format_age: corrupt age is labelled unknown, never "nand old"
for bad in (math.nan, math.inf, "old", None, True, -5):
    assert format_age(bad) == "unknown age", bad
assert format_age(40) == "40s old"

# resolve_entry: non-dict quote / bool price+age fall back to daily
r = resolve_entry("IN", 100.0, "2026-12-31", "bad", True)
assert r["entry"] == 100.0 and r["stale_feeds"] == 1, r
r = resolve_entry("IN", 100.0, "2026-12-31",
                  {"is_fresh": True, "price": True,
                   "market_time": "2026-12-31T00:00", "age_seconds": True},
                  True)
assert r["entry"] == 100.0 and r["stale_feeds"] == 1, r

# bare string is one ticker (mocked fetch, no network); corrupt
# container / workers never crash
live._cache.clear()
live._fetch_json = lambda url, timeout=10: payload(
    {"regularMarketPrice": 42.0, "regularMarketTime": NOW})
out = live_quotes("RELIANCE.NS", now=NOW, workers="many")
assert list(out) == ["RELIANCE.NS"] and out["RELIANCE.NS"]["price"] == 42.0, out
assert live_quotes(None) == {} and live_quotes(123) == {}

print("test_corrupt_live OK")
