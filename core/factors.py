"""Factor library (Qlib / Vibe-Trading alpha-zoo style, honest subset).

1. factors(df): per-ticker time-series factors — original keys/values kept
   identical for digest stability, extended with more.
2. Cross-sectional layer: value/quality/low-vol/size, winsorised z-scores,
   percentile ranks, composite alpha ranking (Qlib analogue), and factor
   IC so we measure which factors actually predict forward returns.
"""
import pandas as pd, numpy as np
from .indicators import ema, rsi, volume_z

def factors(df: pd.DataFrame) -> dict:
    c, v = df.Close, df.Volume
    ret = lambda n: float(c.iloc[-1]/c.iloc[-n-1]-1) if len(c) > n else 0.0
    rets = c.pct_change(fill_method=None)
    downside = rets[rets < 0].tail(60).std()
    return {
        "momentum_20d": ret(20), "momentum_60d": ret(60), "momentum_120d": ret(120),
        "momentum_12_1": ret(252) - ret(20) if len(c) > 252 else ret(120),
        "reversal_5d": -ret(5), "reversal_20d": -ret(20),
        "volatility_20d": float(rets.tail(20).std()*np.sqrt(252)),
        "volatility_60d": float(rets.tail(60).std()*np.sqrt(252)),
        "downside_vol_60d": float(downside*np.sqrt(252)) if downside == downside else 0.0,
        "max_drawdown_120d": float((c.tail(120)/c.tail(120).cummax()-1).min()),
        "volume_trend": float(v.tail(5).mean()/v.tail(60).mean()) if v.tail(60).mean() else 1.0,
        "volume_z_20d": volume_z(v),
        "distance_52w_high": float(c.iloc[-1]/c.tail(252).max()-1),
        "distance_52w_low": float(c.iloc[-1]/c.tail(252).min()-1),
        "rsi_14": float(rsi(c).iloc[-1]),
        "ema_gap": float(c.iloc[-1]/ema(c,50).iloc[-1]-1),
        "ema200_gap": float(c.iloc[-1]/ema(c,200).iloc[-1]-1),
        "trend_strength": float(abs(c.iloc[-1]/c.iloc[-60]-1) /
                                (rets.tail(60).std()*np.sqrt(60))) if len(c) > 60 and rets.tail(60).std() else 0.0,
        "gap_5d": float((df.Open.tail(5)/df.Close.shift().tail(5)-1).mean()),
        "range_pct_20d": float(((df.High-df.Low)/df.Close).tail(20).mean()),
    }

def factor_score(f: dict, variant: str = "live") -> float:
    """Production ('live') excludes the distance-from-52w-high term:
    its RankIC was -0.048..-0.059 US / -0.010..-0.026 IN in every
    period tested and dropping it improved PF/equity in both markets
    (25 Dec 2026 fix round, docs/BACKTEST.md). 'with_dist52' keeps the
    old term for variant evidence."""
    def fin(key):
        # Non-finite factor = missing data, scored neutral. NaN momentum
        # used to clamp to the maximum bonus (min(15, NaN) keeps 15):
        # NaN/NaN scored 75 vs 50 for genuinely flat momentum. Bool too:
        # momentum True read as +100% and faked the same max-bonus 75.
        if not isinstance(f, dict):
            return None
        return _finite_or_none(f.get(key))
    s = 50
    if variant != "no_momentum":
        m60, m20 = fin("momentum_60d"), fin("momentum_20d")
        if m60 is not None: s += max(-15, min(15, m60*60))
        if m20 is not None: s += max(-10, min(10, m20*80))
    if variant == "with_dist52":
        d = fin("distance_52w_high")
        if d is not None and d > -0.05: s += 8
        if d is not None and d < -0.30: s -= 10
    vol, vt = fin("volatility_20d"), fin("volume_trend")
    if vol is not None and vol > 0.45: s -= 8
    if vt is not None and vt > 1.3: s += 5
    return max(0, min(100, s))

