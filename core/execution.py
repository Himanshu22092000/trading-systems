"""Shared execution contract (Gemini Phase A, 30 Dec 2026).

ONE implementation for backtest + paper, zero strategy tuning:
- Entry: signal at close T fills at open T+1 + ADTV slippage.
  Paper queues the signal (pending_entries) and fills on the first
  later daily bar's open; backtest uses bar i+1 open. Same formula.
- Levels: stop/target recomputed at the FILL entry from signal-time
  ATR/support/resistance (trader_levels) in both engines.
- Exits: evaluated once per daily bar on OHLC (same cadence both
  engines), stop BEFORE target/partial/thesis on the same bar,
  gap-through-stop fills at min(open, stop), trailing stop updates
  from bar close - trail_atr*ATR(signal-time ATR, as before).
Snapshot prices are adapted to a degenerate bar (O=H=L=C=price) only
when no daily bar is available; that path is labelled, not silent.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import EXIT as _EXIT, RISK as _RISK

CONTRACT = ("signal_close_T -> fill open_T+1+adtv_slip; levels at fill; "
            "daily-bar OHLC exits, stop-first, gap-through=min(open,stop)")

def _num(v):
    """Finite real number or None. Bool is never money/a price (True
    parsed as a fresh 1.0 fill); strings/None/NaN/inf are corrupt."""
    import math
    if isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None

def trader_levels(entry, atr, support, resistance):
    """agents.trader / backtest live_support levels, single source.

    Fail closed on corrupt inputs: NaN resistance used to give a NaN
    target (never exits, RR NaN), inf ATR a -inf stop / inf risk.
    Non-finite entry/ATR returns NaN levels, which every downstream
    gate (engine invalid_market_data, position_size) rejects;
    non-finite support/resistance is treated as absent, falling back
    to the ATR stop / 2R target floor."""
    entry, atr = _num(entry), _num(atr)
    support, resistance = _num(support), _num(resistance)
    if entry is None or atr is None or entry <= 0 or atr <= 0:
        return float("nan"), float("nan"), float("nan")
    if support is None:
        support = entry
    if resistance is None:
        resistance = entry
    raw_stop = min(support, entry - 2 * atr) if support < entry \
        else entry - 2 * atr
    stop = max(entry - 3 * atr, min(entry - 0.5 * atr, raw_stop))
    risk = entry - stop
    target = min(max(resistance, entry + 2 * risk), entry + 3 * risk)
    return stop, target, risk

def entry_fill(next_open, slippage):
    """Fill at next open + slippage. Fail closed on corrupt inputs:
    a zero/negative open or negative slippage gave a plausible cheap
    entry (fake profit), inf/NaN poisoned the trade. Returns NaN,
    which downstream gates reject (engine invalid_market_data,
    backtest liquidity check), instead of raising mid-scan."""
    next_open, slippage = _num(next_open), _num(slippage)
    if next_open is None or next_open <= 0 \
            or slippage is None or not 0 <= slippage < 1:
        return float("nan")
    return next_open * (1 + slippage)

def snapshot_bar(price):
    # Corrupt price -> NaN bar, which evaluate_exit_bar holds on;
    # bool True used to become a fresh 1.0 bar and fake a stop exit.
    p = _num(price)
    if p is None or p <= 0:
        p = float("nan")
    return {"open": p, "high": p, "low": p, "close": p,
            "source": "snapshot_degenerate_bar"}

def bar_from_row(row, source="daily_bar"):
    try:
        vals = [_num(getattr(row, k)) for k in ("Open", "High", "Low", "Close")]
    except Exception:
        vals = [None] * 4
    o, h, l, c = (v if v is not None else float("nan") for v in vals)
    return {"open": o, "high": h, "low": l, "close": c, "source": source}

def evaluate_exit_bar(pos, bar, ctx=None):
    """Decide one daily bar. pos keys: entry, stop_loss (current
    trail), initial_stop, target, atr, variant, partial_done.
    ctx: bars_held, ema50, red_flags, news_impact, thesis_ema50
    (bool), time_stop_bars, trail_atr, trail_activate_r, target_price
    (override for full_target/custom variants; None = pos target for
    full_target, inf for trail_only).
    Returns dict action: none|stop|thesis_*|partial_target|target|
    time_stop, raw_price (pre-slippage), new_stop (trail update or
    breakeven after partial), partial_frac.
    Order: stop -> thesis -> partial/full target -> time-stop ->
    trail update. Stop-first is the conservative same-bar rule."""
    if not isinstance(pos, dict):
        return {"action": "none", "invalid_bar": True, "new_stop": None}
    if not isinstance(ctx, dict):
        ctx = {}
    entry, stop = _num(pos.get("entry")), _num(pos.get("stop_loss"))
    initial_stop = _num(pos.get("initial_stop"))
    if initial_stop is None and pos.get("initial_stop") is None:
        initial_stop = stop
    if isinstance(bar, dict):
        o, h, l, c = (_num(bar.get(k)) for k in ("open", "high", "low", "close"))
    else:
        o = h = l = c = None
    if None in (entry, stop, initial_stop, o, h, l, c):
        return {"action": "none", "invalid_bar": True, "new_stop": stop}
    # Fail closed on corrupt bars/levels: NaN low never triggered the
    # stop (all NaN comparisons False), a NaN close could time-stop
    # exit at a NaN price and poison equity, and a zero/negative low
    # faked a stop fill. Hold with the stop unchanged; callers treat
    # any action other than none/partial_target as an exit, so the
    # invalid flag rides on "none", never a new action name.
    # initial_stop >= entry is corrupt levels: risk <= 0 put the
    # full-target price below entry and faked an immediate target
    # exit. (Current stop may legitimately trail above entry.)
    if not all(v > 0 for v in (entry, stop, initial_stop, o, h, l, c)) \
            or initial_stop >= entry:
        return {"action": "none", "invalid_bar": True, "new_stop": stop}
    risk = entry - initial_stop
    variant = pos.get("variant") or _EXIT.variant
    if l <= stop:
        return {"action": "stop", "raw_price": min(o, stop),
                "gap_through": o < stop}
    ema50, news_impact = _num(ctx.get("ema50")), _num(ctx.get("news_impact"))
    thesis = None
    if ctx.get("thesis_ema50", _EXIT.thesis_ema50_exit) \
            and ema50 is not None and ema50 > 0 and c < ema50:
        thesis = "thesis_ema50"
    elif ctx.get("red_flags"):
        thesis = "thesis_red_flag"
    elif news_impact is not None and news_impact <= -3:
        thesis = "thesis_severe_news"
    if thesis:
        return {"action": thesis, "raw_price": c}
    if variant == "partial" and not pos.get("partial_done") and risk > 0 \
            and h >= entry + _EXIT.partial_r * risk:
        return {"action": "partial_target",
                "raw_price": entry + _EXIT.partial_r * risk,
                "partial_frac": _EXIT.partial_frac,
                "new_stop": max(stop, entry)}
    target = ctx.get("target_price")
    if target is not None:
        # inf is the trail_only sentinel; any other corrupt target
        # (NaN/string/bool/<=0) means no target, never a crash/fake exit.
        if not (isinstance(target, float) and target == float("inf")):
            target = _num(target)
            if target is None or target <= 0:
                target = float("inf")
    if target is None:
        target = (entry + _EXIT.full_target_r * risk
                  if variant == "full_target" else float("inf"))
    if h >= target:
        return {"action": "target", "raw_price": target}
    ts_bars = _num(ctx.get("time_stop_bars", _EXIT.time_stop_bars))
    bars_held = _num(ctx.get("bars_held", 0))
    if ts_bars and ts_bars > 0 and risk > 0 \
            and bars_held is not None and bars_held >= ts_bars \
            and c < entry + _EXIT.time_stop_min_r * risk:
        return {"action": "time_stop", "raw_price": c}
    new_stop = stop
    atr = _num(pos.get("atr"))
    activate_r = _num(ctx.get("trail_activate_r", 0.0))
    if atr is not None and atr > 0 and activate_r is not None \
            and c >= entry + activate_r * risk:
        trail_atr = (_EXIT.partial_trail_atr
                     if variant == "partial" and pos.get("partial_done")
                     else _num(ctx.get("trail_atr", _RISK.trail_atr)))
        if trail_atr is not None and trail_atr >= 0:
            new_stop = max(stop, c - trail_atr * atr)
    return {"action": "none", "new_stop": new_stop}
