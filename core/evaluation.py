"""Evaluation harness (Qlib RankIC + Jansen purged WF + stats honesty).

Targets (Gemini guidance): RankIC > 0.03, ICIR > 0.35, purged walk-forward
24m train / 20d embargo / 6m test, cost sensitivity 1x and 2x, deflated
Sharpe, confidence-bucket calibration, shadow-veto audit. A strategy that
cannot beat buy-hold / equal-weight / random-entry Monte Carlo has no edge,
whatever its raw return says."""
import math, random
import pandas as pd

def _finite_number(x):
    # bool is an int subclass: True must not read as a real 1.0 metric.
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and math.isfinite(x)

def _positive_int(x):
    return isinstance(x, int) and not isinstance(x, bool) and x > 0

def _nonnegative_int(x):
    return isinstance(x, int) and not isinstance(x, bool) and x >= 0

def rank_ic_series(factor_by_date: dict, forward_by_date: dict) -> dict:
    """factor_by_date/forward_by_date: {date: {ticker: value}}"""
    if not isinstance(factor_by_date, dict) \
            or not isinstance(forward_by_date, dict):
        return {"periods": 0, "rank_ic": None, "icir": None}
    ics = []
    for date, f in factor_by_date.items():
        r = forward_by_date.get(date, {})
        if not isinstance(f, dict) or not isinstance(r, dict):
            continue
        pairs = {t: (f[t], r[t]) for t in f.keys() & r.keys()
                 if _finite_number(f[t]) and _finite_number(r[t])}
        df = pd.DataFrame.from_dict(pairs, orient="index", columns=["f", "r"])
        if len(df) >= 8:
            ic = float(df["f"].rank().corr(df["r"].rank()))
            # Constant factor/return series -> corr is NaN; one such period
            # must not poison the whole RankIC to NaN.
            if math.isfinite(ic):
                ics.append(ic)
    if not ics:
        return {"periods": 0, "rank_ic": None, "icir": None}
    mean = sum(ics)/len(ics)
    std = math.sqrt(sum((x-mean)**2 for x in ics)/len(ics)) if len(ics) > 1 else 0
    return {"periods": len(ics), "rank_ic": round(mean, 4),
            "icir": round(mean/std, 3) if std else None,
            "ic_positive_pct": round(sum(1 for x in ics if x > 0)/len(ics)*100, 1),
            "target_met": mean > 0.03 and std and mean/std > 0.35}

def quantile_returns(factor_values: dict, forward_returns: dict, q=5) -> dict:
    """Mean forward return per factor quantile + top-minus-bottom spread."""
    if not _positive_int(q) or not isinstance(factor_values, dict) \
            or not isinstance(forward_returns, dict):
        return {"quantiles": None}
    # inf survived dropna: an inf forward return gave spread=inf and
    # monotonic=True. Corrupt pairs are excluded, as in rank_ic_series.
    pairs = {t: (factor_values[t], forward_returns[t])
             for t in factor_values.keys() & forward_returns.keys()
             if _finite_number(factor_values[t])
             and _finite_number(forward_returns[t])}
    df = pd.DataFrame.from_dict(pairs, orient="index", columns=["f", "r"])
    if len(df) < q * 3:
        return {"quantiles": None}
    df["bucket"] = pd.qcut(df["f"].rank(method="first"), q, labels=False)
    means = df.groupby("bucket")["r"].mean()
    return {"quantiles_pct": [round(float(x)*100, 2) for x in means],
            "spread_top_bottom_pct": round(float(means.iloc[-1]-means.iloc[0])*100, 2),
            "monotonic": bool(means.is_monotonic_increasing)}

def purged_walk_forward(n_bars, train=504, embargo=20, test=126):
    """(train_end, test_start, test_end): embargo gap prevents label
    leakage from overlapping forward-return windows (Jansen)."""
    # test=0 would loop forever; corrupt sizes abstain (no splits).
    if not _positive_int(n_bars) or not _positive_int(train) \
            or not _nonnegative_int(embargo) or not _positive_int(test):
        return []
    splits, start = [], train
    while start + embargo + 20 <= n_bars:
        splits.append((start, start + embargo,
                       min(start + embargo + test, n_bars)))
        start += test
    return splits

def deflated_sharpe(sharpe, n_trials, n_obs, skew=0.0, kurtosis=3.0, sr_std=None):
    """Bailey & Lopez de Prado (2014) DSR: probability the true Sharpe > 0
    after adjusting for multiple testing, sample length, and non-normality.
    Pass per-period (e.g. daily) Sharpe. When sr_std (std of trial Sharpes)
    is omitted, uses the i.i.d. null std = 1/sqrt(n_obs - 1)."""
    if not _positive_int(n_obs) or not _positive_int(n_trials) \
            or n_obs < 30:
        return None
    if not all(_finite_number(x) for x in (sharpe, skew, kurtosis)):
        return None
    if sr_std is not None and not (_finite_number(sr_std) and sr_std > 0):
        return None
    from math import erf, sqrt, log
    # expected max Sharpe under null across trials
    z = 0.5772156649  # Euler-Mascheroni
    def phi_inv(p):  # Acklam approximation
        a = [-3.969683028665376e+01, 2.209460984245205e+02,
             -2.759285104469687e+02, 1.383577518672690e+02,
             -3.066479806614716e+01, 2.506628277459239e+00]
        b = [-5.447609879822406e+01, 1.615858368580409e+02,
             -1.556989798598866e+02, 6.680131188771972e+01,
             -1.328068155288572e+01]
        c = [-7.784894002430293e-03, -3.223964580411365e-01,
             -2.400758277161838e+00, -2.549732539343734e+00,
             4.374664141464968e+00, 2.938163982698783e+00]
        d = [7.784695709041462e-03, 3.224671290700398e-01,
             2.445134137142996e+00, 3.754408661907416e+00]
        plow, phigh = 0.02425, 1 - 0.02425
        if p < plow:
            q = sqrt(-2*log(p))
            return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                   ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
        if p > phigh:
            q = sqrt(-2*log(1-p))
            return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                    ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
        q = p - 0.5; r = q*q
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
               (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)
    scale = sr_std if sr_std is not None else 1.0 / sqrt(n_obs - 1)
    sr0 = scale * ((1-z)*phi_inv(1-1/n_trials) + z*phi_inv(1-1/(n_trials*math.e))) \
        if n_trials > 1 else 0.0
    denom = sqrt(max(1e-9, 1 - skew*sharpe + (kurtosis-1)/4*sharpe**2))
    dsr = 0.5*(1+erf((sharpe-sr0)*sqrt(n_obs-1)/denom/sqrt(2)))
    return round(dsr, 3)

