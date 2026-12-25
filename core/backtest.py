"""Anti-look-ahead backtest. Signal at close T, fill at open T+1,
SL before target on the same bar.

v2 (25 Dec 2026, after diagnosis in docs/BACKTEST.md): the v1 backtest
did not test the live system at all —
  * F fixed 70, N=S=50 made confidence = 42 + 0.30*T, so the >=72 entry
    bar required technical score exactly 100: every trade was a maxed-
    out breakout entry (all 592 trades in the 5y matrix had conf 72).
  * Technical score was the raw indicator score; live uses
    0.6*indicator + 0.4*factor blend.
  * Breakout-zone filter bought extended names; distance-from-52w-high
    RankIC was negative (US -0.066), technical RankIC negative both
    markets.
v2 fixes scoring parity: T = live blend, F = EDGAR point-in-time for
US (filing-date fenced) / labelled neutral proxy for India (no free
PIT source; today's .info is never used in history), N/S unavailable
in history so weights renormalise F/T = 54/46 (Gemini guidance).
Entry/exit parameters are explicit options so variants can be judged
walk-forward instead of asserted. legacy=True reproduces v1 exactly.
"""
import math
import pandas as pd, numpy as np
from .indicators import ema, rsi, atr, technical_score, fundamental_score
from .factors import factor_score
from .engine import Scores, Candidate, signal

SLIPPAGE = 0.0015
FEES = {"IN": 0.0012, "US": 0.0005}  # round-trip approx, excl. FX (see costs.py)
INDIA_F_PROXY = 60.0  # neutral, labelled: no free PIT fundamentals for IN

# ---- point-in-time fundamental score provider ---------------------------
_f_cache = {}
def pit_fundamental_score(ticker: str, market: str, as_of: str):
    """(score, red_flags). US: EDGAR facts filed <= as_of only.
    India: neutral proxy (never today's fundamentals in history)."""
    if market != "US":
        return INDIA_F_PROXY, []
    key = (ticker, as_of[:7])  # monthly granularity: filings are quarterly
    if key in _f_cache:
        return _f_cache[key]
    try:
        from .data import fundamentals_as_of, edgar_facts
        if ticker not in _f_cache:
            _f_cache[ticker] = edgar_facts(ticker)  # parse once, reuse
        fund = fundamentals_as_of(ticker, market, as_of,
                                  facts=_f_cache[ticker])
        out = fundamental_score(fund)
    except Exception:
        out = (50.0, [])  # unknown fundamentals: neutral, gate will block <55? no: 50<55 blocks. deliberate
    _f_cache[key] = out
    return out

def _precompute(df: pd.DataFrame) -> dict:
    """Vectorised indicator/factor series (point-in-time by construction:
    every series at bar i uses bars <= i only)."""
    c, v = df.Close, df.Volume
    rets = c.pct_change(fill_method=None)
    mom = lambda n: c / c.shift(n) - 1
    return {
        "price": c, "ema20": ema(c, 20), "ema50": ema(c, 50),
        "ema200": ema(c, 200), "rsi": rsi(c), "atr": atr(df),
        "macd_hist": (ema(c, 12) - ema(c, 26)) -
                     ema(ema(c, 12) - ema(c, 26), 9),
        "volume_z": ((v - v.rolling(20).mean())
                     / v.rolling(20).std().replace(0, np.nan)).fillna(0.0),
        "support": df.Low.rolling(20).min(),
        "resistance": df.High.rolling(60).max(),
        "adtv": (c * v).rolling(20).mean(),
        "mom20": mom(20), "mom60": mom(60),
        "dist52": c / c.rolling(252).max() - 1,
        "vol20": rets.rolling(20).std() * np.sqrt(252),
        "vol_trend": v.rolling(5).mean() / v.rolling(60).mean(),
    }

