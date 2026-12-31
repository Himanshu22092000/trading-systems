"""Corrupt calendar inputs must fail closed, not open or crash.

A datetime passed as `day` made isoformat() carry a time suffix, so
the holiday lookup missed and Christmas 2026 counted as a trading
day. An unknown market raised KeyError and a string day raised
AttributeError, either taking a scan down.
"""
import datetime, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.calendar import (is_trading_day, next_trading_day,
                           market_status, is_market_open)

HOLIDAY = datetime.date(2026, 12, 25)   # Friday, IN + US holiday
WEEKDAY = datetime.date(2026, 12, 31)   # Thursday, trading day

# Clean inputs unchanged.
assert is_trading_day("IN", WEEKDAY) and is_trading_day("US", WEEKDAY)
assert not is_trading_day("IN", HOLIDAY)
assert next_trading_day("IN", HOLIDAY) == datetime.date(2026, 12, 28)

# Datetime / ISO-string days normalise to their date.
assert not is_trading_day("IN", datetime.datetime(2026, 12, 25, 10, 0))
assert not is_trading_day("US", "2026-12-25")
assert is_trading_day("in", "2026-12-31")
assert next_trading_day("IN", datetime.datetime(2026, 12, 25, 10, 0)) \
    == datetime.date(2026, 12, 28)

# Unknown market / corrupt day: closed, never a crash or a hang.
for bad_market, bad_day in (("XX", WEEKDAY), (None, WEEKDAY),
                            ("IN", "junk"), ("IN", 20261231),
                            ("IN", float("nan"))):
    assert is_trading_day(bad_market, bad_day) is False
    try:
        next_trading_day(bad_market, bad_day)
        raise AssertionError("next_trading_day should raise, not hang")
    except ValueError:
        pass
    st = market_status(bad_market, bad_day)
    assert st["trading_day"] is False and st["next_trading_day"] is None

# market_status with a datetime reports the plain date.
st = market_status("US", datetime.datetime(2026, 12, 24, 10, 0))
assert st["date"] == "2026-12-24" and st["early_close"] is True, st

# is_market_open: unknown market / corrupt clock is closed.
assert is_market_open("XX") is False
assert is_market_open("IN", now="junk") is False
assert is_market_open("IN", now=datetime.datetime(2026, 12, 25, 10, 0)) is False

print("ok")
