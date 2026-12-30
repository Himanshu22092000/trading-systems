"""Near-real-time quotes from Yahoo's chart API (interval=1m).

Honesty contract: this is NOT a broker tick feed. Yahoo US quotes are
typically real-time; NSE quotes are often ~15 minutes delayed. Every
quote therefore carries its market timestamp and age, and callers must
label prices with that timestamp instead of calling them "real-time"
blindly. A quote is only used as a live entry when the market is open
AND the quote is fresh (<20 min old, which accommodates the NSE delay);
otherwise the daily close is used and labelled with its date.

No disk cache: quotes live in a 60-second in-memory cache only, so a
digest run never silently reuses a stale price. Sequential fetching
with pacing keeps us polite to Yahoo's free endpoint.
"""
import json, math, time, urllib.request, urllib.parse, datetime

FRESH_SECONDS = 20 * 60      # accommodates ~15min NSE delay + slack
CACHE_SECONDS = 60
PACE_SECONDS = 0.4
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
_cache = {}  # ticker -> (fetched_at_epoch, quote dict)

def _fetch_json(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def _valid_price(price):
    try:
        price = float(price)
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price > 0 else None

def _parse(ticker, payload, now_epoch):
    result = payload["chart"]["result"][0]
    meta = result["meta"]
    price = meta.get("regularMarketPrice")
    ts = meta.get("regularMarketTime")
    price = _valid_price(price)
    if price is None or ts is None:
        # fall back to last 1-minute bar
        stamps = result.get("timestamp") or []
        closes = (result.get("indicators", {}).get("quote", [{}])[0]
                  .get("close") or [])
        pairs = [(t, _valid_price(c)) for t, c in zip(stamps, closes)]
        pairs = [(t, c) for t, c in pairs if c is not None]
        if not pairs:
            raise ValueError(f"no quote data for {ticker}")
        ts, price = pairs[-1]
    age = max(0, int(now_epoch - ts))
    # A timestamp far in the future is a bad feed/clock, not a fresh quote:
    # clamping its age to 0 would silently label it real-time.
    plausible = ts - now_epoch <= 120
    return {
        "ticker": ticker,
        "price": float(price),
        "market_time": datetime.datetime.fromtimestamp(
            ts, datetime.timezone.utc).isoformat(),
        "market_epoch": int(ts),
        "age_seconds": age,
        "source": "yahoo_1m",
        "is_fresh": plausible and age < FRESH_SECONDS,
        "exchange_tz": meta.get("exchangeTimezoneName"),
    }

def live_quote(ticker, now=None, use_cache=True):
    """One quote: {price, market_time, age_seconds, source, is_fresh}.
    Raises on network/parse failure — callers fall back to daily close."""
    now_epoch = now.timestamp() if isinstance(now, datetime.datetime) \
        else (now if now is not None else time.time())
    if use_cache and ticker in _cache:
        fetched_at, quote = _cache[ticker]
        if now_epoch - fetched_at < CACHE_SECONDS:
            q = dict(quote)
            q["age_seconds"] = max(0, int(now_epoch - q["market_epoch"]))
            q["is_fresh"] = (q["market_epoch"] - now_epoch <= 120
                             and q["age_seconds"] < FRESH_SECONDS)
            return q
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(ticker, safe='^.-')}"
           "?range=1d&interval=1m")
    quote = _parse(ticker, _fetch_json(url), now_epoch)
    _cache[ticker] = (now_epoch, quote)
    return dict(quote)

def live_quotes(tickers, now=None, workers=10):
    """Batch quotes, bounded-concurrency (500-stock shortlists would take
    minutes sequentially). Failures map to None so one bad ticker never
    kills a scan."""
    from concurrent.futures import ThreadPoolExecutor
    def one(tk):
        try:
            return tk, live_quote(tk, now=now)
        except Exception:
            return tk, None
    tickers = list(tickers)
    if len(tickers) <= 2:
        return dict(one(tk) for tk in tickers)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return dict(ex.map(one, tickers))

def format_age(age_seconds):
    if age_seconds < 90:
        return f"{int(age_seconds)}s old"
    if age_seconds < 5400:
        return f"{int(age_seconds // 60)}m old"
    if age_seconds < 172800:
        return f"{age_seconds / 3600:.1f}h old"
    return f"{age_seconds / 86400:.1f}d old"

def resolve_entry(market, daily_price, daily_date, quote, market_open):
    """Decide the entry price + labelling for a signal.

    Live quote wins only when the market is open and the quote is fresh.
    Market open but quote stale/missing = one stale feed (confidence
    penalty): we expected live data and did not get it. Market closed =
    daily close is the correct price, no penalty, labelled by date."""
    if (market_open and quote and quote.get("is_fresh")
            and _valid_price(quote.get("price")) is not None
            and isinstance(quote.get("market_time"), str)
            and isinstance(quote.get("age_seconds"), (int, float))
            and math.isfinite(quote["age_seconds"])):
        return {
            "entry": round(float(quote["price"]), 2),
            "price_source": "yahoo_1m",
            "quote_time": quote["market_time"],
            "quote_age_seconds": quote["age_seconds"],
            "price_label": (f"yahoo_1m @{quote['market_time'][:16]}Z "
                            f"({format_age(quote['age_seconds'])})"),
            "stale_feeds": 0,
        }
    # Corrupt daily close fails closed: NaN/inf/zero/negative previously
    # became the entry price with stale_feeds=0 on a closed market, and
    # None/non-numeric crashed the scan. entry=None + stale penalty lets
    # downstream vetoes (invalid market data) bind instead.
    daily = _valid_price(daily_price)
    if daily is None:
        return {
            "entry": None,
            "price_source": "invalid_daily_close",
            "quote_time": str(daily_date),
            "quote_age_seconds": quote.get("age_seconds") if quote else None,
            "price_label": f"invalid price@{daily_date} close",
            "stale_feeds": 1,
        }
    return {
        "entry": round(daily, 2),
        "price_source": "daily_close",
        "quote_time": str(daily_date),
        "quote_age_seconds": quote.get("age_seconds") if quote else None,
        "price_label": f"price@{daily_date} close",
        "stale_feeds": 1 if market_open else 0,
    }
