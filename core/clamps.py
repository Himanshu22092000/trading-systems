"""Shared entry clamps (Gemini Phase A P0): sector cap + turbulence
gate, one implementation for paper (live) and backtest equity sim.

Sector: paper uses live Yahoo sector; sim uses sector_map supplied
by caller (current cached .info sectors for core frames — labelled
not-PIT, sectors rarely change but this is stated, not hidden).
Turbulence: live gate = Mahalanobis index vs 99th percentile of its
own sampled history (core.turbulence.turbulence_gate). The sim series
reproduces that exactly per date from the frames' return matrix:
T[d] from returns<=d, threshold = pct99 of T[80:d:5], blocked T>thr.
Live uses top-30 liquid names that day; sim uses the frames given
(core-20 in gate run) — universe difference labelled in docs.
"""
import json, os
import numpy as np

CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "cache")

def _finite(value):
    import math
    if isinstance(value, bool):
        return False  # bool is corrupt numeric input, never 1/0 money
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False

def sector_cap_reason(positions, equity, new_value, sector,
                      max_sector_pct=25.0):
    if not sector:
        return []  # unknown sector: cap cannot bind (labelled, counted)
    # Fail closed: NaN equity/position value made every comparison False,
    # so a corrupt book silently passed the sector cap in paper + sim.
    # Non-list positions / non-dict rows / missing value crashed the scan;
    # a non-dict row's sector is unknowable, so it cannot be waved through.
    if not isinstance(sector, str) \
            or not isinstance(positions, (list, tuple)) \
            or any(not isinstance(p, dict) for p in positions):
        return ["invalid_sector_exposure"]
    held = [p.get("value") for p in positions if p.get("sector") == sector]
    if not _finite(equity) or float(equity) <= 0 \
            or not _finite(new_value) or float(new_value) < 0 \
            or not _finite(max_sector_pct) or float(max_sector_pct) <= 0 \
            or any(not _finite(v) or float(v) < 0 for v in held):
        return ["invalid_sector_exposure"]
    sector_value = sum(float(v) for v in held) + float(new_value)
    return ["sector_cap"] if sector_value / float(equity) * 100 > float(max_sector_pct) else []

def cached_sector_map(tickers):
    """Current sectors from cached Yahoo .info (no network). Missing
    -> None (cap cannot bind, counted by caller). Not PIT."""
    out = {}
    # A bare string iterated per character and returned other tickers'
    # sectors (e.g. "NVDA" -> V/D/A); non-string tickers crashed, and
    # "../" in a ticker escaped the cache dir. All fail to unknown.
    if not isinstance(tickers, (list, tuple, set)):
        return out
    for tk in tickers:
        try:
            hash(tk)
        except TypeError:
            continue
        sector = None
        if isinstance(tk, str) and tk and "/" not in tk and "\\" not in tk \
                and ".." not in tk:
            path = os.path.join(CACHE, f"{tk.replace('.', '_')}_info.json")
            if os.path.exists(path):
                try:
                    with open(path) as fh:
                        info = json.load(fh)
                    if isinstance(info, dict) \
                            and isinstance(info.get("sector"), str) \
                            and info["sector"]:
                        sector = info["sector"]
                except Exception:
                    sector = None
        out[tk] = sector
    return out

def turbulence_blocked_dates(frames, min_history=120):
    """{date_str: blocked_bool} for dates with enough history.
    Exact series form of core.turbulence.turbulence_gate."""
    import pandas as pd
    from .turbulence import turbulence_index
    if not isinstance(frames, dict) or isinstance(min_history, bool) \
            or not _finite(min_history) or float(min_history) < 1 \
            or float(min_history) != int(float(min_history)):
        return {}
    min_history = int(float(min_history))
    cols = {}
    for tk, df in frames.items():
        try:
            if len(df) >= min_history:
                cols[tk] = df.Close.pct_change(fill_method=None)
        except Exception:
            continue  # corrupt frame abstains, never crashes the gate
    if len(cols) < 3:
        return {}
    ret = pd.DataFrame(cols).dropna()
    if len(ret) < min_history:
        return {}
    values = ret.values
    if not np.isfinite(values).all():
        return {str(d.date()): True for d in ret.index[min_history:]}
    series = [None] * len(ret)
    for d in range(80, len(ret)):
        series[d] = turbulence_index(values[:d + 1])
    out = {}
    for d in range(min_history, len(ret)):
        hist = [series[i] for i in range(80, d, 5)
                if series[i] is not None]
        if not hist or series[d] is None:
            continue
        thr = float(np.percentile(hist, 99))
        out[str(ret.index[d].date())] = bool(series[d] > thr)
    return out