def _tech_at(p: dict, i: int) -> dict:
    return {k: float(p[k].iloc[i]) for k in
            ("price", "ema20", "ema50", "ema200", "rsi", "macd_hist",
             "atr", "volume_z", "support", "resistance", "adtv")}

def _t_score(p: dict, i: int, t: dict) -> float:
    """Live technical analyst blend: 0.6 indicator + 0.4 factor."""
    fac = {"momentum_60d": float(p["mom60"].iloc[i] or 0),
           "momentum_20d": float(p["mom20"].iloc[i] or 0),
           "distance_52w_high": float(p["dist52"].iloc[i] or 0),
           "volatility_20d": float(p["vol20"].iloc[i] or 0),
           "volume_trend": float(p["vol_trend"].iloc[i] or 1)}
    return 0.6 * technical_score(t) + 0.4 * factor_score(fac)

def hist_confidence(f_score: float, t_score: float) -> int:
    """N/S unavailable in history: renormalise 35F/30T -> 54/46,
    same divergence penalty and 85 cap as live."""
    raw = 0.54 * f_score + 0.46 * t_score
    div = abs(t_score - f_score)
    if div > 35:
        raw -= 0.30 * (div - 35)
    return max(0, min(85, round(raw)))

def backtest(df: pd.DataFrame, ticker: str, market: str,
             fundamental_score: float = None, hold_days: int = 120,
             index_df: pd.DataFrame = None, signal_start=None,
             cost_mult: float = 1.0, legacy: bool = False,
             entry_conf: int = 65, breakout_zone: bool = False,
             max_extension: float = 0.08, trail_atr: float = 3.5,
             trail_activate_r: float = 0.0, regime_filter: bool = True,
             scan_step: int = 5, target_cap_r: float = None) -> dict:
    """Options exist for walk-forward variant evidence; defaults are the
    v3 system (uncapped trailing exit: 3.5ATR trail, 120d max hold).
    legacy=True = v1 exactly (F=70, N=S=50, conf>=72, breakout-zone,
    3R capped target, 2ATR trail, 60d hold)."""
    if legacy:
        fundamental_score, entry_conf, breakout_zone = 70, 72, True
        max_extension, trail_atr, hold_days, target_cap_r = None, 2.0, 60, 3.0
    p = _precompute(df)
    idx_ema50 = ema(index_df.Close, 50) if index_df is not None else None
    trades = []
    i = 200
    if signal_start is not None:
        i = max(i, int(df.index.searchsorted(signal_start))
                if isinstance(signal_start, str) else int(signal_start))
    slip = SLIPPAGE * cost_mult
    while i < len(df) - 1:
        t = _tech_at(p, i)
        if any(math.isnan(x) for x in t.values()):
            i += scan_step; continue
        entry = float(df.Open.iloc[i + 1]) * (1 + slip)
        stop = entry - 2 * t["atr"]
        risk = entry - stop
        if target_cap_r is None:
            target = float("inf")
        else:
            target = min(max(t["resistance"], entry + 2 * risk),
                         entry + target_cap_r * risk)
        if legacy:
            conf = signal(Candidate(ticker, market, entry, target, stop,
                                    adtv=t["adtv"]),
                          Scores(70, technical_score(t), 50, 50))["confidence"]
            f_score, t_score, flags = 70, technical_score(t), []
            gates_ok = conf >= entry_conf
        else:
            t_score = _t_score(p, i, t)
            if fundamental_score is not None:
                f_score, flags = fundamental_score, []
            else:
                f_score, flags = pit_fundamental_score(
                    ticker, market, str(df.index[i].date()))
            conf = hist_confidence(f_score, t_score)
            rr = 2.0 if target_cap_r is None else (
                (target - entry) / risk if risk > 0 else 0)
            liquid = (t["adtv"] >= (5e7 if market == "IN" else 5e6)
                      and entry >= (20 if market == "IN" else 5))
            gates_ok = (conf >= entry_conf and f_score >= 55
                        and not flags and liquid and rr >= 1.8)
        regime_ok = True
        if regime_filter and index_df is not None:
            pos = index_df.index.searchsorted(df.index[i], side="right") - 1
            if pos > 50:
                regime_ok = float(index_df.Close.iloc[pos]) > \
                    float(idx_ema50.iloc[pos])
        extended = (max_extension is not None
                    and t["price"] > t["ema20"] * (1 + max_extension))
        if (not gates_ok or t["price"] < t["ema50"] or not regime_ok
                or extended
                or (breakout_zone and t["price"] < 0.95 * t["resistance"])):
            i += scan_step; continue
        exit_price, exit_day, reason = None, None, "time"
        trail, risk = stop, entry - stop
        for j in range(i + 1, min(i + 1 + hold_days, len(df))):
            bar = df.iloc[j]
            if bar.Low <= trail:
                # Realistic gap-down fill: if market opens below stop, exit at open
                exit_price = min(float(bar.Open), trail)
                exit_day, reason = j, "stop"; break
            if bar.High >= target:
                exit_price, exit_day, reason = target, j, "target"; break
            if float(bar.Close) >= entry + trail_activate_r * risk:
                trail = max(trail, float(bar.Close) - trail_atr * t["atr"])
        if exit_price is None:
            exit_day = min(i + hold_days, len(df) - 1)
            exit_price = float(df.Close.iloc[exit_day])
        ret = (exit_price * (1 - slip) / entry - 1) - FEES[market] * cost_mult
        trades.append({"ticker": ticker,
                       "entry_day": str(df.index[i + 1].date()),
                       "exit_day": str(df.index[exit_day].date()),
                       "entry": round(entry, 2), "exit": round(exit_price, 2),
                       "reason": reason, "return_pct": round(ret * 100, 2),
                       "confidence": conf, "f_score": round(f_score, 1),
                       "t_score": round(t_score, 1),
                       "hold_bars": exit_day - i})
        i = exit_day + 1
    wins = [t for t in trades if t["return_pct"] > 0]
    return {"ticker": ticker, "trades": len(trades),
            "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else None,
            "total_return_pct": round(sum(t["return_pct"] for t in trades), 2),
            "detail": trades}


