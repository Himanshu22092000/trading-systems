"""Market calendars: weekend + holiday checks for IN (NSE) and US (NYSE).
Holiday lists cover 2026/2027 only (see CALENDAR_YEARS); verify each January.
IN 2027: NSE circular NSE/CMTR/78111 (ref 173/2026, 22 Dec 2026), Capital
Market segment — weekday closures only; weekend holidays need no entry, and
29 Oct 2027 is closed for regular trading (Muhurat session only, time TBA).
US 2027: NYSE Group 2027/2028/2029 holiday calendar (22 Dec 2026).
Digest crons also do their own holiday check — this is the code-level one."""
import datetime

CALENDAR_YEARS = {2026, 2027}  # years the lists below are verified for

IN_HOLIDAYS = {  # NSE trading holidays (weekday closures)
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14",
    "2026-10-02", "2026-10-20", "2026-11-08", "2026-11-10", "2026-11-24",
    "2026-12-25",
    "2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14",
    "2027-04-15", "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29",
}
US_HOLIDAYS = {  # NYSE holidays
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}
US_EARLY_CLOSE = {"2026-11-27", "2026-12-24", "2027-11-26"}  # 13:00 ET
HOLIDAYS = {"IN": IN_HOLIDAYS, "US": US_HOLIDAYS}

def is_trading_day(market: str, day: datetime.date = None) -> bool:
    day = day or datetime.date.today()
    return day.weekday() < 5 and day.isoformat() not in HOLIDAYS[market]

def next_trading_day(market: str, day: datetime.date = None) -> datetime.date:
    day = (day or datetime.date.today()) + datetime.timedelta(days=1)
    while not is_trading_day(market, day):
        day += datetime.timedelta(days=1)
    return day

def market_status(market: str, day: datetime.date = None) -> dict:
    day = day or datetime.date.today()
    return {"market": market, "date": day.isoformat(),
            "calendar_known": day.year in CALENDAR_YEARS,
            "trading_day": is_trading_day(market, day),
            "early_close": day.isoformat() in US_EARLY_CLOSE if market == "US" else False,
            "next_trading_day": next_trading_day(market, day).isoformat()}

# --- intraday session check (for live-quote use) -------------------------
# IN: 09:15-15:30 Asia/Kolkata. US: 09:30-16:00 America/New_York
# (13:00 on early-close days). zoneinfo handles DST; never hardcode UTC-5.
SESSIONS = {"IN": ("Asia/Kolkata", datetime.time(9, 15), datetime.time(15, 30)),
            "US": ("America/New_York", datetime.time(9, 30), datetime.time(16, 0))}

def is_market_open(market: str, now: datetime.datetime = None) -> bool:
    from zoneinfo import ZoneInfo
    tz_name, opens, closes = SESSIONS[market]
    tz = ZoneInfo(tz_name)
    local = (now.astimezone(tz) if now and now.tzinfo
             else (now.replace(tzinfo=tz) if now
                   else datetime.datetime.now(tz)))
    if not is_trading_day(market, local.date()):
        return False
    if market == "US" and local.date().isoformat() in US_EARLY_CLOSE:
        closes = datetime.time(13, 0)
    return opens <= local.time() < closes
