"""Runtime risk clamps (NOFX lesson: model proposes, runtime disposes).

Pure functions, no network, no LLM. Every clamp here is outside the reach of
any agent/debate layer: agents may argue, these decide position size and
whether a paper entry is allowed at all. There is deliberately no broker
order function in this codebase.
"""
import math
from dataclasses import dataclass, field

@dataclass
class RiskDecision:
    allowed: bool
    quantity: int = 0
    position_value: float = 0.0
    risk_amount: float = 0.0
    reasons: list = field(default_factory=list)

def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False

def position_size(capital, entry, stop_loss, risk_pct=1.0, max_position_pct=15.0):
    """Quantity so that (entry-stop)*qty == risk_pct% of capital, capped by
    max_position_pct% of capital in notional. Whole shares only."""
    # Fail closed: NaN comparisons are all False, so a NaN capital used to
    # crash int() and a zero/negative stop was silently accepted as valid.
    if not all(_finite(v) for v in (capital, entry, stop_loss,
                                     risk_pct, max_position_pct)) \
            or capital <= 0 or entry <= 0 or stop_loss <= 0 \
            or stop_loss >= entry or risk_pct <= 0 or max_position_pct <= 0:
        return RiskDecision(False, reasons=["invalid_entry_or_stop"])
    risk_budget = capital * risk_pct / 100.0
    per_share_risk = entry - stop_loss
    qty_by_risk = int(risk_budget // per_share_risk)
    qty_by_notional = int((capital * max_position_pct / 100.0) // entry)
    qty = max(0, min(qty_by_risk, qty_by_notional))
    if qty == 0:
        return RiskDecision(False, reasons=["position_too_small_for_risk_budget"])
    return RiskDecision(True, qty, round(qty * entry, 2),
                        round(qty * per_share_risk, 2))

def exposure_check(positions, capital, new_value, sector, max_gross_pct=90.0,
                   max_sector_pct=25.0, max_positions=10):
    """positions: list of dicts {ticker, sector, value}. Returns reasons []."""
    # Fail closed: invalid capital/new_value used to skip every cap check
    # and return no reasons, i.e. silently allow the entry.
    if not _finite(capital) or capital <= 0 \
            or not _finite(new_value) or new_value < 0:
        return ["invalid_capital_or_value"]
    reasons = []
    gross = sum(p["value"] for p in positions) + new_value
    if gross / capital * 100 > max_gross_pct:
        reasons.append("gross_exposure_cap")
    sector_value = sum(p["value"] for p in positions
                       if p.get("sector") == sector) + new_value
    if sector and sector_value / capital * 100 > max_sector_pct:
        reasons.append("sector_cap")
    if len(positions) >= max_positions:
        reasons.append("max_positions")
    return reasons

def drawdown_state(equity_curve, halt_pct=15.0, reset_pct=5.0):
    """Halt/reset hysteresis (Phase 1): halt at drawdown >= halt_pct,
    stay halted until drawdown recovers to <= reset_pct. Scanned in
    order: recovered breaches do not halt forever; partial recovery
    (15% -> 10%) still halts."""
    vals = [float(v) for v in (equity_curve or []) if _finite(v) and float(v) > 0]
    if not vals:
        return {"peak": 0, "current": 0, "drawdown_pct": 0.0, "halted": False, "reset_pct": reset_pct}
    peak, halted = vals[0], False
    for v in vals:
        peak = max(peak, v)
        dd = (peak - v) / peak * 100 if peak > 0 else 0.0
        if dd >= halt_pct:
            halted = True
        elif halted and dd <= reset_pct:
            halted = False
    current = vals[-1]
    dd = (peak - current) / peak * 100 if peak > 0 else 0.0
    return {"peak": peak, "current": current, "drawdown_pct": round(dd, 2),
            "halted": halted, "reset_pct": reset_pct}

def daily_loss_halt(day_start_equity, current_equity, max_daily_loss_pct=3.0):
    if not _finite(day_start_equity) or not _finite(current_equity) or day_start_equity <= 0:
        return True  # corrupt equity fails closed
    return (day_start_equity - current_equity) / day_start_equity * 100 \
        >= max_daily_loss_pct

def correlation(a, b):
    """Pearson correlation of two equal-length return series; 0 if degenerate."""
    n = min(len(a), len(b))
    if n < 10:
        return 0.0
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return round(num / den, 3) if den else 0.0

def correlation_check(new_returns, holdings_returns, cap=0.85):
    """Reject stacking near-duplicate bets. holdings_returns: {ticker: [rets]}"""
    reasons, corrs = [], {}
    for ticker, rets in holdings_returns.items():
        c = correlation(new_returns, rets)
        corrs[ticker] = c
        if c > cap:
            reasons.append(f"correlation_cap:{ticker}:{c}")
    return reasons, corrs

def kelly_fraction(win_rate, avg_win, avg_loss, cap=0.10):
    """Fractional Kelly, hard-capped. Research input only; the 1% rule governs."""
    if avg_loss <= 0 or win_rate <= 0:
        return 0.0
    b = avg_win / avg_loss
    f = win_rate - (1 - win_rate) / b
    return round(max(0.0, min(cap, f / 2)), 4)  # half-Kelly, capped

def daily_risk_budget(opened_today, capital, new_risk_amount,
                      max_daily_risk_pct=2.0, max_new_positions=3):
    """Day-trader-skill trader-risk/budget lesson, swing version: cap
    total new risk taken in one day and new positions per day, so a
    500-stock scan cannot open 60 correlated bets in one morning.
    opened_today: list of risk amounts already taken today."""
    reasons = []
    if len(opened_today) >= max_new_positions:
        reasons.append("max_new_positions_per_day")
    if not _finite(capital) or capital <= 0 \
            or not _finite(new_risk_amount) or new_risk_amount < 0:
        reasons.append("invalid_capital_or_value")
    elif (sum(opened_today) + new_risk_amount) \
            / capital * 100 > max_daily_risk_pct:
        reasons.append("daily_risk_budget")
    return reasons

def cooldown_check(closed_stops, ticker, as_of_date, cooldown_days=5):
    """Freqtrade CooldownPeriod protection: block re-entry into a ticker
    for `cooldown_days` calendar days after a stop-loss exit.
    closed_stops: list of dicts {ticker, closed_date (YYYY-MM-DD)}."""
    import datetime as _dt
    today = (_dt.date.fromisoformat(str(as_of_date)[:10])
             if as_of_date else _dt.date.today())
    for row in closed_stops or []:
        if row.get("ticker") != ticker or not row.get("closed_date"):
            continue
        try:
            closed = _dt.date.fromisoformat(str(row["closed_date"])[:10])
        except ValueError:
            continue
        if 0 <= (today - closed).days < cooldown_days:
            return [f"cooldown_after_stop:{ticker}:{(today - closed).days}d"]
    return []

def stoploss_guard(closed_stops, as_of_date, max_stops=3, lookback_days=10):
    """Freqtrade StoplossGuard circuit breaker: pause new entries if
    >= max_stops stop-outs occurred within lookback_days."""
    import datetime as _dt
    today = (_dt.date.fromisoformat(str(as_of_date)[:10])
             if as_of_date else _dt.date.today())
    recent = 0
    for row in closed_stops or []:
        cd = row.get("closed_date")
        if not cd:
            continue
        try:
            closed = _dt.date.fromisoformat(str(cd)[:10])
        except ValueError:
            continue
        if 0 <= (today - closed).days <= lookback_days:
            recent += 1
    if recent >= max_stops:
        return [f"stoploss_guard:{recent}_in_{lookback_days}d"]
    return []

def sort_actions(actions):
    """NOFX execution priority: exits/closes (0) -> entries (1) -> holds (2)."""
    rank = {"EXIT": 0, "CLOSE": 0, "SELL": 0, "BUY": 1, "HOLD": 2}
    return sorted(actions, key=lambda a: rank.get(
        (a.get("action") or "HOLD").upper(), 2))