# ---- walk-forward + portfolio-level evaluation (Jansen / FreqAI discipline)
from .metrics import trade_metrics, equity_metrics

def walk_forward_splits(n_bars, train=252, test=63, step=63):
    splits, start = [], train
    while start + 20 <= n_bars:
        splits.append((start, min(start + test, n_bars)))
        start += step
    return splits

def backtest_window(df, ticker, market, start, end, **kw):
    full = backtest(df.iloc[:end], ticker, market, signal_start=start, **kw)
    lo = str(df.index[start].date()) if start < len(df) else "9999"
    detail = [t for t in full["detail"] if t["entry_day"] >= lo]
    return {"ticker": ticker, "window": [lo, str(df.index[end - 1].date())],
            **trade_metrics(detail), "detail": detail}

def walk_forward(df, ticker, market, index_df=None, **kw):
    results = []
    for train_end, test_end in walk_forward_splits(len(df)):
        idx = index_df[index_df.index <= df.index[test_end - 1]] \
            if index_df is not None else None
        results.append(backtest_window(df, ticker, market, train_end,
                                       test_end, index_df=idx, **kw))
    all_trades = [t for r in results for t in r["detail"]]
    return {"ticker": ticker, "folds": len(results),
            "aggregate": trade_metrics(all_trades),
            "fold_returns_pct": [r["total_return_pct"] for r in results],
            "detail": all_trades}

