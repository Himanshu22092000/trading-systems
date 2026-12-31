"""Phase 3 RankIC ablation (pre-registered docs/PHASE3_PREREGISTRATION.md).

Non-overlapping 20-bar rebalance/forward windows, liquid gate at each
rebalance, split-half with 1-period embargo, Newey-West (lag 1) t-stat,
top-quintile net PF after full RT costs. PIT fundamentals only; missing
PIT observation dropped, never backfilled with today's snapshot.
News/sentiment not ablated (no historical archive) — forward log only.
"""
import math
import numpy as np, pandas as pd
from config import MARKETS
from .indicators import ema, rsi, atr, technical_score
from .factors import factor_score
from .evaluation import deflated_sharpe

SIGNALS = ["fundamental", "technical", "momentum_20d", "momentum_60d",
           "momentum_120d", "reversal_20d", "neg_volatility_60d",
           "distance_52w_high", "combined_ft"]


def _series(df):
    c, v = df.Close, df.Volume
    rets = c.pct_change(fill_method=None)
    mom = lambda n: c / c.shift(n) - 1
    macd = ema(c, 12) - ema(c, 26)
    return {
        "price": c, "ema20": ema(c, 20), "ema50": ema(c, 50),
        "ema200": ema(c, 200), "rsi": rsi(c),
        "macd_hist": macd - ema(macd, 9),
        "volume_z": ((v - v.rolling(20).mean()) /
                     v.rolling(20).std().replace(0, np.nan)).fillna(0.0),
        "adtv": (c * v).rolling(20).mean(),
        "momentum_20d": mom(20), "momentum_60d": mom(60),
        "momentum_120d": mom(120), "reversal_20d": -mom(20),
        "neg_volatility_60d": -(rets.rolling(60).std() * np.sqrt(252)),
        "distance_52w_high": c / c.rolling(252).max() - 1,
        "vol20": rets.rolling(20).std() * np.sqrt(252),
        "vol_trend": v.rolling(5).mean() / v.rolling(60).mean(),
        "fwd20": c.shift(-20) / c - 1,
    }


def _tech_score_at(p, i):
    t = {k: float(p[k].iloc[i]) for k in
         ("price", "ema20", "ema50", "ema200", "rsi", "macd_hist",
          "volume_z")}
    fac = {"momentum_60d": float(p["momentum_60d"].iloc[i] or 0),
           "momentum_20d": float(p["momentum_20d"].iloc[i] or 0),
           "distance_52w_high": float(p["distance_52w_high"].iloc[i] or 0),
           "volatility_20d": float(p["vol20"].iloc[i] or 0),
           "volume_trend": float(p["vol_trend"].iloc[i] or 1)}
    return 0.6 * technical_score(t) + 0.4 * factor_score(fac)


def collect(frames: dict, market: str, fund_tickers=None,
            warmup=260, horizon=20) -> pd.DataFrame:
    """Long panel: one row per ticker x non-overlapping period."""
    cfg = MARKETS[market]
    fund_tickers = set(fund_tickers or [])
    rows = []
    for tk, df in frames.items():
        if df is None or isinstance(df, Exception) or len(df) < warmup + horizon + 1:
            continue
        p = _series(df)
        for i in range(warmup, len(df) - horizon, horizon):
            price, adtv = float(p["price"].iloc[i]), float(p["adtv"].iloc[i])
            fwd = float(p["fwd20"].iloc[i])
            if not all(math.isfinite(x) for x in (price, adtv, fwd)):
                continue
            if price < cfg.min_price or adtv < cfg.min_adtv:
                continue
            row = {"ticker": tk, "period": (i - warmup) // horizon,
                   "date": str(df.index[i])[:10], "fwd": fwd,
                   "cost": cfg.total_cost_for(adtv),
                   "technical": _tech_score_at(p, i)}
            for s in ("momentum_20d", "momentum_60d", "momentum_120d",
                      "reversal_20d", "neg_volatility_60d",
                      "distance_52w_high"):
                val = float(p[s].iloc[i])
                row[s] = val if math.isfinite(val) else np.nan
            row["fundamental"] = np.nan
            row["combined_ft"] = np.nan
            row["confidence"] = np.nan
            if tk in fund_tickers:
                from .backtest import pit_fundamentals, hist_confidence
                mode = "pit_lagged" if market == "IN" else "proxy"
                score, flags, fund = pit_fundamentals(
                    tk, market, row["date"], india_f_mode=mode)
                if fund:  # empty fund = proxy fallback -> drop, not fake
                    row["fundamental"] = float(score)
                    row["combined_ft"] = 0.54 * score + 0.46 * row["technical"]
                    row["confidence"] = hist_confidence(score, row["technical"])
            rows.append(row)
    return pd.DataFrame(rows)


