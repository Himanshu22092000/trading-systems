"""Swing Monte Carlo odds, adapted from day-trader-skill
trader-timemachine (MIT; method only): bootstrap the stock's own daily
returns (last 252 bars) into N paths over the hold window and report
target-first / stop-first / neither + average R. Simulation from
recent bars, not a prediction; seed fixed for reproducibility."""
import numbers
import numpy as np, pandas as pd

def odds(df: pd.DataFrame, entry: float, stop: float, target: float,
         hold_days: int = 60, paths: int = 2000, seed: int = 19) -> dict:
    # Corrupt inputs fail closed: NaN entry reported neither=100% with
    # avg_r=NaN as real odds, inf target / NaN stop silently distorted
    # them, an inf/zero close in the bootstrap window inflated
    # target-first odds, and paths=0 returned NaN percentages.
    # Bool levels/counts and a corrupt seed: True read as entry=1.0,
    # hold_days=True as 1, and seed="x"/-1/1.5 crashed default_rng.
    if any(isinstance(v, bool) for v in (entry, stop, target,
                                         hold_days, paths, seed)) \
            or not isinstance(seed, numbers.Integral) or seed < 0:
        return {"error": "insufficient history or invalid levels"}
    try:
        entry, stop, target = float(entry), float(stop), float(target)
        if float(hold_days) != int(hold_days) \
                or float(paths) != int(paths):
            return {"error": "insufficient history or invalid levels"}
        hold_days, paths = int(hold_days), int(paths)
        closes = df.Close.tail(253).astype(float).values
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return {"error": "insufficient history or invalid levels"}
    if not all(np.isfinite([entry, stop, target])) \
            or not 0 < stop < entry < target \
            or hold_days < 1 or paths < 1 \
            or len(closes) < 61 or not np.isfinite(closes).all() \
            or (closes <= 0).any():
        return {"error": "insufficient history or invalid levels"}
    rets = np.diff(closes) / closes[:-1]
    rng = np.random.default_rng(int(seed))
    draws = rng.choice(rets, size=(paths, hold_days), replace=True)
    prices = entry * np.cumprod(1 + draws, axis=1)
    hit_t = (prices >= target).any(axis=1)
    hit_s = (prices <= stop).any(axis=1)
    first_t = np.where(hit_t, (prices >= target).argmax(axis=1), 10**9)
    first_s = np.where(hit_s, (prices <= stop).argmax(axis=1), 10**9)
    t_first = first_t < first_s
    s_first = first_s < first_t
    neither = ~t_first & ~s_first
    risk = entry - stop
    final_r = (prices[:, -1] - entry) / risk
    outcome_r = np.where(t_first, (target - entry) / risk,
                         np.where(s_first, -1.0, final_r))
    return {"paths": paths, "hold_days": hold_days, "seed": seed,
            "target_first_pct": round(float(t_first.mean() * 100), 1),
            "stop_first_pct": round(float(s_first.mean() * 100), 1),
            "neither_pct": round(float(neither.mean() * 100), 1),
            "avg_r": round(float(outcome_r.mean()), 2),
            "note": "bootstrap of own daily returns; not a prediction"}