def bootstrap_ci(returns_pct, n=2000, seed=42):
    """Bootstrap 95% CI for mean trade return. Deterministic seed."""
    if not isinstance(returns_pct, (list, tuple)) \
            or len(returns_pct) < 5 or not _positive_int(n) \
            or not isinstance(seed, int) or isinstance(seed, bool) \
            or not all(_finite_number(x) for x in returns_pct):
        return None  # corrupt return must not yield a NaN CI
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(returns_pct, k=len(returns_pct))) /
                   len(returns_pct) for _ in range(n))
    return {"mean_pct": round(sum(returns_pct)/len(returns_pct), 2),
            "ci95_low": round(means[int(0.025*n)], 2),
            "ci95_high": round(means[int(0.975*n)], 2),
            "prob_positive": round(sum(1 for m in means if m > 0)/n, 3)}

def cost_sensitivity(trades, base_cost_pct, multipliers=(1, 2)):
    """Re-price trade returns at 1x/2x round-trip costs (Vibe-Trading
    cost-stress lesson). IN baseline 0.42% RT all-in, US 0.85% RT incl. FX (config.py)."""
    # Corrupt records are excluded (as in trade_metrics): a NaN
    # return_pct poisoned the total to NaN while still counting in the
    # win-rate denominator; inf base cost gave total -inf at 2x.
    if not isinstance(trades, (list, tuple)) \
            or not isinstance(multipliers, (list, tuple)):
        return {}
    rets = [t["return_pct"] for t in trades
            if isinstance(t, dict) and _finite_number(t.get("return_pct"))]
    out = {}
    for m in multipliers:
        if not (_finite_number(m) and _finite_number(base_cost_pct)):
            out[f"{m}x"] = {"total_return_pct": None, "win_rate": None}
            continue
        adj = [r - base_cost_pct*(m-1) for r in rets]
        out[f"{m}x"] = {"total_return_pct": round(sum(adj), 2),
                        "win_rate": round(sum(1 for r in adj if r > 0) /
                                          len(adj)*100, 1) if adj else None}
    return out

def random_entry_monte_carlo(df, n_trades, hold_days=20, runs=500, seed=42):
    """Null distribution: random entries, same hold. Strategy must beat
    the 95th percentile of luck before claiming edge."""
    if not _positive_int(n_trades) or not _positive_int(hold_days) \
            or not _positive_int(runs) \
            or not isinstance(seed, int) or isinstance(seed, bool):
        return None  # negative counts faked a 0.0 luck benchmark
    try:
        # numpy bool elements are not Python bool (type name "bool",
        # not "bool_"), so a bool Close column read as price 1.0 and
        # faked a 0.0 luck benchmark; check the dtype, as in setups.
        if pd.api.types.is_bool_dtype(df.Close):
            return None
        closes = df.Close.values
    except (AttributeError, TypeError, ValueError):
        return None
    if len(closes) < hold_days + 210:
        return None
    # A NaN close poisoned p95 to NaN and a zero close gave p95=inf:
    # the luck benchmark must fail closed (None), like bootstrap_ci.
    try:
        if any(isinstance(c, (bool, str, bytes))
               or type(c).__name__ in ("bool", "bool_")
               or not math.isfinite(float(c)) or float(c) <= 0
               for c in closes):
            return None
    except (TypeError, ValueError):
        return None
    rng = random.Random(seed)
    totals = []
    for _ in range(runs):
        total = 0.0
        for _ in range(n_trades):
            i = rng.randrange(200, len(closes) - hold_days)
            total += (closes[i+hold_days]/closes[i] - 1) * 100
        totals.append(total)
    totals.sort()
    return {"median_pct": round(totals[runs//2], 2),
            "p95_pct": round(totals[int(0.95*runs)], 2)}

def calibration(signals_with_outcomes: list) -> dict:
    """Confidence buckets vs realised win rate (postmortem calibration).
    Input: [{confidence, return_pct}]. Well-calibrated = win rate rises
    with confidence; if 80+ bucket loses like 50s, confidence is theatre."""
    if not isinstance(signals_with_outcomes, (list, tuple)):
        return {}
    buckets = {}
    for lo in (50, 60, 70, 80):
        # NaN return_pct counted in n/win-rate but poisoned avg to NaN.
        rows = [s for s in signals_with_outcomes
                if isinstance(s, dict)
                and _finite_number(s.get("confidence"))
                and _finite_number(s.get("return_pct"))
                and lo <= s["confidence"] < lo + 10]
        if rows:
            buckets[f"{lo}-{lo+9}"] = {
                "n": len(rows),
                "win_rate": round(sum(1 for r in rows
                                      if r["return_pct"] > 0)/len(rows)*100, 1),
                "avg_return_pct": round(sum(r["return_pct"] for r in rows) /
                                        len(rows), 2)}
    return buckets