def _finite_or_none(v):
    # Bool is corrupt, not 1.0: trailingPE True gave earnings yield 1.0
    # (top value rank), ROE True quality 1.0, momentum True max bonus.
    if isinstance(v, (bool, np.bool_)):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None

def fundamental_factors(fund: dict) -> dict:
    # Non-finite fundamentals are missing data, not extreme values:
    # inf ROE used to poison composite_rank for every ticker (all
    # NaN), -inf leverage / inf growth leaked through, log of a
    # negative market cap gave NaN.
    if not isinstance(fund, dict):
        fund = {}
    pe = _finite_or_none(fund.get("trailingPE"))
    roe = _finite_or_none(fund.get("returnOnEquity"))
    de = _finite_or_none(fund.get("debtToEquity"))
    pm = _finite_or_none(fund.get("profitMargins"))
    rg = _finite_or_none(fund.get("revenueGrowth"))
    mc = _finite_or_none(fund.get("marketCap"))
    return {
        "value_earnings_yield": (1/pe) if pe and pe > 0 else None,
        "quality_roe": roe, "quality_margin": pm,
        "quality_low_leverage": (-de/100) if de is not None else None,
        "growth_revenue": rg,
        "size_log_mcap": float(np.log(mc)) if mc and mc > 0 else None,
    }

def _finite_series(values: dict) -> pd.Series:
    if not isinstance(values, dict):
        return pd.Series(dtype=float)
    return pd.Series({k: float(v) for k, v in values.items()
                      if _finite_or_none(v) is not None}, dtype=float)

def zscores(values: dict) -> dict:
    if not isinstance(values, dict):
        return {}
    xs = _finite_series(values)
    if len(xs) < 3 or xs.std() == 0:
        return {k: 0.0 for k in values}
    clipped = xs.clip(xs.quantile(0.05), xs.quantile(0.95))
    if not clipped.std():
        return {k: 0.0 for k in values}
    z = (clipped - clipped.mean()) / clipped.std()
    return {k: round(float(z.get(k, 0.0)), 3) for k in values}

def rank_scores(values: dict) -> dict:
    # inf previously ranked top (100.0); non-finite = missing = neutral 50.
    if not isinstance(values, dict):
        return {}
    xs = _finite_series(values)
    if xs.empty:
        return {k: 50.0 for k in values}
    pct = xs.rank(pct=True) * 100
    return {k: round(float(pct.get(k, 50.0)), 1) for k in values}

COMPOSITE_WEIGHTS = {
    "momentum_60d": 0.25, "momentum_12_1": 0.15, "value_earnings_yield": 0.15,
    "quality_roe": 0.15, "quality_margin": 0.10, "growth_revenue": 0.10,
    "volatility_60d": -0.10,
}

def composite_rank(per_ticker: dict) -> dict:
    if not isinstance(per_ticker, dict):
        return {}
    tickers = list(per_ticker)
    total = {t: 0.0 for t in tickers}
    for fname, w in COMPOSITE_WEIGHTS.items():
        zs = zscores({t: (per_ticker[t].get(fname)
                          if isinstance(per_ticker[t], dict) else None)
                      for t in tickers})
        for t in tickers:
            total[t] += w * zs[t]
    return rank_scores(total)

def information_coefficient(factor_values: dict, forward_returns: dict):
    if not isinstance(factor_values, dict) or \
            not isinstance(forward_returns, dict):
        return None
    # Bool entries are corrupt, not 1.0 evidence for/against a factor.
    factor_values = {k: v for k, v in factor_values.items()
                     if _finite_or_none(v) is not None}
    forward_returns = {k: v for k, v in forward_returns.items()
                       if _finite_or_none(v) is not None}
    df = pd.DataFrame({"f": factor_values, "r": forward_returns})
    df = df.replace([np.inf, -np.inf], np.nan).dropna()
    if len(df) < 8:
        return None
    # Spearman = Pearson on ranks (avoids scipy dependency)
    ic = float(df["f"].rank().corr(df["r"].rank()))
    return round(ic, 3) if np.isfinite(ic) else None
