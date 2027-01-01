"""Calendar tests: 2027 lists vs official sources. Run: .venv/bin/python tests/test_calendar.py

IN 2027 weekday closures: NSE circular NSE/CMTR/78111 (22 Dec 2026).
US 2027 closures + early close: NYSE Group calendar (22 Dec 2026).
"""
import sys, datetime
sys.path.insert(0, ".")
from core.calendar import (IN_HOLIDAYS, US_HOLIDAYS, US_EARLY_CLOSE,
                           is_trading_day, next_trading_day, market_status)

D = datetime.date.fromisoformat

IN_2026 = {"2026-01-15", "2026-01-26", "2026-03-03", "2026-03-26",
           "2026-03-31", "2026-04-03", "2026-04-14", "2026-05-01",
           "2026-05-28", "2026-06-26", "2026-09-14", "2026-10-02",
           "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25"}
IN_2027 = {"2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26",
           "2027-04-14", "2027-04-15", "2027-04-19", "2027-05-17",
           "2027-06-16", "2027-10-29"}
US_2027 = {"2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26",
           "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
           "2027-11-25", "2027-12-24"}

assert {d for d in IN_HOLIDAYS if d.startswith("2026")} == IN_2026
assert {d for d in IN_HOLIDAYS if d.startswith("2027")} == IN_2027
# every listed holiday is a weekday closure (weekend/Muhurat need no entry)
assert all(D(d).weekday() < 5 for d in IN_HOLIDAYS | US_HOLIDAYS)
for d in IN_2026:
    assert not is_trading_day("IN", D(d)), d
assert {d for d in US_HOLIDAYS if d.startswith("2027")} == US_2027
assert {d for d in US_EARLY_CLOSE if d.startswith("2027")} == {"2027-11-26"}
for d in IN_2027:
    assert not is_trading_day("IN", D(d)), d
for d in US_2027:
    assert not is_trading_day("US", D(d)), d
# NSE trades on New Year's Day 2027 (not in the circular); NYSE does not
assert is_trading_day("IN", D("2027-01-01"))
assert not is_trading_day("US", D("2027-01-01"))
# Diwali Fri 29 Oct 2027 -> next regular session Mon 1 Nov
assert next_trading_day("IN", D("2027-10-28")) == D("2027-11-01")
# coverage flag: verified years only, never silently claim 2028
assert market_status("IN", D("2027-06-16"))["calendar_known"]
assert not market_status("IN", D("2028-01-03"))["calendar_known"]
assert market_status("US", D("2027-11-26"))["early_close"]

print("test_calendar OK")
