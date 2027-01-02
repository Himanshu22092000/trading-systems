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
from .indicators import (ema, rsi, atr, technical_score, fundamental_score,
                         is_circuit_hit)
from .factors import factor_score
from .engine import Scores, Candidate, signal

# Phase 1 cost parity: values come from config.py, identical to paper
# fills. FEES = round-trip fees + FX (US incl. 0.60% FX buffer);
# SLIPPAGE = per side. Totals: IN 0.42% RT, US 0.85% RT.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS as _MARKETS, RISK as _RISK, EXIT as _EXIT
SLIPPAGE = {k: v.slippage for k, v in _MARKETS.items()}
FEES = {k: v.fee_round_trip + v.fx_round_trip for k, v in _MARKETS.items()}
_LEGACY_SLIPPAGE, _LEGACY_FEES = 0.0015, {"IN": 0.0012, "US": 0.0005}
INDIA_F_PROXY = 60.0  # neutral, labelled: no free PIT fundamentals for IN

# ---- point-in-time fundamental score provider ---------------------------
_f_cache = {}
def pit_fundamentals(ticker: str, market: str, as_of: str,
                     india_f_mode: str = "proxy"):
    """(score, red_flags, fund_dict). US: EDGAR facts filed <= as_of.
    India: 'proxy' = neutral 60 (default); 'pit_lagged' = Yahoo annual
    statements usable 60d after period-end (approx PIT, ~5y coverage,
    restatement risk — see core.data.india_fundamentals_as_of)."""
    if market != "US":
        if india_f_mode != "pit_lagged":
            return INDIA_F_PROXY, [], {}
        key = (ticker, as_of[:7], "in")
        if key in _f_cache:
            return _f_cache[key]
        try:
            from .data import india_fundamentals_as_of, india_statements
            skey = ("in_stmt", ticker)
            if skey not in _f_cache:
                _f_cache[skey] = india_statements(ticker)
            fund = india_fundamentals_as_of(ticker, as_of,
                                            statements=_f_cache[skey])
            if all(fund.get(k) is None for k in
                   ("returnOnEquity", "profitMargins", "revenueGrowth")):
                out = (INDIA_F_PROXY, [], {})  # no statement yet: proxy
            else:
                score, flags = fundamental_score(fund)
                out = (score, flags, fund)
        except Exception:
            out = (INDIA_F_PROXY, [], {})
        _f_cache[key] = out
        return out
    key = (ticker, as_of[:7])  # monthly granularity: filings are quarterly
    if key in _f_cache:
        return _f_cache[key]
    try:
        from .data import fundamentals_as_of, edgar_facts
        if ticker not in _f_cache:
            _f_cache[ticker] = edgar_facts(ticker)  # parse once, reuse
        fund = fundamentals_as_of(ticker, market, as_of,
                                  facts=_f_cache[ticker])
        score, flags = fundamental_score(fund)
        out = (score, flags, fund)
    except Exception:
        out = (50.0, [], {})  # unknown: 50 < 55 gate blocks. deliberate
    _f_cache[key] = out
    return out

def pit_fundamental_score(ticker: str, market: str, as_of: str):
    score, flags, _ = pit_fundamentals(ticker, market, as_of)
    return score, flags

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

def _factors_at(p: dict, i: int) -> dict:
    return {"momentum_60d": float(p["mom60"].iloc[i] or 0),
            "momentum_20d": float(p["mom20"].iloc[i] or 0),
            "distance_52w_high": float(p["dist52"].iloc[i] or 0),
            "volatility_20d": float(p["vol20"].iloc[i] or 0),
            "volume_trend": float(p["vol_trend"].iloc[i] or 1)}

def _t_score(p: dict, i: int, t: dict, factor_mode: str = "live") -> float:
    """Live technical analyst blend: 0.6 indicator + 0.4 factor.
    factor_mode variants exist for negative-IC evidence tests."""
    if factor_mode == "indicator_only":
        return technical_score(t)
    fac = _factors_at(p, i)
    if factor_mode == "factor_only":
        return factor_score(fac)
    return 0.6 * technical_score(t) + 0.4 * factor_score(fac, factor_mode)