def portfolio_equity(frames: dict, trades: list, start_date: str,
                     end_date: str, position_pct: float = 10.0,
                     max_positions: int = 9) -> dict:
    """Real concurrent-position equity curve: 10% of equity per position
    (PM-style, max 9 concurrent = 90% gross cap), daily mark-to-market
    on closes, cash drag + exposure reported. Trades beyond the
    concurrency cap are skipped (counted), as the live PM would."""
    days = pd.bdate_range(start_date, end_date)
    closes = {tk: df.Close for tk, df in frames.items()}
    cash, positions, curve, exposure = 100.0, [], [], []
    pending = sorted(trades, key=lambda t: t["entry_day"])
    skipped = 0
    for day in days:
        ds = str(day.date())
        still = []
        for pos in positions:
            if pos["exit_day"] <= ds:
                cash += pos["notional"] * (1 + pos["return_pct"] / 100)
            else:
                still.append(pos)
        positions = still
        equity_now = cash + sum(
            pos["notional"] * float(closes[pos["ticker"]].asof(day))
            / pos["entry"] for pos in positions
            if pos["ticker"] in closes
            and not pd.isna(closes[pos["ticker"]].asof(day)))
        while pending and pending[0]["entry_day"] <= ds:
            tr = pending.pop(0)
            if len(positions) >= max_positions:
                skipped += 1; continue
            notional = min(cash, equity_now * position_pct / 100)
            if notional <= 0:
                skipped += 1; continue
            cash -= notional
            positions.append({**tr, "notional": notional})
        mtm = cash + sum(
            pos["notional"] * float(closes[pos["ticker"]].asof(day))
            / pos["entry"] for pos in positions
            if pos["ticker"] in closes
            and not pd.isna(closes[pos["ticker"]].asof(day)))
        curve.append(round(mtm, 3))
        exposure.append((mtm - cash) / mtm * 100 if mtm else 0)
    return {"curve": curve, "metrics": equity_metrics(curve),
            "avg_exposure_pct": round(float(np.mean(exposure)), 1) if exposure else None,
            "skipped_concurrency_cap": skipped,
            "position_pct": position_pct, "max_positions": max_positions}

def portfolio_backtest(frames: dict, market: str, index_df=None,
                       signal_start=None, **kw):
    per_ticker, all_trades = {}, []
    for ticker, df in frames.items():
        r = backtest(df, ticker, market, index_df=index_df,
                     signal_start=signal_start, **kw)
        per_ticker[ticker] = {k: r[k] for k in
                              ("trades", "win_rate", "total_return_pct")}
        all_trades += r["detail"]
    all_trades.sort(key=lambda t: t["entry_day"])
    start = signal_start or (all_trades[0]["entry_day"] if all_trades else None)
    end = str(max(df.index[-1] for df in frames.values()).date())
    eq = portfolio_equity(frames, all_trades, start, end) if start else \
        {"curve": [100.0], "metrics": equity_metrics([100.0]),
         "avg_exposure_pct": 0, "skipped_concurrency_cap": 0}
    return {"market": market, "per_ticker": per_ticker,
            "aggregate": trade_metrics(all_trades),
            "equity": eq["metrics"], "equity_curve": eq["curve"],
            "avg_exposure_pct": eq["avg_exposure_pct"],
            "skipped_concurrency_cap": eq["skipped_concurrency_cap"],
            "detail": all_trades,
            "note": "concurrent 10% positions, max 9, daily MTM; "
                    "US F=EDGAR PIT, IN F=neutral proxy 60, N/S reweighted 54/46"}

def benchmarks(frames: dict, index_df, start_date: str) -> dict:
    def bh(df):
        w = df[df.index >= start_date]
        if len(w) < 2:
            return None
        return round((float(w.Close.iloc[-1]) / float(w.Close.iloc[0]) - 1) * 100, 2)
    ew = [bh(df) for df in frames.values()]
    ew = [x for x in ew if x is not None]
    return {"index_buy_hold_pct": bh(index_df) if index_df is not None else None,
            "equal_weight_universe_pct": round(sum(ew) / len(ew), 2) if ew else None,
            "ew_tickers": len(ew)}
