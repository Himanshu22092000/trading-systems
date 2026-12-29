"""Universe + two-stage screener tests, mocked data — no network.
Run: .venv/bin/python tests/test_universe.py"""
import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from india.universe import UNIVERSE as IN_U, CORE as IN_C
from us.universe import UNIVERSE as US_U, CORE as US_C

assert len(IN_U) == 1000 and len(set(IN_U)) == 1000, len(IN_U)
assert all(t.endswith(".NS") for t in IN_U)
assert len(US_U) == 503 and len(set(US_U)) == 503, len(US_U)
assert "BRK-B" in US_U and "BF-B" in US_U
assert all(c in IN_U for c in IN_C) and all(c in US_U for c in US_C)
assert len(IN_C) == len(US_C) == 20

# two-stage scan on synthetic frames: shortlist gets fundamentals,
# illiquid names never do, dead tickers become error rows
import core.screener as scr
def frame(price, vol, drift=0.001):
    idx = pd.bdate_range("2025-01-01", periods=260)
    close = price * (1 + drift) ** np.arange(260)
    return pd.DataFrame({"Open": close, "High": close * 1.01,
                         "Low": close * 0.99, "Close": close,
                         "Volume": [vol] * 260}, index=idx)
tickers = [f"T{i}" for i in range(30)] + ["ILLIQ", "DEAD"]
frames = {t: frame(100 + i, 1_000_000, 0.0005 + i * 0.0001)
          for i, t in enumerate(tickers[:30])}
frames["ILLIQ"] = frame(50, 100)          # ADTV far below US floor
frames["DEAD"] = ValueError("no data")
fund_calls = []
scr.fetch_many = lambda u, workers=10: frames
def fake_funds(ts, workers=5):
    fund_calls.extend(ts)
    return {t: {"returnOnEquity": 0.2, "debtToEquity": 30,
                "profitMargins": 0.15, "revenueGrowth": 0.12,
                "trailingPE": 20, "freeCashflow": 1e9,
                "sector": "Tech", "shortName": t} for t in ts}
scr.fundamentals_many = fake_funds
stats = {}
out = scr.scan(tickers, "US", shortlist_n=10, stats=stats)
short = [r for r in out if r.get("stage") == "shortlist"]
light = [r for r in out if r.get("stage") == "screened_out"]
errs = [r for r in out if "error" in r]
assert len(short) == 10 and len(errs) == 1 and errs[0]["ticker"] == "DEAD", stats
assert "ILLIQ" not in fund_calls and len(fund_calls) == 10, fund_calls
assert all("confidence" in r and "price_label" in r for r in short)
assert all("composite_rank" in r for r in short)
assert stats["universe"] == 32 and stats["eligible"] == 30, stats
print("test_universe OK", stats)
