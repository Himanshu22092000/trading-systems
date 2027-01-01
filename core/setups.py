"""Daily setup tags, adapted from jakeschincariol/day-trader-skill
trader-scanner (MIT; method only, our implementation) to swing bars:
20d closing-high breakout, bull flag, reclaimed EMA20, oversold,
oversold bounce. Tags describe the chart; they are not predictions
and never override the fundamentals/risk veto."""
import numpy as np
import pandas as pd
from .indicators import ema, rsi

def setup_tags(df: pd.DataFrame) -> list:
    # Corrupt frame fails closed: None / missing Close / string closes
    # crashed the scan; no tags beats a crash or wrong tags.
    if not isinstance(df, pd.DataFrame) or len(df) < 60 \
            or "Close" not in df.columns:
        return []
    c = df.Close
    if pd.api.types.is_bool_dtype(c) \
            or not pd.api.types.is_numeric_dtype(c):  # bool closes faked breakout
        return []
    # Corrupt bars fail closed: an inf close otherwise tags a fake
    # breakout, and NaN/zero bars silently poison EMA/RSI while
    # pandas max() skips them. No tags beats wrong tags.
    window = c.iloc[-60:].to_numpy(dtype=float)
    if not np.isfinite(window).all() or (window <= 0).any():
        return []
    tags = []
    if c.iloc[-1] >= c.iloc[-21:-1].max():
        tags.append("breakout_20d_high")
    e20 = ema(c, 20)
    if c.iloc[-1] > e20.iloc[-1] and c.iloc[-2] <= e20.iloc[-2]:
        tags.append("reclaimed_ema20")
    # bull flag: >=10% run in prior 15 bars, then <=5% pullback, above EMA20
    run = c.iloc[-6] / c.iloc[-21] - 1
    pullback = c.iloc[-1] / c.iloc[-6:].max() - 1
    if run >= 0.10 and -0.05 <= pullback < 0 and c.iloc[-1] > e20.iloc[-1]:
        tags.append("bull_flag")
    r = rsi(c)
    if r.iloc[-1] < 30:
        tags.append("oversold")
    if r.iloc[-6:-1].min() < 30 and r.iloc[-1] >= 30 \
            and c.iloc[-1] > c.iloc[-2]:
        tags.append("oversold_bounce")
    return tags
