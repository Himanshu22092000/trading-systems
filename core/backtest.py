"""Anti-look-ahead backtest + paper trading. Same execution logic both."""
import pandas as pd
from .indicators import technicals, technical_score
from .engine import Scores, Candidate, signal

SLIPPAGE = 0.0015
FEES = {"IN": 0.0012, "US": 0.0005}  # round-trip approx

def backtest(df: pd.DataFrame, ticker: str, market: str,
             fundamental_score: float = 70, hold_days: int = 60,
             index_df: pd.DataFrame = None) -> dict:
    """Signal at close of day T, fill at open T+1. SL before target same bar."""
    trades, i = [], 200
    while i < len(df) - 1:
        hist = df.iloc[:i+1]  # point-in-time slice only
        t = technicals(hist)
        entry = float(df.Open.iloc[i+1]) * (1 + SLIPPAGE)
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
        ret = (exit_price*(1-SLIPPAGE)/entry - 1) - FEES[market]
        trades.append({"entry_day": str(df.index[i+1].date()), "entry": round(entry,2),
                       "exit": round(exit_price,2), "reason": reason,
                       "return_pct": round(ret*100,2), "confidence": out["confidence"]})
        i = exit_day + 1
    wins = [t for t in trades if t["return_pct"] > 0]
    return {"ticker": ticker, "trades": len(trades),
            "win_rate": round(len(wins)/len(trades)*100,1) if trades else None,
            "total_return_pct": round(sum(t["return_pct"] for t in trades),2),
            "detail": trades}
