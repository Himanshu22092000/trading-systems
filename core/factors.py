"""Factor library (Qlib/Vibe-Trading alpha-zoo style, small honest subset)."""
import pandas as pd, numpy as np
from .indicators import ema, rsi

def factors(df: pd.DataFrame) -> dict:
    c, v = df.Close, df.Volume
    ret = lambda n: float(c.iloc[-1]/c.iloc[-n-1]-1) if len(c) > n else 0.0
    return {
        "momentum_20d": ret(20), "momentum_60d": ret(60), "momentum_120d": ret(120),
        "reversal_5d": -ret(5),
        "volatility_20d": float(c.pct_change().tail(20).std()*np.sqrt(252)),
        "volume_trend": float(v.tail(5).mean()/v.tail(60).mean()) if v.tail(60).mean() else 1.0,
        "distance_52w_high": float(c.iloc[-1]/c.tail(252).max()-1),
        "rsi_14": float(rsi(c).iloc[-1]),
        "ema_gap": float(c.iloc[-1]/ema(c,50).iloc[-1]-1),
    }

def factor_score(f: dict) -> float:
    s = 50
    s += max(-15, min(15, f["momentum_60d"]*60))
    s += max(-10, min(10, f["momentum_20d"]*80))
    if f["distance_52w_high"] > -0.05: s += 8      # near highs: strength
    if f["distance_52w_high"] < -0.30: s -= 10     # deep drawdown: falling knife
    if f["volatility_20d"] > 0.45: s -= 8
    if f["volume_trend"] > 1.3: s += 5
    return max(0, min(100, s))
