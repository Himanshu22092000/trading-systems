"""Corrupt freshness inputs must fail closed, not hang or crash.

An unknown market made is_trading_day False for every day, so the
backwards search in freshness() looped until date overflow (a scan
hang). A string index / string or datetime `today` crashed outright.
"""
import datetime, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
from core.data import freshness

THU = datetime.date(2026, 12, 31)  # trading day IN + US

def frame(last):
    return pd.DataFrame({"Close": [100.0]}, index=[last])

# Clean inputs unchanged.
assert freshness(frame(pd.Timestamp(THU)), "IN", today=THU)["fresh"]
assert not freshness(frame(pd.Timestamp("2026-12-20")), "US", today=THU)["fresh"]

# String / datetime index and today normalise to their date.
assert freshness(frame("2026-12-31"), "IN", today="2026-12-31")["fresh"]
assert freshness(frame(datetime.datetime(2026, 12, 31, 15, 0)), "in",
                 today=datetime.datetime(2026, 12, 31, 16, 0))["fresh"]

# Unknown market / corrupt dates: stale, never a hang or crash.
for df, market, today in (
        (frame(pd.Timestamp(THU)), "XX", THU),
        (frame(pd.Timestamp(THU)), None, THU),
        (frame("junk"), "IN", THU),
        (frame(pd.Timestamp(THU)), "IN", "junk"),
        (frame(pd.Timestamp(THU)), "IN", 20261231),
        (frame(float("nan")), "IN", THU)):
    out = freshness(df, market, today=today)
    assert out["fresh"] is False and out["stale_feeds"] == 1, out

# Future-dated last bar: corrupt feed/clock, never fresh.
out = freshness(frame(pd.Timestamp("2027-01-05")), "IN", today=THU)
assert out["fresh"] is False and out["stale_feeds"] == 1, out
assert out["last_bar"] == "2027-01-05", out

print("ok")