def hist_confidence(f_score: float, t_score: float,
                    debate_modifier: float = 0.0) -> int:
    """N/S unavailable in history: renormalise 35F/30T -> 54/46,
    same divergence penalty and confidence cap as live. debate_modifier is
    the live bull/bear tilt (committee-anchored); 0 = pre-swarm v2."""
    # Parity with live engine.confidence: non-finite fails closed at 0
    # (NaN debate_modifier used to clamp to +10 here too). Bool/string
    # scores crashed or read as numbers; scores outside 0-100 are
    # corrupt, not evidence (1000/1000 faked capped confidence).
    def _score(v):
        return (isinstance(v, (int, float)) and not isinstance(v, bool)
                and math.isfinite(v) and 0 <= v <= 100)
    if not (_score(f_score) and _score(t_score)
            and isinstance(debate_modifier, (int, float))
            and not isinstance(debate_modifier, bool)
            and math.isfinite(debate_modifier)):
        return 0
    raw = 0.54 * f_score + 0.46 * t_score
    div = abs(t_score - f_score)
    if div > 35:
        raw -= 0.30 * (div - 35)
    raw += max(-10.0, min(10.0, debate_modifier))
    return max(0, min(_RISK.confidence_cap, round(raw)))

def _swarm_check(ticker, f_score, t_score, flags, fund, fac):
    """Historical swarm quorum (live parity): analyst votes F/T only
    (news/sentiment ABSTAIN — no archive), persona committee on PIT
    fund dict, debate vote from committee-anchored modifier exactly as
    agents.debate computes it from F/T. Returns (quorum_met, modifier,
    consensus). Note IN proxy fund={} can never pass persona quorum
    (no persona can vote BUY) — that is a data limit, not a rule bug."""
    from .personas import committee
    from .swarm import analyst_votes, persona_votes, consensus, abstain
    reports = {
        "fundamentals": {"agent": "fundamentals", "score": f_score,
                         "evidence": [], "red_flags": flags},
        "technical": {"agent": "technical", "score": t_score,
                      "evidence": [], "red_flags": []},
    }
    com = committee(fund or {}, f_score, fac)
    bull = max(0.0, (f_score + t_score) / 2 - 50)
    bear = max(0.0, 50 - (f_score + t_score) / 2) + 8 * len(flags)
    modifier = round(max(-10.0, min(10.0,
                       com["debate_modifier"] + (bull - bear) / 12.0)), 1)
    verdict = "bull" if modifier > 2 else "bear" if modifier < -2 else "split"
    from .swarm import debate_vote
    votes = (analyst_votes(reports, ticker)
             + [abstain("news", "analyst", ticker, "no historical archive"),
                abstain("sentiment", "analyst", ticker, "no historical archive")]
             + persona_votes(com, ticker)
             + [debate_vote({"verdict": verdict,
                             "debate_modifier": modifier}, ticker)])
    cons = consensus(votes, veto_reasons=[])
    return cons["quorum_met"], modifier, cons

