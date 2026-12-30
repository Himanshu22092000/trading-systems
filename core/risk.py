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
            or not _finite(new_value) or new_value < 0 \
            or not _finite(max_gross_pct) or max_gross_pct <= 0 \
            or not _finite(max_sector_pct) or max_sector_pct <= 0 \
            or not _finite(max_positions) or max_positions < 0:
        return ["invalid_capital_or_value"]
    # Fail closed: a NaN position value poisoned gross to NaN (cap never
    # binds) and a negative value offset real exposure.
    if any(not _finite(p.get("value")) or float(p["value"]) < 0
           for p in positions):
        return ["invalid_position_value"]
    reasons = []
    gross = sum(p["value"] for p in positions) + new_value
    if gross / capital * 100 > max_gross_pct:
        reasons.append("gross_exposure_cap")
    from .clamps import sector_cap_reason
    reasons += sector_cap_reason(positions, capital, new_value, sector,
                                 max_sector_pct)
    if len(positions) >= max_positions:
        reasons.append("max_positions")
    return reasons

def _parse_day(when):
    """ISO date/datetime (or date object) -> datetime.date, else None."""
    if when is None:
        return None
    try:
        import datetime as _dt
        if isinstance(when, _dt.datetime):
            return when.date()
        if isinstance(when, _dt.date):
            return when
        return _dt.date.fromisoformat(str(when)[:10])
    except (TypeError, ValueError):
        return None

class DrawdownHalt:
    """Shared drawdown-halt state machine (paper + backtest parity).

    Halt new entries at drawdown >= halt_pct from the active peak.
    Unhalt on recovery to <= reset_pct (hysteresis, Phase 1) OR after
    a cooling-off of `rebase_after_days`: the active peak is then
    rebased to current equity and entries may resume, with the next
    halt measured from the rebased peak.

    The rebase fixes the permanent lockout found 30 Dec 2026: once
    halted positions close, equity is flat, drawdown can never
    recover to reset_pct, and the old rule blocked entries forever
    (US sim took no trades after 2022). A time-based rebase is a
    structural circuit-breaker reset, not a tuned threshold: the
    halt still forces a full cooling-off month after a >=15% DD,
    and repeated episodes each need a fresh 15% fall to re-halt.
    `rebase_after_days=None` disables the rebase (ablation only;
    reproduces the old permanent lockout).

    Elapsed time is calendar days when dates are supplied, else
    observations (daily snapshots/bars). Invalid halt/reset config
    fails closed (halted). Corrupt equity points are ignored, as
    before; all-time peak/DD are reported separately so a rebase
    never hides the true drawdown from the all-time high.
    """
    def __init__(self, halt_pct=15.0, reset_pct=5.0,
                 rebase_after_days=30):
        self.halt_pct = halt_pct
        self.reset_pct = reset_pct
        self.rebase_after_days = (
            rebase_after_days if _finite(rebase_after_days)
            and float(rebase_after_days) > 0 else None)
        self.invalid = not (
            _finite(halt_pct) and _finite(reset_pct)
            and float(halt_pct) > 0
            and 0 <= float(reset_pct) < float(halt_pct))
        self.peak = 0.0            # active (possibly rebased) peak
        self.all_time_peak = 0.0
        self.current = 0.0
        self.halted = self.invalid
        self.rebases = 0
        self.last_rebase = None
        self.halt_since = None
        self._halt_day = None
        self._halt_index = None
        self._index = -1
        self._day = None

    def _elapsed(self):
        if self._day is not None and self._halt_day is not None:
            return (self._day - self._halt_day).days
        if self._halt_index is not None:
            return self._index - self._halt_index
        return 0

    def update(self, value, when=None):
        if not _finite(value) or float(value) <= 0:
            return self.state()
        v = float(value)
        self._index += 1
        self._day = _parse_day(when)
        self.current = v
        self.peak = max(self.peak, v)
        self.all_time_peak = max(self.all_time_peak, v)
        if self.invalid:
            self.halted = True
            return self.state()
        dd = (self.peak - v) / self.peak * 100 if self.peak > 0 else 0.0
        if not self.halted:
            if dd >= float(self.halt_pct):
                self.halted = True
                self.halt_since = str(self._day) if self._day else None
                self._halt_day = self._day
                self._halt_index = self._index
        elif dd <= float(self.reset_pct):
            self.halted = False
            self.halt_since = self._halt_day = self._halt_index = None
        elif self.rebase_after_days is not None \
                and self._elapsed() >= float(self.rebase_after_days):
            # Cooling-off served: rebase active peak, resume entries.
            self.peak = v
            self.halted = False
            self.rebases += 1
            self.last_rebase = str(self._day) if self._day else None
            self.halt_since = self._halt_day = self._halt_index = None
        return self.state()

    def state(self):
        dd = ((self.peak - self.current) / self.peak * 100
              if self.peak > 0 else 0.0)
        dd_all = ((self.all_time_peak - self.current)
                  / self.all_time_peak * 100
                  if self.all_time_peak > 0 else 0.0)
        return {"peak": self.peak, "current": self.current,
                "drawdown_pct": round(dd, 2),
                "all_time_peak": self.all_time_peak,
                "drawdown_from_all_time_pct": round(dd_all, 2),
                "halted": self.halted, "reset_pct": self.reset_pct,
                "halt_since": self.halt_since,
                "halted_days": self._elapsed() if self.halted else 0,
                "rebases": self.rebases,
                "last_rebase": self.last_rebase,
                "rebase_after_days": self.rebase_after_days}

def drawdown_state(equity_curve, halt_pct=15.0, reset_pct=5.0,
                   dates=None, rebase_after_days=30):
    """DrawdownHalt over a whole curve (see class docstring).
    `dates`, when given, aligns with equity_curve and makes the
    cooling-off calendar days; without it, observations count."""
    tracker = DrawdownHalt(halt_pct, reset_pct, rebase_after_days)
    vals = list(equity_curve or [])
    days = list(dates) if dates is not None else [None] * len(vals)
    for i, v in enumerate(vals):
        tracker.update(v, days[i] if i < len(days) else None)
    return tracker.state()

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
        # Fail closed: a NaN return made c NaN and NaN > cap is False,
        # so the cap never bound on corrupt data.
        if not _finite(c) or not _finite(cap):
            reasons.append(f"invalid_correlation:{ticker}")
        elif c > cap:
            reasons.append(f"correlation_cap:{ticker}:{c}")
    return reasons, corrs

def kelly_fraction(win_rate, avg_win, avg_loss, cap=0.10):
    """Fractional Kelly, hard-capped. Research input only; the 1% rule governs."""
    # Fail closed: min(cap, NaN) keeps cap, so any NaN/inf input used
    # to return the maximum fraction instead of 0.
    if not all(_finite(v) for v in (win_rate, avg_win, avg_loss, cap)) \
            or avg_loss <= 0 or avg_win <= 0 or not 0 < win_rate <= 1 \
            or cap <= 0:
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
    # Fail closed: a NaN already-taken amount poisoned the sum so the
    # budget comparison was False and never bound.
    if not _finite(capital) or capital <= 0 \
            or not _finite(new_risk_amount) or new_risk_amount < 0 \
            or not _finite(max_daily_risk_pct) or max_daily_risk_pct < 0 \
            or any(not _finite(v) or v < 0 for v in opened_today):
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
