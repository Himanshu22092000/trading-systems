"""Performance metrics for backtests and paper equity curves.
All functions take plain lists of trade return % or equity values."""
import math

def _real(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and math.isfinite(x)

def trade_metrics(trades: list) -> dict:
    # Non-finite return_pct is a corrupt record, not a trade: NaN would
    # poison every aggregate and count as a loss (NaN <= 0 is False, so
    # it fell in neither bucket yet inflated the denominator).
    # Corrupt containers/rows are excluded, never crash the report:
    # trades=None/[None]/a dict crashed on .get, and a bool
    # return_pct counted as a +1% win.
    if not isinstance(trades, (list, tuple)):
        trades = []
    rets = [t["return_pct"] for t in trades
            if isinstance(t, dict) and _real(t.get("return_pct"))]
    if not rets:
        return {"trades": 0, "win_rate": None, "total_return_pct": 0.0,
                "avg_return_pct": None, "avg_win_pct": None,
                "avg_loss_pct": None, "profit_factor": None,
                "best_pct": None, "worst_pct": None, "expectancy_pct": None}
    wins = [r for r in rets if r > 0]; losses = [r for r in rets if r <= 0]
    gross_win, gross_loss = sum(wins), abs(sum(losses))
    return {
        "trades": len(rets),
        "win_rate": round(len(wins)/len(rets)*100, 1),
        "total_return_pct": round(sum(rets), 2),
        "avg_return_pct": round(sum(rets)/len(rets), 2),
        "avg_win_pct": round(sum(wins)/len(wins), 2) if wins else None,
        "avg_loss_pct": round(sum(losses)/len(losses), 2) if losses else None,
        "profit_factor": round(gross_win/gross_loss, 2) if gross_loss else None,
        "best_pct": round(max(rets), 2), "worst_pct": round(min(rets), 2),
        "expectancy_pct": round(sum(rets)/len(rets), 2),
    }

def equity_metrics(equity: list, periods_per_year: int = 252) -> dict:
    """Sharpe / Sortino / max drawdown / CAGR from an equity curve."""
    # Fail closed on corrupt curves: a NaN point gave sharpe=NaN and
    # max_drawdown=0 (hiding risk), a zero point crashed with
    # ZeroDivisionError, a negative end made CAGR complex. Equity
    # at/below zero is ruin — ratios are undefined, report None.
    if (not isinstance(equity, (list, tuple)) or len(equity) < 3
            or not (_real(periods_per_year) and periods_per_year > 0)
            or any(not _real(e) or e <= 0 for e in equity)):
        return {"sharpe": None, "sortino": None, "max_drawdown_pct": None,
                "total_return_pct": None}
    rets = [equity[i]/equity[i-1]-1 for i in range(1, len(equity))]
    mean = sum(rets)/len(rets)
    var = sum((r-mean)**2 for r in rets)/len(rets)
    std = math.sqrt(var)
    downside = [r for r in rets if r < 0]
    dstd = math.sqrt(sum(r*r for r in downside)/len(rets)) if downside else 0
    peak, max_dd = equity[0], 0.0
    for e in equity:
        peak = max(peak, e)
        max_dd = max(max_dd, (peak-e)/peak*100)
    years = len(rets)/periods_per_year
    cagr = ((equity[-1]/equity[0])**(1/years)-1)*100 if years > 0 else None
    return {
        "sharpe": round(mean/std*math.sqrt(periods_per_year), 2) if std else None,
        "sortino": round(mean/dstd*math.sqrt(periods_per_year), 2) if dstd else None,
        "max_drawdown_pct": round(max_dd, 2),
        "total_return_pct": round((equity[-1]/equity[0]-1)*100, 2),
        "cagr_pct": round(cagr, 2) if cagr is not None else None,
        "volatility_pct": round(std*math.sqrt(periods_per_year)*100, 2),
    }
