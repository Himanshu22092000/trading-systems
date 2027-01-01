"""Fundamentals source parity (Gemini Phase A P1/P2).

US live adapter: EDGAR PIT facts (same source as backtest) override
Yahoo .info where EDGAR has a value; Yahoo keeps sector/shortName/
earningsTimestamp/trailingPE (EDGAR has none). Labelled fund_source.
India: no filing-date source, so live-vs-lagged-annual schema/score
diff is logged (data/fundamentals_schema_diff.jsonl, gitignored)
instead of silently diverging.
Earnings counterfactual: US EDGAR 10-Q/10-K filing dates from cache
only (no network in backtest); entry within 48h before a filing is
flagged so the live earnings-48h veto's historical effect can be
measured. Filing date proxies announcement date (usually same/next
day) — labelled approx, never claimed exact.
"""
import datetime, json, math, os

CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
LOG = os.path.join(os.path.dirname(__file__), "..", "data",
                   "fundamentals_schema_diff.jsonl")
FIELDS = ("returnOnEquity", "debtToEquity", "profitMargins",
          "revenueGrowth", "operatingCashflow", "freeCashflow",
          "trailingPE", "sector")

def _as_dict(v):
    return v if isinstance(v, dict) else {}

def us_edgar_live_adapter(ticker, yahoo_fund, as_of=None):
    """Merge EDGAR PIT (as of today) over Yahoo. Returns (fund, source).
    On any EDGAR failure returns Yahoo unchanged, labelled."""
    as_of = as_of or datetime.date.today().isoformat()
    try:
        from .data import fundamentals_as_of
        edgar = fundamentals_as_of(ticker, "US", as_of)
    except Exception as e:
        return dict(_as_dict(yahoo_fund)), f"yahoo_only:edgar_unavailable:{type(e).__name__}"
    if not isinstance(edgar, dict):
        return dict(_as_dict(yahoo_fund)), "yahoo_only:edgar_unavailable:BadPayload"
    fund = dict(_as_dict(yahoo_fund))
    overridden = []
    for k in FIELDS:
        if edgar.get(k) is not None:
            fund[k] = edgar[k]; overridden.append(k)
    fund["pit"] = True; fund["as_of"] = as_of
    return fund, "edgar_pit_over_yahoo:" + ",".join(overridden)

def schema_diff(ticker, market, live_fund, pit_fund):
    from .indicators import fundamental_score
    live_fund, pit_fund = _as_dict(live_fund), _as_dict(pit_fund)
    live_score, live_flags = fundamental_score(live_fund)
    pit_score, pit_flags = fundamental_score(pit_fund)
    return {"ticker": ticker, "market": market,
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "live_present": [k for k in FIELDS if live_fund.get(k) is not None],
            "pit_present": [k for k in FIELDS if pit_fund.get(k) is not None],
            "live_score": live_score, "pit_score": pit_score,
            "score_diff": round(live_score - pit_score, 1),
            "live_flags": live_flags, "pit_flags": pit_flags,
            "pit_label": pit_fund.get("pit")}

def log_schema_diff(ticker, market, live_fund, pit_fund, path=None):
    row = schema_diff(ticker, market, live_fund, pit_fund)
    try:
        with open(path or LOG, "a") as f:
            f.write(json.dumps(row) + "\n")
    except (OSError, TypeError, ValueError):
        pass
    return row

_filing_cache = {}
def edgar_filing_dates(ticker):
    """Sorted 10-Q/10-K filing dates from disk cache only; None if
    no cache (backtest never hits network for this)."""
    # "../" in a ticker escaped the cache dir (read side; data.edgar_facts
    # is the write side). Corrupt ticker = no cache, never a path.
    if not isinstance(ticker, str) or not ticker or "/" in ticker \
            or "\\" in ticker or ".." in ticker or "\x00" in ticker:
        return None
    if ticker in _filing_cache:
        return _filing_cache[ticker]
    path = os.path.join(CACHE, f"edgar_{ticker.replace('-', '_')}.json")
    dates = None
    if os.path.exists(path):
        try:
            payload = json.load(open(path))
            facts = _as_dict(_as_dict(payload).get("facts")).get("us-gaap", {})
            found = set()
            for concept in _as_dict(facts).values():
                units = _as_dict(_as_dict(concept).get("units"))
                for unit_rows in units.values():
                    if not isinstance(unit_rows, list):
                        continue
                    for r in unit_rows:
                        if not isinstance(r, dict):
                            continue
                        filed = r.get("filed")
                        if r.get("form") in ("10-Q", "10-K") and isinstance(filed, str):
                            try:
                                datetime.date.fromisoformat(filed[:10])
                            except ValueError:
                                continue
                            found.add(filed[:10])
            dates = sorted(found)
        except Exception:
            dates = None
    _filing_cache[ticker] = dates
    return dates

def entry_near_filing(ticker, entry_date, window_days=2):
    """True if a filing date falls in [entry, entry+window] (live veto
    is earnings within 48h ahead), False if dates known and none,
    None if no cached EDGAR data."""
    dates = edgar_filing_dates(ticker)
    if not isinstance(dates, list):
        return None
    if (isinstance(window_days, bool)
            or not isinstance(window_days, (int, float))
            or not math.isfinite(window_days) or window_days < 0):
        return None  # corrupt window: unknown, never "no filing near"
    try:
        start = datetime.date.fromisoformat(str(entry_date)[:10])
    except ValueError:
        return None
    try:
        end = start + datetime.timedelta(days=window_days)
    except OverflowError:
        return None  # absurd window / edge date: unknown, never crash
    for d in dates:
        try:
            filed = datetime.date.fromisoformat(str(d)[:10])
        except ValueError:
            continue
        if start <= filed <= end:
            return True
    return False