def backtest(df: pd.DataFrame, ticker: str, market: str,
             fundamental_score: float = None, hold_days: int = 120,
             index_df: pd.DataFrame = None, signal_start=None,
             cost_mult: float = 1.0, legacy: bool = False,
             entry_conf: int = 65, breakout_zone: bool = False,
             max_extension: float = 0.08, trail_atr: float = 4.0,
             trail_activate_r: float = 0.0, regime_filter: bool = True,
             scan_step: int = 1, swarm: bool = False,
             factor_mode: str = "live", stop_mode: str = "live_support",
             target_r_floor: float = 2.0, target_r_cap: float = None,
             regime_ema: int = 50, require_above_ema50: bool = True,
             india_f_mode: str = "pit_lagged",
             exit_variant: str = None, time_stop_bars: int = None,
             thesis_exit: bool = None) -> dict:
    """Options exist for walk-forward variant evidence; defaults are the
    merged v3 system (25 Dec 2026: PR#1 uncapped trailing exit 120d +
    local dividend-adjusted bars, daily scan, live-support stop parity,
    India lagged-annual fundamentals, no distance-52w factor term;
    trail width chosen by merged backtest, docs/BACKTEST.md).
    legacy=True = v1 exactly (F=70, N=S=50, conf>=72, breakout-zone,
    raw technical score, 2ATR trail, 5-bar scan, atr2 stop, 3R cap)."""
    # Corrupt cost multiplier fails closed: negative cost_mult turned
    # slippage/fees into a rebate (fake profit), NaN poisoned every
    # return, inf gave -inf. 0 (zero-cost stress) stays legitimate.
    try:
        cost_mult = float(cost_mult)
    except (TypeError, ValueError):
        raise ValueError(f"invalid cost_mult: {cost_mult!r}")
    if not math.isfinite(cost_mult) or cost_mult < 0:
        raise ValueError(f"invalid cost_mult: {cost_mult!r}")
    # Corrupt params fail closed: scan_step<=0 looped forever,
    # hold_days<=0 exited before entry and rewound the scan, bool
    # entry_conf read as a 1-point bar, inflated fundamental_score
    # faked the fundamental gate, NaN max_extension/trail_atr
    # silently disabled their filters, unknown modes ran a different
    # system than the result label claimed.
    def _pos_int(v):
        return isinstance(v, int) and not isinstance(v, bool) and v > 0
    def _real(v, lo=None, hi=None):
        return (isinstance(v, (int, float)) and not isinstance(v, bool)
                and math.isfinite(v)
                and (lo is None or v >= lo) and (hi is None or v <= hi))
    bad = (
        market not in _MARKETS
        or not _pos_int(scan_step) or not _pos_int(hold_days)
        or not _pos_int(regime_ema)
        or not _real(entry_conf, 0, 100)
        or not (fundamental_score is None
                or _real(fundamental_score, 0, 100))
        or not (max_extension is None or _real(max_extension, 0))
        or not _real(trail_atr, 0) or not _real(trail_activate_r, 0)
        or not _real(target_r_floor, 0)
        or not (target_r_cap is None
                or (_real(target_r_cap, 0)
                    and target_r_cap >= target_r_floor))
        or not (time_stop_bars is None
                or (isinstance(time_stop_bars, int)
                    and not isinstance(time_stop_bars, bool)
                    and time_stop_bars >= 0))
        or not (signal_start is None or isinstance(signal_start, str)
                or (isinstance(signal_start, int)
                    and not isinstance(signal_start, bool)
                    and signal_start >= 0))
        or factor_mode not in ("live", "indicator_only", "factor_only",
                               "with_dist52", "no_momentum")
        or stop_mode not in ("live_support", "atr2")
        or india_f_mode not in ("pit_lagged", "proxy")
        or not (exit_variant is None
                or exit_variant in ("trail_only", "full_target",
                                    "partial")))
    if bad:
        raise ValueError("invalid backtest parameters")
    if legacy:
        fundamental_score, entry_conf, breakout_zone = 70, 72, True
        max_extension, trail_atr, hold_days = None, 2.0, 60
        target_r_cap = 3.0
        scan_step, stop_mode, factor_mode = 5, "atr2", "with_dist52"
        india_f_mode, swarm = "proxy", False
    p = _precompute(df)
    idx_ema = ema(index_df.Close, regime_ema) if index_df is not None else None
    trades = []
    i = 200
    if signal_start is not None:
        i = max(i, int(df.index.searchsorted(signal_start))
                if isinstance(signal_start, str) else int(signal_start))
    variant = "trail_only" if legacy else (exit_variant or _EXIT.variant)
    if thesis_exit is None: thesis_exit = _EXIT.thesis_ema50_exit
    ts_bars = _EXIT.time_stop_bars if time_stop_bars is None else time_stop_bars
    while i < len(df) - 1:
        t = _tech_at(p, i)
        if any(math.isnan(x) for x in t.values()):
            i += scan_step; continue
        # ADTV-bucketed slippage parity with paper (config.py buckets);
        # legacy keeps flat v1 slippage for reproducibility.
        slip = (_LEGACY_SLIPPAGE if legacy else
                _MARKETS[market].slippage_for(t["adtv"])) * cost_mult
        from .execution import entry_fill, trader_levels
        entry = entry_fill(float(df.Open.iloc[i + 1]), slip)
        if stop_mode == "live_support":
            stop, live_target, risk = trader_levels(
                entry, t["atr"], t["support"], t["resistance"])
        else:
            stop = entry - 2 * t["atr"]; risk = entry - stop
            live_target = min(max(t["resistance"], entry + 2 * risk),
                              entry + 3 * risk)
        if variant == "full_target" and target_r_cap is None:
            target = entry + _EXIT.full_target_r * risk
        elif target_r_cap is None:
            target = float("inf")  # trail decides exit
        else:
            target = min(max(t["resistance"],
                             entry + target_r_floor * risk),
                         entry + target_r_cap * risk)
        if legacy:
            conf = signal(Candidate(ticker, market, entry, target, stop,
                                    adtv=t["adtv"]),
                          Scores(70, technical_score(t), 50, 50))["confidence"]
            f_score, t_score, flags = 70, technical_score(t), []
            gates_ok = conf >= entry_conf
        else:
            t_score = _t_score(p, i, t, factor_mode)
            if fundamental_score is not None:
                f_score, flags, fund = fundamental_score, [], {}
            else:
                f_score, flags, fund = pit_fundamentals(
                    ticker, market, str(df.index[i].date()),
                    india_f_mode=india_f_mode)
            swarm_ok, debate_mod = True, 0.0
            if swarm:
                swarm_ok, debate_mod, _cons = _swarm_check(
                    ticker, f_score, t_score, flags, fund,
                    _factors_at(p, i))
            conf = hist_confidence(f_score, t_score,
                                   debate_mod if swarm else 0.0)
            rr = (live_target - entry) / risk if risk > 0 else 0
            liquid = (t["adtv"] >= _MARKETS[market].min_adtv
                      and entry >= _MARKETS[market].min_price)
            gates_ok = (conf >= entry_conf and f_score >= _RISK.min_fundamental
                        and not flags and liquid and rr >= _RISK.min_risk_reward
                        and swarm_ok
                        and not is_circuit_hit(df.iloc[:i + 1]))
        regime_ok = True
        if regime_filter and index_df is not None:
            pos = index_df.index.searchsorted(df.index[i], side="right") - 1
            if pos > regime_ema:
                regime_ok = float(index_df.Close.iloc[pos]) > \
                    float(idx_ema.iloc[pos])
        extended = (max_extension is not None
                    and t["price"] > t["ema20"] * (1 + max_extension))
        if (not gates_ok
                or (require_above_ema50 and t["price"] < t["ema50"])
                or not regime_ok
                or extended
                or (breakout_zone and t["price"] < 0.95 * t["resistance"])):
            i += scan_step; continue
        exit_price, exit_day, reason = None, None, "time"
        trail, risk = stop, entry - stop
        partial_done, partial_ret, remaining = False, 0.0, 1.0
        fee = (_LEGACY_FEES[market] if legacy else FEES[market]) * cost_mult
        from .execution import evaluate_exit_bar, bar_from_row
        for j in range(i + 1, min(i + 1 + hold_days, len(df))):
            # Shared execution contract (core/execution.py): daily-bar
            # OHLC, stop-first, gap-through=min(open,stop). Thesis
            # red-flag/news is paper-only (no PIT archive); EMA50
            # thesis + time-stop off in legacy, as before.
            dec = evaluate_exit_bar(
                {"entry": entry, "stop_loss": trail,
                 "initial_stop": stop, "target": live_target,
                 "atr": t["atr"], "variant": variant,
                 "partial_done": partial_done},
                bar_from_row(df.iloc[j]),
                {"bars_held": j - i,
                 "ema50": float(p["ema50"].iloc[j]),
                 "thesis_ema50": bool(thesis_exit and not legacy),
                 "time_stop_bars": 0 if legacy else ts_bars,
                 "trail_atr": trail_atr,
                 "trail_activate_r": trail_activate_r,
                 "target_price": target})
            act = dec["action"]
            if act == "partial_target":
                pfill = dec["raw_price"] * (1 - slip)
                partial_ret = _EXIT.partial_frac * (pfill / entry - 1)
                remaining = 1 - _EXIT.partial_frac
                partial_done = True
                trail = dec["new_stop"]
                continue
            if act != "none":
                exit_price, exit_day, reason = dec["raw_price"], j, act
                break
            trail = dec["new_stop"]
        if exit_price is None:
            exit_day = min(i + hold_days, len(df) - 1)
            exit_price = float(df.Close.iloc[exit_day])
        ret = partial_ret + remaining * (exit_price * (1 - slip) / entry - 1) - fee
        trades.append({"ticker": ticker,
                       "entry_day": str(df.index[i + 1].date()),
                       "exit_day": str(df.index[exit_day].date()),
                       "entry": round(entry, 2), "exit": round(exit_price, 2),
                       "stop": round(stop, 2),
                       "target": round(live_target if not legacy else target, 2),
                       "rr": round(rr, 3) if not legacy else None,
                       "reason": reason, "return_pct": round(ret * 100, 2),
                       "confidence": conf, "f_score": round(f_score, 1),
                       "t_score": round(t_score, 1),
                       "hold_bars": exit_day - i,
                       "cost_pct": round((2 * slip + fee) * 100, 3),
                       "slippage_pct": round(slip * 100, 3),
                       "adtv": round(t["adtv"], 0),
                       "exit_variant": variant,
                       "partial_booked": partial_done,
                       "fill_rule": "T_close->T+1_open+adtv_slip",
                       "earnings_near_filing_cf": (
                           __import__("core.fundamentals_parity",
                                      fromlist=["entry_near_filing"])
                           .entry_near_filing(
                               ticker, str(df.index[i + 1].date()))
                           if market == "US" and not legacy else None)})
        i = exit_day + 1
    wins = [t for t in trades if t["return_pct"] > 0]
    return {"ticker": ticker, "trades": len(trades),
            "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else None,
            "total_return_pct": round(sum(t["return_pct"] for t in trades), 2),
            "detail": trades}


