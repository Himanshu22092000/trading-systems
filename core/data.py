"""Free data layer: Yahoo chart API direct (yfinance times out on .NS), disk cache."""
import os, time, random, json, urllib.request, urllib.parse
import pandas as pd

CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
os.makedirs(CACHE, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}

def _finite_num(v):
    """Real finite number or None; bool/str/NaN/inf are corrupt, never money."""
    import math
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None

def _check_ticker(ticker):
    """A corrupt ticker must never reach a cache path: "../" escaped the
    cache dir (read AND write) in ohlcv/fundamentals/india_statements,
    as already fixed for edgar_facts. Non-str crashed on .replace."""
    if not isinstance(ticker, str) or not ticker or "/" in ticker \
            or "\\" in ticker or ".." in ticker or "\x00" in ticker:
        raise ValueError(f"corrupt ticker: {ticker!r}")
    return ticker

def _ticker_list(tickers):
    if isinstance(tickers, str):
        return [tickers] if tickers else []
    try:
        return list(tickers)
    except TypeError:
        return []

def _workers(workers, default):
    n = _finite_num(workers)
    return max(1, int(n)) if n is not None else default

def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def _adjust_ohlc(df: pd.DataFrame, adjclose) -> pd.DataFrame:
    """Dividend/split-adjust OHLC by adjclose/close (Yahoo adjclose).
    Latest bar ratio is 1.0, so live prices are unchanged; historical
    returns then include dividends instead of silently dropping them
    (fix 25 Dec 2026: unadjusted closes understated total return,
    esp. high-yield IN/US names). Pure function, unit-tested."""
    try:
        if adjclose is None or isinstance(adjclose, (str, bytes)) \
                or len(adjclose) != len(df):
            return df
    except TypeError:
        return df
    _raw = list(adjclose)
    adj = pd.to_numeric(pd.Series(
        [None if isinstance(v, bool) else v for v in _raw], index=df.index),
        errors="coerce")
    close = pd.to_numeric(df.Close, errors="coerce")
    import numpy as _np
    valid = _np.isfinite(adj) & (adj > 0) & _np.isfinite(close) & (close > 0)
    ratio = (adj / close).where(valid)
    if ratio.isna().all():
        return df
    out = df.copy()
    for col in ("Open", "High", "Low", "Close"):
        out[col] = out[col] * ratio
    out["AdjClose"] = adj
    return out.dropna(subset=["Open", "High", "Low", "Close"])

def ohlcv(ticker: str, range_="1y", max_age_h=12, pace=True) -> pd.DataFrame:
    # Cache is range-aware: a cached 1y file must never silently serve a
    # 5y backtest request (bug found 25 Dec 2026). "_adj" suffix versions
    # the cache for dividend-adjusted OHLC; pre-fix unadjusted files are
    # orphaned, never silently reused.
    _check_ticker(ticker)
    # range_ also reaches the cache filename: "../../x" escaped too.
    if not isinstance(range_, str) or not range_.isalnum():
        raise ValueError(f"corrupt range: {range_!r}")
    if _finite_num(max_age_h) is None:
        max_age_h = 12
    suffix = "_adj" if range_ == "1y" else f"_{range_}_adj"
    path = os.path.join(CACHE, f"{ticker.replace('.','_')}{suffix}.csv")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h*3600:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    # quote(): NSE symbols like M&M.NS / ARE&M.NS break unquoted URLs
    base = ("https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{urllib.parse.quote(ticker, safe='^.-')}")
    yrs = int(range_[:-1]) if range_.endswith("y") and range_[:-1].isdigit() else 0
    if yrs > 10:
        # Yahoo caps range at 10y for daily bars (range=max silently
        # returns MONTHLY bars — verified 25 Dec 2026); period1/period2
        # gives true daily history beyond 10y.
        import datetime as _dt
        p2 = int(_dt.datetime.now(_dt.timezone.utc).timestamp())
        p1 = p2 - int(yrs * 365.25 * 86400)
        url = f"{base}?period1={p1}&period2={p2}&interval=1d"
    else:
        url = f"{base}?range={range_}&interval=1d"
    res = _get(url)["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"Open": q["open"], "High": q["high"], "Low": q["low"],
                       "Close": q["close"], "Volume": q["volume"]},
                      index=pd.to_datetime(res["timestamp"], unit="s"))
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    df = _adjust_ohlc(df, adj).dropna(subset=["Open", "High", "Low", "Close"])
    if df.empty: raise ValueError(f"no data for {ticker}")
    df.to_csv(path)
    if pace:
        time.sleep(1.0 + random.uniform(0, 0.5))
    return df

