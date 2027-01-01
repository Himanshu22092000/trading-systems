"""Corrupt fundamentals-parity inputs must fail closed, never crash.

Non-dict live/PIT funds crashed schema_diff (.get), a non-dict Yahoo
fund crashed the EDGAR adapter, a non-string ticker crashed
edgar_filing_dates (.replace), corrupt cached filing dates crashed
entry_near_filing, and a string/NaN window crashed timedelta.
Unknown must stay None, never a false "no filing near".
"""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core.fundamentals_parity as fp

# Valid input still works.
d = fp.schema_diff("AAA.NS", "IN", {"returnOnEquity": 0.2}, {"pit": True})
assert d["live_present"] == ["returnOnEquity"] and d["pit_label"] is True, d
fp._filing_cache["TESTX"] = ["2026-01-02"]
assert fp.entry_near_filing("TESTX", "2026-01-01") is True
assert fp.entry_near_filing("TESTX", "2026-02-01") is False

# Non-dict funds: treated as empty, no crash.
for bad in ("junk", [1], 5, None):
    d = fp.schema_diff("X", "IN", bad, bad)
    assert d["live_present"] == [] and d["pit_present"] == [], d
    fund, src = fp.us_edgar_live_adapter("NOSUCHTICKERXYZ", bad)
    assert isinstance(fund, dict) and "yahoo" in src, (fund, src)

# Corrupt ticker / window / cached dates: unknown (None), never crash.
for bad_ticker in (123, None, "", ["AAPL"]):
    assert fp.edgar_filing_dates(bad_ticker) is None
    assert fp.entry_near_filing(bad_ticker, "2026-01-01") is None
for bad_window in ("2", math.nan, math.inf, -1, True, None):
    assert fp.entry_near_filing("TESTX", "2026-01-01",
                                 window_days=bad_window) is None
fp._filing_cache["TESTY"] = ["not-a-date", 5, None, "2026-01-03"]
assert fp.entry_near_filing("TESTY", "2026-01-01") is True
fp._filing_cache["TESTZ"] = "not-a-list"
assert fp.entry_near_filing("TESTZ", "2026-01-01") is None

# Corrupt cache payloads: only valid 10-Q/10-K ISO dates survive.
with tempfile.TemporaryDirectory() as tmp:
    old_cache = fp.CACHE
    fp.CACHE = tmp
    try:
        payloads = {
            "BAD1": {"facts": {"us-gaap": {"X": {"units": {"USD": [
                {"form": "10-Q", "filed": "2026-01-02"},
                {"form": "10-K", "filed": "garbage"},
                {"form": "8-K", "filed": "2026-01-04"},
                "junk", {"form": "10-Q", "filed": 20260105}]}}}}},
            "BAD2": ["not", "a", "dict"],
            "BAD3": {"facts": {"us-gaap": {"X": {"units": "junk"}}}},
        }
        for ticker, payload in payloads.items():
            with open(os.path.join(tmp, f"edgar_{ticker}.json"), "w") as f:
                json.dump(payload, f)
            fp._filing_cache.pop(ticker, None)
        assert fp.edgar_filing_dates("BAD1") == ["2026-01-02"]
        assert fp.edgar_filing_dates("BAD2") == []
        assert fp.edgar_filing_dates("BAD3") == []
    finally:
        fp.CACHE = old_cache

# Path-traversal tickers never escape the cache (read or write side),
# and absurd windows / edge dates are unknown, never OverflowError.
for bad_ticker in ("../../x", "a/b", "a\\b", "..", "A\x00B"):
    assert fp.edgar_filing_dates(bad_ticker) is None
    assert fp.entry_near_filing(bad_ticker, "2026-01-01") is None
    try:
        __import__("core.data", fromlist=["edgar_facts"]).edgar_facts(bad_ticker)
        raise AssertionError(f"edgar_facts accepted {bad_ticker!r}")
    except ValueError:
        pass
assert fp.entry_near_filing("TESTX", "2026-01-01", window_days=1e9) is None
assert fp.entry_near_filing("TESTX", "9999-12-31", window_days=2) is None
assert fp.entry_near_filing("TESTX", "2026-01-01", window_days=2) is True

print("ok")