# ---- walk-forward + portfolio-level evaluation (Jansen / FreqAI discipline)
from .metrics import trade_metrics, equity_metrics

def walk_forward_splits(n_bars, train=252, test=63, step=63):
    # step<=0 looped forever; corrupt sizes crashed or made empty folds.
    if not (isinstance(n_bars, int) and not isinstance(n_bars, bool)
            and n_bars >= 0
            and all(isinstance(v, int) and not isinstance(v, bool)
                    and v > 0 for v in (train, test, step))):
        raise ValueError("invalid walk_forward_splits parameters")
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
                     max_positions: int = 9, sizing_mode: str = "fixed",
                     risk_pct: float = 1.0, max_position_pct: float = 15.0,
                     sector_map: dict = None, max_sector_pct: float = None,
                     max_new_per_day: int = None,
                     dd_halt_pct: float = None,
                     sizing_equity_cap: float = None,
                     live_clamps: bool = False,
                     turbulence_blocked: dict = None) -> dict:
    """Real concurrent-position equity curve: 10% of equity per position
    (PM-style, max 9 concurrent = 90% gross cap), daily mark-to-market
    on closes, cash drag + exposure reported. Trades beyond the
    concurrency cap are skipped (counted), as the live PM would.
    sizing_mode='risk' = live PM parity: notional so stop-loss risk =
    risk_pct% of equity, capped at max_position_pct% notional.
    Optional live clamps: sector cap, max new/day, drawdown halt."""
    days = pd.bdate_range(start_date, end_date)
    closes = {tk: df.Close for tk, df in frames.items()}
    cash, positions, curve, exposure = 100.0, [], [], []
    pending = sorted(trades, key=lambda t: t["entry_day"])
    skipped = 0
    taken = []  # Phase 4: trades actually opened after caps
    # DD halt: SAME state machine as paper (core.risk.DrawdownHalt),
    # incl. cooling-off rebase -- flat equity after a halt can never
    # recover to the reset line, so the old inline rule locked out
    # entries permanently (US sim: no taken trades after 2022).
    from .risk import DrawdownHalt
    dd_trackers = []
    if dd_halt_pct is not None:
        dd_trackers.append(DrawdownHalt(
            dd_halt_pct, _RISK.drawdown_reset_pct,
            _RISK.drawdown_rebase_days))
    if live_clamps:
        dd_trackers.append(DrawdownHalt(
            _RISK.max_drawdown_halt_pct, _RISK.drawdown_reset_pct,
            _RISK.drawdown_rebase_days))
    for t in dd_trackers:
        t.update(100.0)  # starting capital is the initial peak
    # Live-clamp state (parity with core/portfolio.py consider_signal)
    prev_equity = None
    closed_stops = []  # {ticker, closed_date} for cooldown/guard
    rets = {tk: df.Close.pct_change() for tk, df in frames.items()}
    for day in days:
        ds = str(day.date())
        still = []
        for pos in positions:
            if pos["exit_day"] <= ds:
                cash += pos["notional"] * (1 + pos["return_pct"] / 100)
                if pos.get("reason") == "stop":
                    closed_stops.append({"ticker": pos["ticker"],
                                         "closed_date": pos["exit_day"]})
            else:
                still.append(pos)
        positions = still
        equity_now = cash + sum(
            pos["notional"] * float(closes[pos["ticker"]].asof(day))
            / pos["entry"] for pos in positions
            if pos["ticker"] in closes
            and not pd.isna(closes[pos["ticker"]].asof(day)))
        halted = any(t.update(equity_now, ds)["halted"]
                     for t in dd_trackers)
        if live_clamps:
            # daily-loss halt vs previous day equity
            if prev_equity and prev_equity > 0 and \
                    (prev_equity - equity_now) / prev_equity * 100 \
                    >= _RISK.max_daily_loss_pct:
                halted = True
        opened_today = 0; risk_today = 0.0
        while pending and pending[0]["entry_day"] <= ds:
            tr = pending.pop(0)
            if turbulence_blocked and turbulence_blocked.get(
                    tr["entry_day"]):
                skipped += 1; continue
            if len(positions) >= max_positions or halted:
                skipped += 1; continue
            if max_new_per_day is not None \
                    and opened_today >= max_new_per_day:
                skipped += 1; continue
            # Paper sizing-equity cap parity: sizing on min(equity,
            # virtual capital); sim capital is 100 units.
            sizing_eq = (min(equity_now, sizing_equity_cap)
                         if sizing_equity_cap else equity_now)
            if sizing_mode == "risk" and tr.get("stop") \
                    and tr["entry"] > tr["stop"]:
                stop_frac = (tr["entry"] - tr["stop"]) / tr["entry"]
                notional = min(sizing_eq * max_position_pct / 100,
                               sizing_eq * risk_pct / 100 / stop_frac)
            else:
                notional = sizing_eq * position_pct / 100
                stop_frac = None
            notional = min(cash, notional)
            if live_clamps:
                from .risk import cooldown_check, stoploss_guard
                if cooldown_check(closed_stops, tr["ticker"], ds) or \
                        stoploss_guard(closed_stops, ds):
                    skipped += 1; continue
                # daily risk budget: new risk today <=2% sizing equity
                new_risk = notional * (stop_frac or risk_pct / 100)
                if sizing_eq > 0 and (risk_today + new_risk) \
                        / sizing_eq * 100 > _RISK.max_daily_risk_pct:
                    skipped += 1; continue
                # gross exposure cap 90%
                gross = sum(p["notional"] for p in positions)
                if equity_now > 0 and (gross + notional) \
                        / equity_now * 100 > 90.0:
                    skipped += 1; continue
                # correlation cap: avg corr vs held >0.85 rejects
                if positions and tr["ticker"] in rets:
                    cs = []
                    for p_ in positions:
                        if p_["ticker"] in rets:
                            a = rets[tr["ticker"]].loc[:day].tail(60)
                            b = rets[p_["ticker"]].loc[:day].tail(60)
                            j = pd.concat([a, b], axis=1).dropna()
                            if len(j) >= 20 and j.iloc[:,0].std() > 0 \
                                    and j.iloc[:,1].std() > 0:
                                cs.append(float(j.iloc[:,0].corr(j.iloc[:,1])))
                    if cs and sum(cs) / len(cs) > _RISK.correlation_cap:
                        skipped += 1; continue
            if max_sector_pct is not None and sector_map:
                from .clamps import sector_cap_reason
                held_sec = [{"sector": sector_map.get(p["ticker"]),
                             "value": p["notional"]} for p in positions]
                if sector_cap_reason(held_sec, equity_now, notional,
                                     sector_map.get(tr["ticker"]),
                                     max_sector_pct):
                    skipped += 1; continue
            if notional <= 0:
                skipped += 1; continue
            cash -= notional
            opened_today += 1
            if live_clamps:
                risk_today += notional * (stop_frac or risk_pct / 100)
            positions.append({**tr, "notional": notional})
            taken.append(tr)
        mtm = cash + sum(
            pos["notional"] * float(closes[pos["ticker"]].asof(day))
            / pos["entry"] for pos in positions
            if pos["ticker"] in closes
            and not pd.isna(closes[pos["ticker"]].asof(day)))
        prev_equity = mtm
        curve.append(round(mtm, 3))
        exposure.append((mtm - cash) / mtm * 100 if mtm else 0)
    return {"curve": curve, "curve_dates": [str(d.date()) for d in days],
            "exposure_curve": exposure,
            "metrics": equity_metrics(curve),
            "avg_exposure_pct": round(float(np.mean(exposure)), 1) if exposure else None,
            "skipped_concurrency_cap": skipped,
            "dd_halt_rebases": sum(t.rebases for t in dd_trackers),
            "taken_trades": taken,
            "position_pct": position_pct, "max_positions": max_positions}

_EQUITY_KW = ("position_pct", "max_positions", "sizing_mode", "risk_pct",
              "max_position_pct", "sector_map", "max_sector_pct",
              "max_new_per_day", "dd_halt_pct", "sizing_equity_cap",
              "live_clamps", "turbulence_blocked")

def portfolio_backtest(frames: dict, market: str, index_df=None,
                       signal_start=None, **kw):
    eq_kw = {k: kw.pop(k) for k in list(kw) if k in _EQUITY_KW}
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
    eq = portfolio_equity(frames, all_trades, start, end, **eq_kw) if start else \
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
