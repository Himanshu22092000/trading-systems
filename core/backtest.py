"""Anti-look-ahead backtest + paper trading. Same execution logic both."""
import pandas as pd
from .indicators import technicals, technical_score
from .engine import Scores, Candidate, signal

SLIPPAGE = 0.0015
FEES = {"IN": 0.0012, "US": 0.0005}  # round-trip approx

def backtest(df: pd.DataFrame, ticker: str, market: str,
             fundamental_score: float = 70, hold_days: int = 60,
             index_df: pd.DataFrame = None, signal_start=None,
             cost_mult: float = 1.0) -> dict:
    """Signal at close of day T, fill at open T+1. SL before target same bar.
    signal_start: earliest bar index (or date string) a signal may fire;
    earlier bars are warmup only, so an N-year window is fully covered.
    cost_mult: scales slippage + fees (1x baseline, 2x stress)."""
    trades = []
    i = 200
    if signal_start is not None:
        if isinstance(signal_start, str):
            i = max(i, int(df.index.searchsorted(signal_start)))
        else:
            i = max(i, int(signal_start))
    slip = SLIPPAGE * cost_mult
    while i < len(df) - 1:
        hist = df.iloc[:i+1]  # point-in-time slice only
        t = technicals(hist)
        entry = float(df.Open.iloc[i+1]) * (1 + slip)
        stop = entry - 2*t["atr"]
        target = min(max(t["resistance"], entry + 2*(entry-stop)),
                     entry + 3*(entry-stop))
        c = Candidate(ticker, market, entry, target, stop, adtv=t["adtv"])
        out = signal(c, Scores(fundamental_score, technical_score(t), 50, 50))
        regime_ok = True
        if index_df is not None:
            idx = index_df[index_df.index <= df.index[i]]
            if len(idx) > 50:
                regime_ok = idx.Close.iloc[-1] > idx.Close.ewm(span=50,adjust=False).mean().iloc[-1]
        if out["action"] != "BUY" or out["confidence"] < 72 or t["price"] < t["ema50"] or not regime_ok or t["price"] < 0.95*t["resistance"]:  # breakout zone only
            i += 5; continue
        exit_price, exit_day, reason = None, None, "time"
        trail = stop
        for j in range(i+1, min(i+1+hold_days, len(df))):
            bar = df.iloc[j]
            if bar.Low <= trail: exit_price, exit_day, reason = trail, j, "stop"; break
            if bar.High >= target: exit_price, exit_day, reason = target, j, "target"; break
            trail = max(trail, float(bar.Close) - 2*t["atr"])  # trailing stop
        if exit_price is None:
            exit_day = min(i+hold_days, len(df)-1)
            exit_price = float(df.Close.iloc[exit_day])
        ret = (exit_price*(1-slip)/entry - 1) - FEES[market]*cost_mult
        trades.append({"entry_day": str(df.index[i+1].date()), "entry": round(entry,2),
                       "exit": round(exit_price,2), "reason": reason,
                       "return_pct": round(ret*100,2), "confidence": out["confidence"]})
        i = exit_day + 1
    wins = [t for t in trades if t["return_pct"] > 0]
    return {"ticker": ticker, "trades": len(trades),
            "win_rate": round(len(wins)/len(trades)*100,1) if trades else None,
            "total_return_pct": round(sum(t["return_pct"] for t in trades),2),
            "detail": trades}


# ---- walk-forward + portfolio-level evaluation (Jansen / FreqAI discipline)
from .metrics import trade_metrics, equity_metrics

def walk_forward_splits(n_bars, train=252, test=63, step=63):
    """Expanding-window splits: [(train_end, test_end), ...] bar indices.
    Parameters are never tuned on the test window they are judged on."""
    splits, start = [], train
    while start + 20 <= n_bars:
        splits.append((start, min(start + test, n_bars)))
        start += step
    return splits

def backtest_window(df, ticker, market, start, end, **kw):
    """Backtest only signals whose entry falls in [start, end) bars,
    with full prior history available point-in-time."""
    # signal_start=start: identical trades in-window, without rescanning
    # (and re-positioning through) all prior history every fold.
    full = backtest(df.iloc[:end], ticker, market, signal_start=start, **kw)
    lo = str(df.index[start].date()) if start < len(df) else "9999"
    detail = [t for t in full["detail"] if t["entry_day"] >= lo]
    return {"ticker": ticker, "window": [lo, str(df.index[end-1].date())],
            **trade_metrics(detail), "detail": detail}

def walk_forward(df, ticker, market, index_df=None, **kw):
    results = []
    for train_end, test_end in walk_forward_splits(len(df)):
        idx = index_df[index_df.index <= df.index[test_end-1]] \
            if index_df is not None else None
        results.append(backtest_window(df, ticker, market, train_end,
                                       test_end, index_df=idx, **kw))
    all_trades = [t for r in results for t in r["detail"]]
    return {"ticker": ticker, "folds": len(results),
            "aggregate": trade_metrics(all_trades),
            "fold_returns_pct": [r["total_return_pct"] for r in results],
            "detail": all_trades}

def portfolio_backtest(frames: dict, market: str, index_df=None, **kw):
    """Equal-weight across tickers: equity curve from sequential trade
    returns (approximation; overlapping positions not netted — documented
    limitation). Reports Sharpe/maxDD via core.metrics."""
    per_ticker, all_trades = {}, []
    for ticker, df in frames.items():
        r = backtest(df, ticker, market, index_df=index_df, **kw)
        per_ticker[ticker] = {k: r[k] for k in
                              ("trades", "win_rate", "total_return_pct")}
        all_trades += r["detail"]
    all_trades.sort(key=lambda t: t["entry_day"])
    equity, curve = 100.0, [100.0]
    for t in all_trades:  # 10% notional per trade, rest cash
        equity *= (1 + 0.10 * t["return_pct"] / 100)
        curve.append(round(equity, 2))
    # Trade-level Sharpe: mean/std of trade returns, annualised by the
    # observed trade frequency (equity_metrics' 252 assumption does not
    # apply to a per-trade curve, so it is not used for Sharpe here).
    import math
    rets = [t["return_pct"] for t in all_trades]
    sharpe = None
    if len(rets) >= 3:
        mean = sum(rets) / len(rets)
        std = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        span_days = max(1, (pd.Timestamp(all_trades[-1]["entry_day"]) -
                            pd.Timestamp(all_trades[0]["entry_day"])).days)
        trades_per_year = len(rets) / (span_days / 365.25)
        sharpe = round(mean / std * math.sqrt(trades_per_year), 2) if std else None
    return {"market": market, "per_ticker": per_ticker,
            "aggregate": trade_metrics(all_trades),
            "equity": equity_metrics(curve), "equity_curve": curve,
            "sharpe_trades": sharpe, "detail": all_trades,
            "note": "10% notional/trade sequential approximation; "
                    "fundamental score fixed (no PIT fundamentals in v1)"}

def benchmarks(frames: dict, index_df, start_date: str) -> dict:
    """Buy-hold index + equal-weight universe close-to-close over window."""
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
