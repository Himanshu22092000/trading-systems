"""Free data layer: Yahoo chart API direct (yfinance times out on .NS), disk cache."""
import os, time, random, json, urllib.request
import pandas as pd

CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")
os.makedirs(CACHE, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}

def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def ohlcv(ticker: str, range_="1y", max_age_h=12) -> pd.DataFrame:
    path = os.path.join(CACHE, f"{ticker.replace('.','_')}.csv")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h*3600:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
           f"?range={range_}&interval=1d")
    res = _get(url)["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"Open": q["open"], "High": q["high"], "Low": q["low"],
                       "Close": q["close"], "Volume": q["volume"]},
                      index=pd.to_datetime(res["timestamp"], unit="s")).dropna()
    if df.empty: raise ValueError(f"no data for {ticker}")
    df.to_csv(path)
    time.sleep(1.0 + random.uniform(0, 0.5))
    return df

def fundamentals(ticker: str, max_age_h=24) -> dict:
    path = os.path.join(CACHE, f"{ticker.replace('.','_')}_info.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h*3600:
        return json.load(open(path))
    import yfinance as yf
    info = yf.Ticker(ticker).info or {}
    keep = {k: info.get(k) for k in
            ["trailingPE","forwardPE","returnOnEquity","debtToEquity","profitMargins",
             "revenueGrowth","earningsGrowth","operatingCashflow","freeCashflow",
             "marketCap","sector","shortName"]}
    json.dump(keep, open(path, "w"))
    time.sleep(1.0)
    return keep
