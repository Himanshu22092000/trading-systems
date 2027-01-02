"""Deterministic technicals + sub-scores. Point-in-time: uses only bars given."""
import pandas as pd, numpy as np

def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def rsi(close, n=14):
    d = close.diff(); up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    out = 100 - 100/(1 + up/dn.replace(0, np.nan))
    # dn==0: all-up series is RSI 100, flat series is neutral 50 (was NaN,
    # which silently neutralised technical_score/factors on strong trends)
    out = out.mask((dn == 0) & (up > 0), 100.0)
    return out.mask((dn == 0) & (up == 0), 50.0)
def volume_z(volume, n=20) -> float:
    """Volume z-score; 0.0 when undefined (single bar, constant or NaN
    volume). The old `(std or 1)` guard missed NaN std (NaN is truthy),
    leaking NaN into technical_score/factor_score; backtest already
    fillna(0.0)s this, so live now matches."""
    tail = volume.tail(n)
    std, mean, last = tail.std(), tail.mean(), volume.iloc[-1]
    if not (np.isfinite(std) and np.isfinite(mean) and np.isfinite(last)) or std == 0:
        return 0.0
    return float((last - mean) / std)

def atr(df, n=14):
    tr = pd.concat([df.High-df.Low, (df.High-df.Close.shift()).abs(),
                    (df.Low-df.Close.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False).mean()

def technicals(df: pd.DataFrame) -> dict:
    c = df.Close
    macd = ema(c,12)-ema(c,26); sig = ema(macd,9)
    vol_z = volume_z(df.Volume)
    return {"price": float(c.iloc[-1]), "ema20": float(ema(c,20).iloc[-1]),
            "ema50": float(ema(c,50).iloc[-1]), "ema200": float(ema(c,200).iloc[-1]),
            "rsi": float(rsi(c).iloc[-1]), "macd_hist": float((macd-sig).iloc[-1]),
            "atr": float(atr(df).iloc[-1]), "volume_z": float(vol_z),
            "support": float(df.Low.tail(20).min()), "resistance": float(df.High.tail(60).max()),
            "adtv": float((df.Close*df.Volume).tail(20).mean())}

def technical_score(t: dict) -> float:
    # Corrupt technicals fail closed at 0: inf price/MACD/volume_z earned
    # every bullish bonus (score 100), NaN price still scored 85 on the
    # remaining comparisons, and a missing key crashed with KeyError.
    # Engine only vetoes a non-finite score, so a finite fake score
    # passed straight into confidence.
    # Real numbers only: bool price=True scored 100, and a string price
    # passed float() then crashed the comparisons below.
    try:
        raw = [t[k] for k in ("price", "ema20", "ema50", "ema200",
                              "rsi", "macd_hist", "volume_z")]
    except (KeyError, TypeError):
        return 0.0
    if any(isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating))
           for v in raw):
        return 0.0
    price, ema20, ema50, ema200, rsi_v, macd_hist, vol_z = (float(v) for v in raw)
    if not all(np.isfinite([price, ema20, ema50, ema200, rsi_v, macd_hist, vol_z])) \
            or price <= 0:
        return 0.0
    s = 50
    if price > ema20: s += 10
    if ema20 > ema50: s += 10
    if price > ema200: s += 10
    if 45 <= rsi_v <= 65: s += 10
    elif rsi_v > 75: s -= 10
    elif rsi_v < 30: s -= 5
    if macd_hist > 0: s += 10
    if vol_z > 1: s += 5
    return max(0, min(100, s))

def fundamental_score(f: dict) -> tuple:
    if not isinstance(f, dict):
        # Present-but-corrupt container fails closed; {} (no data) stays 50.
        return 0, ["invalid_fundamentals"]
    s, flags = 50, []
    def fin(v):
        # Non-finite (NaN/inf from yfinance) is missing data, not a signal:
        # NaN ROE used to score -10 and inf ROE +15 vs 0 when absent.
        # Bool is corrupt too: returnOnEquity=True read as ROE 1.0 (+15).
        if isinstance(v, bool):
            return None
        try:
            return v if v is not None and np.isfinite(float(v)) else None
        except (TypeError, ValueError):
            return None
    roe, de, pm = fin(f.get("returnOnEquity")), fin(f.get("debtToEquity")), fin(f.get("profitMargins"))
    rg, pe, fcf = fin(f.get("revenueGrowth")), fin(f.get("trailingPE")), fin(f.get("freeCashflow"))
    _sector = f.get("sector")
    sector = _sector.lower() if isinstance(_sector, str) else ""
    is_fin = any(k in sector for k in ("financial", "bank"))
    if roe is not None: s += 15 if roe > 0.15 else (5 if roe > 0.08 else -10)
    if de is not None:
        if de < 0: flags.append("negative_equity"); s -= 15
        elif de > 200:
            # ARCHITECTURE.md: D/E > 2 applies to non-financials only
            if not is_fin:
                flags.append("debt_equity_above_2"); s -= 15
        elif de < 50: s += 10
    if pm is not None: s += 10 if pm > 0.10 else (-10 if pm < 0 else 0)
    if rg is not None: s += 10 if rg > 0.10 else (-10 if rg < 0 else 0)
    if pe is not None and pe > 60: s -= 10
    if fcf is not None and fcf < 0 and not is_fin:
        flags.append("negative_fcf"); s -= 10
    if rg is not None and rg < 0 and pm is not None and pm < 0:
        flags.append("declining_revenue_negative_margin")
    return max(0, min(100, s)), flags

def is_circuit_hit(df: pd.DataFrame) -> bool:
    """True if the latest bar hit an exchange price circuit (limit-up/down)."""
    if df is None or len(df) < 2:
        return False
    prev_c = float(df.Close.iloc[-2])
    last_c = float(df.Close.iloc[-1])
    hi, lo = float(df.High.iloc[-1]), float(df.Low.iloc[-1])
    # Corrupt bars fail closed (treated as circuit/untradeable): NaN close
    # made ret NaN, so both thresholds were False and the veto never bound.
    if not all(np.isfinite(v) for v in (prev_c, last_c, hi, lo)) \
            or prev_c <= 0 or last_c <= 0 or hi < lo:
        return True
    ret = abs(last_c / prev_c - 1)
    locked = hi == lo
    return ret >= 0.195 or (locked and ret >= 0.048)

def is_earnings_within_48h(fund: dict, now_ts: float = None) -> bool:
    """True if yfinance earningsTimestamp/Start is within 48h from now.

    A present-but-corrupt timestamp (NaN/inf/non-numeric) fails closed:
    abs(NaN - now) <= 48h is False, so corrupt data previously disabled
    the earnings veto entirely. Missing/None stays False (no data)."""
    if not fund:
        return False
    if not isinstance(fund, dict):
        return True  # corrupt container: keep the veto, do not crash
    import time
    if isinstance(now_ts, bool):
        now = float("nan")
    else:
        try:
            now = time.time() if now_ts is None else float(now_ts)
        except (TypeError, ValueError):
            now = float("nan")
    for key in ("earningsTimestamp", "earningsTimestampStart"):
        ts = fund.get(key)
        if ts is not None:
            if isinstance(ts, bool):
                return True
            try:
                ts = float(ts)
            except (TypeError, ValueError):
                return True
            if not np.isfinite(ts) or not np.isfinite(now):
                return True
            if abs(ts - now) <= 48 * 3600:
                return True
    return False