def _finite_rows(panel, cols):
    """Rows finite in every col: dropna keeps inf, which ranks top and
    poisons means/PF (corrupt panel must not fake IC evidence)."""
    mask = np.ones(len(panel), dtype=bool)
    for c in cols:
        mask &= np.isfinite(pd.to_numeric(panel[c], errors="coerce")
                             .to_numpy(dtype=float))
    return panel[mask]


def _nw_t(ics, lag=1):
    x = np.asarray([v for v in ics if math.isfinite(v)], dtype=float)
    n = len(x)
    if n < 3:
        return None
    d = x - x.mean()
    var = float(d @ d) / n
    for l in range(1, lag + 1):
        var += 2 * (1 - l / (lag + 1)) * float(d[l:] @ d[:-l]) / n
    if var <= 0:
        return None
    return round(float(x.mean() / math.sqrt(var / n)), 2)


def _ic_stats(panel, signal, periods):
    ics, port = [], []
    for per in periods:
        sub = _finite_rows(panel[panel.period == per], [signal, "fwd", "cost"])
        if len(sub) < 20 or sub[signal].nunique() < 5:
            continue
        ic = sub[signal].rank().corr(sub["fwd"].rank())
        if math.isfinite(ic):
            ics.append(float(ic))
        k = max(1, int(len(sub) * 0.2))
        top = sub.nlargest(k, signal)
        port.append(float((top["fwd"] - top["cost"]).mean()))
    if not ics:
        return {"periods": 0, "rank_ic": None, "icir": None, "nw_t": None,
                "net_pf": None, "topq_net_pct_per_period": None}
    mean, std = float(np.mean(ics)), float(np.std(ics))
    gains = sum(x for x in port if x > 0)
    losses = -sum(x for x in port if x < 0)
    return {"periods": len(ics), "rank_ic": round(mean, 4),
            "icir": round(mean / std, 3) if std else None,
            "nw_t": _nw_t(ics),
            "ic_positive_pct": round(100 * np.mean([x > 0 for x in ics]), 1),
            "net_pf": round(gains / losses, 2) if losses else None,
            "topq_net_pct_per_period": round(100 * float(np.mean(port)), 3)}


def ablate(panel: pd.DataFrame) -> dict:
    """Pooled + split-half (1-period embargo at boundary) per signal."""
    if panel.empty:
        return {}
    periods = sorted(panel.period.unique())
    mid = periods[len(periods) // 2]
    h1 = [p for p in periods if p < mid - 1]   # embargo period dropped
    h2 = [p for p in periods if p > mid]
    out = {}
    for s in SIGNALS:
        out[s] = {"pooled": _ic_stats(panel, s, periods),
                  "half1": _ic_stats(panel, s, h1),
                  "half2": _ic_stats(panel, s, h2),
                  "n_obs": int(np.isfinite(pd.to_numeric(panel[s], errors="coerce")).sum())}
    return out


def confidence_buckets(panel: pd.DataFrame) -> dict:
    sub = _finite_rows(panel, ["confidence", "fwd", "cost"]).copy()
    if sub.empty:
        return {}
    sub["net"] = sub["fwd"] - sub["cost"]
    periods = sorted(sub.period.unique())
    mid = periods[len(periods) // 2] if periods else 0
    out = {}
    for label, lo, hi in (("65-74", 65, 75), ("75-85", 75, 86),
                          ("below65", 0, 65)):
        for half, mask in (("pooled", sub.period >= 0),
                           ("half1", sub.period < mid - 1),
                           ("half2", sub.period > mid)):
            r = sub[mask & (sub.confidence >= lo) & (sub.confidence < hi)]
            out[f"{label}_{half}"] = {
                "n": len(r),
                "win_rate": round(100 * float((r.net > 0).mean()), 1) if len(r) else None,
                "avg_net_pct": round(100 * float(r.net.mean()), 3) if len(r) else None}
    return out


def dsr_for(panel, signal="combined_ft", n_trials=40):
    """DSR on top-quintile period net returns, ~40 cumulative trials."""
    periods = sorted(panel.period.unique()) if not panel.empty else []
    port = []
    for per in periods:
        sub = _finite_rows(panel[panel.period == per], [signal, "fwd", "cost"])
        if len(sub) < 20:
            continue
        k = max(1, int(len(sub) * 0.2))
        top = sub.nlargest(k, signal)
        port.append(float((top["fwd"] - top["cost"]).mean()))
    if len(port) < 30:
        return {"periods": len(port), "dsr": None,
                "note": "insufficient periods for DSR"}
    arr = np.asarray(port)
    sharpe_daily = float(arr.mean() / arr.std()) / math.sqrt(20) if arr.std() else 0.0
    return {"periods": len(port),
            "sharpe_annualised": round(float(arr.mean() / arr.std() * math.sqrt(252 / 20)), 3) if arr.std() else None,
            "dsr_n40": deflated_sharpe(sharpe_daily, n_trials, len(port) * 20)}