def fundamentals(ticker: str, max_age_h=24, pace=True) -> dict:
    _check_ticker(ticker)
    if _finite_num(max_age_h) is None:
        max_age_h = 24
    path = os.path.join(CACHE, f"{ticker.replace('.','_')}_info.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h*3600:
        return json.load(open(path))
    import yfinance as yf
    info = yf.Ticker(ticker).info or {}
    keep = {k: info.get(k) for k in
            ["trailingPE","forwardPE","returnOnEquity","debtToEquity","profitMargins",
             "revenueGrowth","earningsGrowth","operatingCashflow","freeCashflow",
             "marketCap","sector","shortName",
             "earningsTimestamp","earningsTimestampStart","earningsTimestampEnd"]}
    json.dump(keep, open(path, "w"))
    if pace:
        time.sleep(1.0)
    return keep


# ---- parallel batch fetch (500-stock universes, 25 Dec 2026) -------------
# Sequential 1-1.5s pacing made 500 tickers a 10+ minute cold scan.
# Bounded concurrency is the pacing instead: 10 workers measured
# ~60 tickers / 5.7s cold (25 Dec), so ~500 in under a minute, while
# staying polite to Yahoo's free endpoint. Failures map to the
# exception string so dead tickers never kill a scan.
def fetch_many(tickers, range_="1y", workers=10, max_age_h=12) -> dict:
    """{ticker: DataFrame or Exception} for daily bars."""
    from concurrent.futures import ThreadPoolExecutor
    def one(tk):
        try:
            return tk, ohlcv(tk, range_=range_, max_age_h=max_age_h, pace=False)
        except Exception as e:
            return tk, e
    with ThreadPoolExecutor(max_workers=_workers(workers, 10)) as ex:
        return dict(ex.map(one, _ticker_list(tickers)))

def fundamentals_many(tickers, workers=5, max_age_h=24) -> dict:
    """{ticker: dict or Exception}; only ever call for a shortlist."""
    from concurrent.futures import ThreadPoolExecutor
    def one(tk):
        try:
            return tk, fundamentals(tk, max_age_h=max_age_h, pace=False)
        except Exception as e:
            return tk, e
    with ThreadPoolExecutor(max_workers=_workers(workers, 5)) as ex:
        return dict(ex.map(one, _ticker_list(tickers)))


# ---- point-in-time fundamentals (SEC EDGAR, free, no key) ------------------
# EDGAR companyfacts gives every XBRL fact with its filing date, so a
# backtest at date T can use only facts filed <= T. This fixes the known
# "fixed fundamental score 70" backtest limitation for US names.
EDGAR_UA = {"User-Agent": "trading-systems research hjadoun9@gmail.com",
            "Accept-Encoding": "gzip"}
_TICKER_CIK = None

def _edgar_get(url):
    import gzip
    req = urllib.request.Request(url, headers=EDGAR_UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw)

def cik_for(ticker: str):
    global _TICKER_CIK
    path = os.path.join(CACHE, "edgar_tickers.json")
    if _TICKER_CIK is None:
        if os.path.exists(path) and time.time()-os.path.getmtime(path) < 7*86400:
            _TICKER_CIK = json.load(open(path))
        else:
            raw = _edgar_get("https://www.sec.gov/files/company_tickers.json")
            _TICKER_CIK = {v["ticker"]: v["cik_str"] for v in raw.values()}
            json.dump(_TICKER_CIK, open(path, "w"))
    return _TICKER_CIK.get(ticker.upper().replace("-", ".")) or \
        _TICKER_CIK.get(ticker.upper())

def edgar_facts(ticker: str, max_age_h=24*7) -> dict:
    """Raw companyfacts JSON, disk-cached a week (filings are quarterly)."""
    _check_ticker(ticker)  # "../" escaped the cache dir on WRITE too
    path = os.path.join(CACHE, f"edgar_{ticker.replace('-','_')}.json")
    if os.path.exists(path) and time.time()-os.path.getmtime(path) < max_age_h*3600:
        return json.load(open(path))
    cik = cik_for(ticker)
    if not cik:
        raise ValueError(f"no CIK for {ticker}")
    data = _edgar_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    json.dump(data, open(path, "w")); time.sleep(0.5)  # EDGAR fair-use
    return data

def _pit_rows(facts, concept, as_of):
    if not isinstance(facts, dict) or not isinstance(as_of, str):
        return []
    node = facts.get("facts")
    node = node.get("us-gaap") if isinstance(node, dict) else None
    node = node.get(concept) if isinstance(node, dict) else None
    units = node.get("units") if isinstance(node, dict) else None
    if not isinstance(units, dict):
        return []
    out = []
    for rows in units.values():
        if not isinstance(rows, (list, tuple)):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            filed, val = r.get("filed"), _finite_num(r.get("val"))
            if val is None or not isinstance(filed, str) or filed > as_of \
                    or r.get("form") not in ("10-K", "10-Q"):
                continue
            if r.get("end") is not None and not isinstance(r.get("end"), str):
                continue
            out.append({**r, "val": val})
    return out

def _row_days(r):
    """Duration in days for flow XBRL rows, or None for instant/partial dicts."""
    s, e = r.get("start"), r.get("end")
    if not s or not e:
        return None
    try:
        import datetime as _dt
        return (_dt.date.fromisoformat(e) - _dt.date.fromisoformat(s)).days
    except Exception:
        return None

def _pit_value_row(facts, concept, as_of):
    """Latest (val, end) filed on/before as_of. Annual (10-K, FY) full-year
    rows (>=300d when start/end present) preferred so a 90d stub or
    quarter never replaces an annual numerator/denominator."""
    rows = _pit_rows(facts, concept, as_of)
    annual = [r for r in rows if r.get("fp") == "FY"]
    if annual:
        full_yr = [r for r in annual if (_row_days(r) or 365) >= 300]
        pool = full_yr or annual
    else:
        pool = rows
    if not pool:
        return None, None
    best = max(pool, key=lambda r: (r.get("end", ""), r["filed"]))
    return best["val"], best.get("end")

def _pit_value(facts, concept, as_of):
    val, _ = _pit_value_row(facts, concept, as_of)
    return val

def _pit_latest(facts, concepts, as_of):
    """Pick the freshest (val, end) across synonym XBRL tags so companies
    that migrated tags (e.g. MA: NetIncomeLoss->ProfitLoss, UNH/PG:
    StockholdersEquity->...IncludingNoncontrollingInterest) never serve
    decade-stale figures."""
    best = None
    for concept in concepts:
        rows = _pit_rows(facts, concept, as_of)
        annual = [r for r in rows if r.get("fp") == "FY"]
        pool = ([r for r in annual if (_row_days(r) or 365) >= 300] or annual) \
            if annual else rows
        if not pool:
            continue
        r = max(pool, key=lambda x: (x.get("end", ""), x.get("filed", "")))
        key = (r.get("end", ""), r.get("filed", ""))
        if best is None or key > best[0]:
            best = (key, r["val"], r.get("end"))
    return (best[1], best[2]) if best else (None, None)

def _same_period(end_a, end_b, max_days=60):
    if not end_a or not end_b:
        return True
    try:
        import datetime as _dt
        return abs((_dt.date.fromisoformat(end_a)
                    - _dt.date.fromisoformat(end_b)).days) <= max_days
    except Exception:
        return False

def _pit_growth(facts, as_of):
    """YoY growth of latest annual revenue filed <= as_of (restatements win)."""
    by_end = {}
    for concept in ("RevenueFromContractWithCustomerExcludingAssessedTax",
                    "Revenues", "SalesRevenueNet"):
        rows = [r for r in _pit_rows(facts, concept, as_of)
                if r.get("fp") == "FY" and (_row_days(r) or 365) >= 300]
        for r in sorted(rows, key=lambda x: x.get("filed", "")):
            end = r.get("end")
            if end:
                prev = by_end.get(end)
                if prev is None or r.get("filed", "") >= prev[0]:
                    by_end[end] = (r.get("filed", ""), r["val"])
    ends = sorted(by_end)
    if len(ends) >= 2 and by_end[ends[-2]][1]:
        return by_end[ends[-1]][1] / by_end[ends[-2]][1] - 1
    return None

def fundamentals_as_of(ticker: str, market: str, as_of: str, facts=None) -> dict:
    """Point-in-time fundamentals. US: EDGAR filing-date fenced with
    cross-tag freshness + same-fiscal-period alignment.
    India: no free filing-date API found — returns latest with an explicit
    pit=False marker; backtests must treat India F-score as approximate
    (TODO: NSE/BSE announcement-date archive built from day 1)."""
    if market != "US":
        f = fundamentals(ticker)
        f = dict(f) if isinstance(f, dict) else {}
        f["pit"] = False; f["as_of"] = as_of
        return f
    if facts is None:
        facts = edgar_facts(ticker)
    rev, rev_end = _pit_latest(facts, (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues", "SalesRevenueNet"), as_of)
    net, net_end = _pit_latest(facts, (
        "NetIncomeLoss", "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic"), as_of)
    equity, eq_end = _pit_latest(facts, (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
        as_of)
    liab, liab_end = _pit_latest(facts, ("Liabilities",), as_of)
    # Use financial debt tags (not total Liabilities) aligned to equity's period
    lt_debt, lt_end = _pit_latest(facts, (
        "LongTermDebtNoncurrent", "LongTermDebt"), as_of)
    st_debt, st_end = _pit_latest(facts, (
        "DebtCurrent", "LongTermDebtCurrent", "ShortTermBorrowings"), as_of)
    # Guard against mixing debt components from different fiscal years
    debt_parts = []
    if lt_debt is not None and _same_period(lt_end, eq_end):
        debt_parts.append(lt_debt)
    if st_debt is not None and _same_period(st_end, eq_end):
        debt_parts.append(st_debt)
    total_debt = sum(debt_parts) if debt_parts else None
    if equity is not None and equity <= 0:
        de_pct = -1.0  # triggers negative_equity flag instead of false low-debt bonus
    elif total_debt is not None and equity:
        de_pct = total_debt / equity * 100
    else:
        de_pct = None
    ocf, ocf_end = _pit_latest(facts, (
        "NetCashProvidedByUsedInOperatingActivities",), as_of)
    capex, cap_end = _pit_latest(facts, (
        "PaymentsToAcquirePropertyPlantAndEquipment",), as_of)
    fcf = (ocf - capex) if (ocf is not None and capex is not None
                            and _same_period(ocf_end, cap_end)) else ocf
    # Detect banks/depository institutions where deposits/loans distort D/E & OCF
    _node = facts.get("facts") if isinstance(facts, dict) else None
    gaap = _node.get("us-gaap") if isinstance(_node, dict) else None
    gaap = gaap if isinstance(gaap, dict) else {}
    is_fin = any(k in gaap for k in (
        "Deposits", "InterestAndDividendIncomeOperating",
        "LoansAndLeasesReceivableNetReportedAmount"))
    return {
        "pit": True, "as_of": as_of,
        "returnOnEquity": (net / equity) if (net is not None and equity
                           and equity > 0 and _same_period(net_end, eq_end)) else None,
        "debtToEquity": de_pct,
        "totalLiabilitiesToEquity": (liab / equity * 100) if (liab is not None and equity
                                     and equity > 0 and _same_period(liab_end, eq_end)) else None,
        "profitMargins": (net / rev) if (net is not None and rev
                          and _same_period(net_end, rev_end)) else None,
        "operatingCashflow": ocf,
        "freeCashflow": fcf,
        "revenueGrowth": _pit_growth(facts, as_of),
        "trailingPE": None,  # need price/PIT shares
        "sector": "Financial Services" if is_fin else None,
        "shortName": facts.get("entityName") if isinstance(facts, dict) else None,
    }


# ---- India lagged-annual fundamentals (approx PIT, 25 Dec 2026) ---------
# No free Indian filing-date API exists. Yahoo annual statements give
# ~5 fiscal years; using a statement only 60 days after period-end
# (SEBI annual results deadline ~60d) approximates point-in-time and is
# strictly better than today's .info in history or a neutral proxy —
# but values may be restated and coverage is only ~5y, so it stays
# labelled pit="lagged_annual_approx", never claimed as true PIT.
def india_statements(ticker: str, max_age_h=24*7) -> dict:
    """{concept: {period_end_iso: value}} from Yahoo annual statements,
    disk-cached a week."""
    _check_ticker(ticker)
    if _finite_num(max_age_h) is None:
        max_age_h = 24 * 7
    path = os.path.join(CACHE, f"in_stmt_{ticker.replace('.','_')}.json")
    if os.path.exists(path) and time.time()-os.path.getmtime(path) < max_age_h*3600:
        return json.load(open(path))
    import yfinance as yf
    t = yf.Ticker(ticker)
    wanted = {"Total Revenue": "revenue", "Net Income": "net_income",
              "Stockholders Equity": "equity", "Total Debt": "total_debt",
              "Free Cash Flow": "free_cashflow",
              "Operating Cash Flow": "operating_cashflow"}
    out = {}
    for attr in ("income_stmt", "balance_sheet", "cashflow"):
        try:
            df = getattr(t, attr)
        except Exception:
            continue
        for row, key in wanted.items():
            if row in df.index and key not in out:
                out[key] = {str(c.date()): (None if v != v else float(v))
                            for c, v in df.loc[row].items()}
    json.dump(out, open(path, "w"))
    return out

def india_fundamentals_as_of(ticker: str, as_of: str, lag_days=60,
                             statements=None) -> dict:
    """Latest annual statement with period_end + lag_days <= as_of.
    Returns {}-valued dict (score will be neutral-ish) if none yet."""
    import datetime as _dt
    if statements is None:
        statements = india_statements(ticker)
    if not isinstance(statements, dict):
        statements = {}
    lag = _finite_num(lag_days)
    try:
        cutoff = _dt.date.fromisoformat(as_of) - _dt.timedelta(
            days=int(lag) if lag is not None and lag >= 0 else 60)
    except (TypeError, ValueError):
        cutoff = None
    def _rows(key):
        node = statements.get(key)
        if cutoff is None or not isinstance(node, dict):
            return []
        out = []
        for d, v in node.items():
            val = _finite_num(v)
            if val is None or not isinstance(d, str):
                continue
            try:
                day = _dt.date.fromisoformat(d)
            except ValueError:
                continue
            if day <= cutoff:
                out.append((d, val))
        return sorted(out)
    def latest(key):
        rows = _rows(key)
        return rows[-1][1] if rows else None
    def series(key):
        return _rows(key)
    rev, net = latest("revenue"), latest("net_income")
    eq, debt = latest("equity"), latest("total_debt")
    revs = series("revenue")
    growth = (revs[-1][1]/revs[-2][1]-1
              if len(revs) >= 2 and revs[-2][1] else None)
    return {"pit": "lagged_annual_approx", "as_of": as_of,
            "returnOnEquity": (net/eq) if net is not None and eq else None,
            "debtToEquity": (debt/eq*100) if debt is not None and eq else None,
            "profitMargins": (net/rev) if net is not None and rev else None,
            "revenueGrowth": growth, "trailingPE": None,
            "operatingCashflow": latest("operating_cashflow"),
            "freeCashflow": latest("free_cashflow"),
            "sector": None, "shortName": ticker}

# ---- freshness guards + validator (AI-Trader / Freqtrade warmup lessons) ---
def validate_ohlcv(df, min_bars=200):
    """Returns list of problems. NaN/non-finite/non-positive prices,
    corrupt volume, impossible splits (>40% overnight), insufficient
    warmup. Corrupt bars must fail closed: inf High, -inf Low, zero
    Open and negative/NaN volume previously passed clean, and an
    all-inf Close series made pct_change NaN so no check bound."""
    import numpy as np
    problems = []
    # Corrupt min_bars (NaN comparisons are False, so warmup never
    # bound) or a non-DataFrame (crashed on .columns) fail closed.
    if isinstance(min_bars, bool) or _finite_num(min_bars) is None \
            or float(min_bars) < 0 or float(min_bars) != int(float(min_bars)):
        return ["invalid_min_bars"]
    min_bars = int(float(min_bars))
    if df is not None and not isinstance(df, pd.DataFrame):
        return ["invalid_frame"]
    if df is None or len(df) < min_bars:
        problems.append(f"warmup_bars:{0 if df is None else len(df)}<{min_bars}")
    if df is not None and len(df):
        cols = ["Open", "High", "Low", "Close"]
        missing = [c for c in cols if c not in df.columns]
        if missing:
            problems.append("missing_columns:" + ",".join(missing))
            return problems
        prices = df[cols].apply(pd.to_numeric, errors="coerce")
        if prices.isna().any().any():
            problems.append("nan_prices")
        if np.isinf(prices.to_numpy(dtype=float)).any():
            problems.append("non_finite_prices")
        if (prices <= 0).any().any():
            problems.append("non_positive_prices")
        if (prices["Close"] <= 0).any():
            problems.append("non_positive_close")
        if "Volume" in df.columns:
            vol = pd.to_numeric(df["Volume"], errors="coerce")
            if vol.isna().any() or np.isinf(vol.to_numpy(dtype=float)).any() \
                    or (vol < 0).any():
                problems.append("invalid_volume")
        jumps = prices["Close"].pct_change(fill_method=None).abs()
        if (jumps > 0.40).any():
            problems.append("possible_unadjusted_split")
        if (prices["High"] < prices["Low"]).any():
            problems.append("high_below_low")
    return problems

def freshness(df, market, today=None):
    """Stale-data guard: last bar must be the most recent trading day
    (or today intraday). Stale feeds cost confidence, never silently pass."""
    import datetime as _dt
    from .calendar import HOLIDAYS, _normalise_market, is_trading_day
    if df is None or not len(df):
        return {"fresh": False, "stale_feeds": 1, "last_bar": None}
    def _day(value):
        # date for date/datetime/Timestamp/ISO-string, else None.
        # (calendar._normalise_day maps None to today — right for an
        # omitted `today`, wrong for a corrupt last-bar index.)
        if isinstance(value, _dt.datetime):
            return value.date()
        if isinstance(value, _dt.date):
            return value
        if isinstance(value, str):
            try:
                return _dt.date.fromisoformat(value.strip()[:10])
            except ValueError:
                return None
        return None
    last = _day(df.index[-1])
    today = _dt.date.today() if today is None else _day(today)
    # Unknown market / corrupt date fails closed as stale: the old
    # backwards search looped to date overflow (is_trading_day is
    # False for every day of an unknown market), and a string index
    # or datetime `today` crashed the scan.
    # A future-dated last bar is corrupt feed/clock, not fresh: it
    # previously passed with stale_feeds=0 (same class as the
    # future-quote fix in core/live.py).
    if last is None or today is None or last > today \
            or _normalise_market(market) not in HOLIDAYS:
        return {"fresh": False, "stale_feeds": 1,
                "last_bar": str(last) if last else None}
    d = today
    while not is_trading_day(market, d):
        d -= _dt.timedelta(days=1)
    expected = d
    stale = last < expected - _dt.timedelta(days=1)
    return {"fresh": not stale, "stale_feeds": 1 if stale else 0,
            "last_bar": str(last), "expected": str(expected)}
