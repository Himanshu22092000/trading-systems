"""Deterministic technicals + sub-scores. Point-in-time: uses only bars given."""
import pandas as pd, numpy as np

def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def rsi(close, n=14):
    d = close.diff(); up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100/(1 + up/dn.replace(0, np.nan))
def atr(df, n=14):
    tr = pd.concat([df.High-df.Low, (df.High-df.Close.shift()).abs(),
                    (df.Low-df.Close.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False).mean()

def technicals(df: pd.DataFrame) -> dict:
    c = df.Close
    macd = ema(c,12)-ema(c,26); sig = ema(macd,9)
    vol_z = (df.Volume.iloc[-1]-df.Volume.tail(20).mean())/ (df.Volume.tail(20).std() or 1)
    return {"price": float(c.iloc[-1]), "ema20": float(ema(c,20).iloc[-1]),
            "ema50": float(ema(c,50).iloc[-1]), "ema200": float(ema(c,200).iloc[-1]),
            "rsi": float(rsi(c).iloc[-1]), "macd_hist": float((macd-sig).iloc[-1]),
            "atr": float(atr(df).iloc[-1]), "volume_z": float(vol_z),
            "support": float(df.Low.tail(20).min()), "resistance": float(df.High.tail(60).max()),
            "adtv": float((df.Close*df.Volume).tail(20).mean())}

def technical_score(t: dict) -> float:
    s = 50
    if t["price"] > t["ema20"]: s += 10
    if t["ema20"] > t["ema50"]: s += 10
    if t["price"] > t["ema200"]: s += 10
    if 45 <= t["rsi"] <= 65: s += 10
    elif t["rsi"] > 75: s -= 10
    elif t["rsi"] < 30: s -= 5
    if t["macd_hist"] > 0: s += 10
    if t["volume_z"] > 1: s += 5
    return max(0, min(100, s))

def fundamental_score(f: dict) -> tuple:
    s, flags = 50, []
    roe, de, pm = f.get("returnOnEquity"), f.get("debtToEquity"), f.get("profitMargins")
    rg, pe, fcf = f.get("revenueGrowth"), f.get("trailingPE"), f.get("freeCashflow")
    if roe is not None: s += 15 if roe > 0.15 else (5 if roe > 0.08 else -10)
    if de is not None:
        if de > 200: flags.append("debt_equity_above_2"); s -= 15
        elif de < 50: s += 10
    if pm is not None: s += 10 if pm > 0.10 else (-10 if pm < 0 else 0)
    if rg is not None: s += 10 if rg > 0.10 else (-10 if rg < 0 else 0)
    if pe is not None and pe > 60: s -= 10
    if fcf is not None and fcf < 0: flags.append("negative_fcf"); s -= 10
    if rg is not None and rg < 0 and pm is not None and pm < 0:
        flags.append("declining_revenue_negative_margin")
    return max(0, min(100, s)), flags
