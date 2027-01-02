"""Corrupt data-layer inputs fail closed (04:09 loop, 1 Jan 2027).
Non-dict EDGAR facts/rows and corrupt India statement dates/values crashed
the scan, inf/negative adjclose poisoned adjusted bars, and a bare-string
ticker list fetched one quote per character.
Run: .venv/bin/python tests/test_corrupt_data.py"""
import math, sys
sys.path.insert(0, ".")
import pandas as pd
from core import data

DF = pd.DataFrame({"Open": [10., 10], "High": [11, 11], "Low": [9, 9],
                   "Close": [10., 10], "Volume": [1, 1]})

def _facts(rows):
    return {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}}}}}

ROW = {"filed": "2025-01-01", "form": "10-K", "fp": "FY",
       "start": "2024-01-01", "end": "2024-12-31", "val": 100}

def test_normal_unchanged():
    out = data._adjust_ohlc(DF, [5, 10])
    assert list(out.Close) == [5.0, 10.0]
    f = data.fundamentals_as_of("X", "US", "2026-01-01", facts=_facts([ROW]))
    assert f["pit"] is True
    ind = data.india_fundamentals_as_of(
        "X", "2026-01-01",
        statements={"revenue": {"2025-03-31": 150, "2024-03-31": 100},
                    "net_income": {"2025-03-31": 15},
                    "equity": {"2025-03-31": 50}})
    assert ind["revenueGrowth"] == 0.5 and ind["returnOnEquity"] == 0.3

def test_corrupt_adjclose_never_poisons_bars():
    for adj in (["x", 10], [math.inf, 10], [-10, 10], [True, 10], 10, "ab"):
        out = data._adjust_ohlc(DF, adj)
        assert out.Close.notna().all() and (out.Close > 0).all(), adj
        assert math.isfinite(out.Close.iloc[-1])

def test_corrupt_edgar_fails_closed():
    for facts in ([], "x", _facts(["bad", None]),
                  _facts([dict(ROW, val="bad")]),
                  _facts([dict(ROW, val=math.inf)]),
                  _facts([dict(ROW, filed=123)])):
        f = data.fundamentals_as_of("X", "US", "2026-01-01", facts=facts)
        assert f["revenueGrowth"] is None and f["profitMargins"] is None

def test_corrupt_india_statements_fail_closed():
    for stmts in ([], "x",
                  {"revenue": {"bad": 100, "2025-03-31": "100"}},
                  {"revenue": {"2025-03-31": math.inf, "2024-03-31": 50}},
                  {"revenue": [1, 2]}):
        ind = data.india_fundamentals_as_of("X", "2026-01-01",
                                           statements=stmts)
        assert ind["revenueGrowth"] is None
    ind = data.india_fundamentals_as_of("X", "not-a-date", statements={})
    assert ind["returnOnEquity"] is None

def test_bare_string_tickers_and_corrupt_workers():
    assert data._ticker_list("ABC") == ["ABC"]
    assert data._ticker_list(None) == [] and data._ticker_list(5) == []
    assert data._workers(0, 10) == 1 and data._workers("x", 10) == 10
    assert data.fetch_many([], workers=0) == {}
    assert data.fundamentals_many([], workers="x") == {}

def test_corrupt_ticker_never_escapes_cache():
    # "../" ticker/range reached ohlcv/fundamentals/india_statements
    # cache filenames (read + write); non-str crashed on .replace.
    for bad in ("../x", "a/b", "a\\b", "", None, 5, b"X"):
        for fn in (data.ohlcv, data.fundamentals, data.india_statements,
                   data.edgar_facts):
            try:
                fn(bad)
            except ValueError:
                pass
            else:
                raise AssertionError((fn.__name__, bad))
    for bad_range in ("../../x", "1y/../x", "", None, 5):
        try:
            data.ohlcv("AAPL", range_=bad_range)
        except ValueError:
            pass
        else:
            raise AssertionError(bad_range)
    # legit symbols still pass the guard (no fetch: guard only)
    for ok in ("AAPL", "RELIANCE.NS", "^NSEI", "M&M.NS", "BRK-B"):
        assert data._check_ticker(ok) == ok

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print(name, "ok")
    print("test_corrupt_data OK")
