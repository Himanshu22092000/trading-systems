"""Phase 4 promotion gate (29 Dec 2026). Measurement only: this module
never tunes parameters and never trades. Gate criteria (user plan):
  1. Purged walk-forward OOS beats benchmark risk-adjusted, net of
     full ADTV costs/slippage (Sharpe AND total return vs index BH,
     same window).
  2. Max drawdown <= 8%.
  3. Profit factor >= 1.4 (OOS trades actually taken by the
     concurrent-position equity sim).
  4. Forward paper >= 20 closed REAL trades per market, positive
     expectancy (net_pnl / entry notional).
  5. Zero live/backtest parity gaps.
Any FAIL => not proven, not ready, validation freeze remains.
No parameter fitting occurs in any fold, so OOS selection is by
entry date inside purged test windows (train 504 / embargo 20 /
test 126 bars, core.evaluation.purged_walk_forward); indicator
warmup uses only past bars (backtest is point-in-time by
construction). Exits may cross a fold boundary; entry windows are
non-overlapping with a 20-bar embargo gap between them.
"""
import math, os, sqlite3, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS, RISK, EXIT, VALIDATION_FREEZE
from .evaluation import purged_walk_forward, deflated_sharpe
from .metrics import trade_metrics, equity_metrics

GATE = {"max_dd_pct": 8.0, "min_pf": 1.4, "min_closed_per_market": 20,
        "n_trials_dsr": 40}  # ~35-40 variants tried historically


def oos_folds(index_df, train=504, embargo=20, test=126):
    """Fold date windows from the index calendar."""
    folds = []
    for tr_end, te_start, te_end in purged_walk_forward(
            len(index_df), train=train, embargo=embargo, test=test):
        folds.append({
            "train_end": str(index_df.index[tr_end - 1].date()),
            "test_start": str(index_df.index[te_start].date()),
            "test_end": str(index_df.index[te_end - 1].date())})
    return folds


def select_oos_trades(trades, folds):
    """Trades whose ENTRY falls in a purged test window. Entry in
    train/embargo is excluded (purge); no look-ahead in selection."""
    out, per_fold = [], []
    for f in folds:
        ft = [t for t in trades
              if f["test_start"] <= t["entry_day"] <= f["test_end"]]
        per_fold.append({**f, **trade_metrics(ft)})
        out += ft
    return sorted(out, key=lambda t: t["entry_day"]), per_fold


def benchmark_metrics(index_df, start, end):
    w = index_df[(index_df.index >= start) & (index_df.index <= end)]
    if len(w) < 3:
        return {"total_return_pct": None, "sharpe": None,
                "max_drawdown_pct": None, "bars": len(w)}
    curve = (w.Close / float(w.Close.iloc[0]) * 100).tolist()
    return {**equity_metrics(curve), "bars": len(w),
            "start": str(w.index[0].date()), "end": str(w.index[-1].date())}


def dsr_from_curve(curve, n_trials=GATE["n_trials_dsr"]):
    # Corrupt curve (non-finite / zero / negative point) is undefined,
    # not DSR 0.0: a -5 or 0 point previously reported a real-looking
    # 0.0 instead of None.
    if not isinstance(curve, (list, tuple)) or any(
            isinstance(v, bool) or not isinstance(v, (int, float))
            or not math.isfinite(v) or v <= 0 for v in curve):
        return None
    rets = [curve[i] / curve[i - 1] - 1 for i in range(1, len(curve))]
    if len(rets) < 30:
        return None
    mu = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / len(rets))
    if sd <= 0:
        return None
    skew = sum(((r - mu) / sd) ** 3 for r in rets) / len(rets)
    kurt = sum(((r - mu) / sd) ** 4 for r in rets) / len(rets)
    return deflated_sharpe(mu / sd, n_trials, len(rets),
                           skew=skew, kurtosis=kurt)


def evaluate_market(frames, index_df, market):
    """Full OOS evaluation for one market on the given frames
    (core-20 in the gate run; caller states coverage limits)."""
    from .backtest import backtest, portfolio_equity
    folds = oos_folds(index_df)
    if not folds:
        return {"market": market, "error": "no folds"}
    start, end = folds[0]["test_start"], folds[-1]["test_end"]
    all_trades = []
    for tk, df in frames.items():
        r = backtest(df, tk, market, index_df=index_df,
                     signal_start=start)
        all_trades += r["detail"]
    oos, per_fold = select_oos_trades(all_trades, folds)
    from .clamps import cached_sector_map, turbulence_blocked_dates
    sector_map = cached_sector_map(list(frames))
    turb_blocked = turbulence_blocked_dates(frames)
    eq = portfolio_equity(
        frames, oos, start, end, sizing_mode="risk",
        sector_map=sector_map,
        max_sector_pct=MARKETS[market].max_sector_pct,
        turbulence_blocked=turb_blocked,
        risk_pct=RISK.risk_per_trade_pct,
        max_position_pct=MARKETS[market].max_position_pct,
        max_positions=MARKETS[market].max_positions,
        max_new_per_day=RISK.max_new_positions_per_day,
        sizing_equity_cap=100.0,  # paper virtual-capital cap parity
        live_clamps=True)  # gross/daily-risk/daily-loss/DD-reset/
        # cooldown/stoploss-guard/correlation (sector needs map)
    taken = eq.get("taken_trades", oos)
    bench = benchmark_metrics(index_df, start, end)
    strat = eq["metrics"]
    return {
        "market": market, "tickers": len(frames),
        "oos_window": [start, end], "folds": per_fold,
        "oos_trades_generated": len(oos),
        "oos_trades_taken": len(taken),
        "skipped_concurrency_cap": eq["skipped_concurrency_cap"],
        "dd_halt_rebases": eq.get("dd_halt_rebases"),
        "avg_exposure_pct": eq["avg_exposure_pct"],
        "trade_metrics_taken": trade_metrics(taken),
        "trade_metrics_generated": trade_metrics(oos),
        "strategy_equity": strat,
        "benchmark_index_bh": bench,
        "dsr_40trials": dsr_from_curve(eq["curve"]),
        "sector_map_coverage": f"{sum(1 for v in sector_map.values() if v)}/{len(sector_map)} current cached sectors (not PIT)",
        "turbulence_blocked_days": sum(1 for v in turb_blocked.values() if v),
        "earnings_counterfactual": earnings_counterfactual(oos),
        "baseline_risk": baseline_risk_metrics(eq, index_df),
        "beat_benchmark_risk_adjusted": bool(
            strat.get("sharpe") is not None
            and bench.get("sharpe") is not None
            and strat["sharpe"] > bench["sharpe"]
            and (strat.get("total_return_pct") or -1e9)
            >= (bench.get("total_return_pct") or 1e9)),
    }


def baseline_risk_metrics(eq, index_df):
    """Honest baseline extras: vol, beta vs index, Calmar, DD by
    year, time-in-market. Frozen rules; measurement only."""
    curve, dates = eq["curve"], eq.get("curve_dates") or []
    strat = eq["metrics"]
    out = {"volatility_pct": strat.get("volatility_pct"),
           "time_in_market_avg_exposure_pct": eq.get("avg_exposure_pct"),
           "calmar": (round(strat["cagr_pct"] / strat["max_drawdown_pct"], 3)
                      if strat.get("cagr_pct") is not None
                      and strat.get("max_drawdown_pct") else None)}
    # beta: daily strat returns vs index returns on curve dates
    try:
        import pandas as pd
        idx = index_df.Close
        pairs = []
        for i in range(1, len(curve)):
            d0, d1 = dates[i - 1], dates[i]
            v0, v1 = idx.asof(pd.Timestamp(d0)), idx.asof(pd.Timestamp(d1))
            if v0 and v1 and v0 == v0 and v1 == v1:
                pairs.append((curve[i] / curve[i - 1] - 1, v1 / v0 - 1))
        if len(pairs) > 30:
            ms = sum(a for a, _ in pairs) / len(pairs)
            mi = sum(b for _, b in pairs) / len(pairs)
            cov = sum((a - ms) * (b - mi) for a, b in pairs)
            var = sum((b - mi) ** 2 for _, b in pairs)
            out["beta_vs_index"] = round(cov / var, 3) if var else None
            out["beta_pairs"] = len(pairs)
    except Exception as e:
        out["beta_vs_index"] = None
        out["beta_error"] = type(e).__name__
    # max DD within each calendar year (peak reset per year, labelled)
    dd_by_year = {}
    for date, val in zip(dates, curve):
        y = date[:4]
        peak, dd = dd_by_year.get(y, (val, 0.0))
        peak = max(peak, val)
        dd = max(dd, (peak - val) / peak * 100 if peak else 0)
        dd_by_year[y] = (peak, dd)
    out["max_dd_by_year_pct"] = {y: round(dd, 2)
                                 for y, (_, dd) in sorted(dd_by_year.items())}
    return out

def earnings_counterfactual(trades):
    """Live earnings-48h veto effect, historical approx: US entries
    within 2d before an EDGAR 10-Q/K filing (cache only)."""
    near = [t for t in trades if t.get("earnings_near_filing_cf")]
    far = [t for t in trades
           if t.get("earnings_near_filing_cf") is False]
    unknown = [t for t in trades
               if t.get("earnings_near_filing_cf") is None]
    def agg(rows):
        return {"trades": len(rows), **trade_metrics(rows)} if rows else \
            {"trades": 0}
    return {"near_filing_would_veto": agg(near), "clear": agg(far),
            "unknown_no_edgar_cache": len(unknown),
            "note": "filing date proxies earnings announcement"}

def forward_paper(data_dir=None):
    """Closed REAL (shadow=0) paper trades per market. Shadow and
    signal statuses are reported separately and never counted."""
    base = data_dir or os.path.join(os.path.dirname(__file__), "..", "data")
    out = {}
    def num(v):
        return (not isinstance(v, bool)
                and isinstance(v, (int, float)) and math.isfinite(v))
    for market in ("IN", "US"):
        db = os.path.join(base, f"paper_{market.lower()}.db")
        empty = {"closed_real": 0, "open_real": 0,
                 "closed_shadow_not_counted": 0, "expectancy_pct": None,
                 "net_pnl_total": None, "position_columns": []}
        # Missing DB/table = no evidence, never a crash; plain connect
        # also CREATED the file, faking an existing empty book.
        if not os.path.isfile(db):
            out[market] = empty
            continue
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            c.row_factory = sqlite3.Row
            cols = {r[1] for r in c.execute(
                "PRAGMA table_info(positions)")}
            if not cols:
                c.close()
                out[market] = empty
                continue
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM positions WHERE shadow=0 "
                "AND status='closed'")]
            open_n = c.execute(
                "SELECT COUNT(*) FROM positions WHERE shadow=0 "
                "AND status='open'").fetchone()[0]
            shadow_closed = c.execute(
                "SELECT COUNT(*) FROM positions WHERE shadow=1 "
                "AND status='closed'").fetchone()[0]
            c.close()
        except sqlite3.Error:
            out[market] = empty
            continue
        rets, corrupt = [], 0
        for r in rows:
            if r.get("net_pnl") is not None:
                # Present-but-corrupt P&L is corrupt, not a cue to
                # fall back to exit/entry and hide it.
                if num(r["net_pnl"]) and num(r.get("qty")) \
                        and num(r.get("entry")) and r["qty"] \
                        and r["entry"]:
                    rets.append(
                        r["net_pnl"] / (r["qty"] * r["entry"]) * 100)
                else:
                    corrupt += 1
            elif num(r.get("exit")) and num(r.get("entry")) \
                    and r["entry"]:
                rets.append((r["exit"] / r["entry"] - 1) * 100)
            else:
                corrupt += 1  # string/NaN/bool P&L crashed before
        out[market] = {
            "closed_real": len(rows), "open_real": open_n,
            "closed_shadow_not_counted": shadow_closed,
            # Any corrupt closed row makes expectancy unknown (None),
            # so the gate fails closed instead of averaging the rest.
            "expectancy_pct": (round(sum(rets) / len(rets), 3)
                               if rets and not corrupt else None),
            "net_pnl_total": (round(sum(r["net_pnl"] for r in rows
                                        if num(r.get("net_pnl"))), 2)
                              if rows and not corrupt else None),
            "corrupt_closed_rows": corrupt,
            "position_columns": sorted(cols)}
    return out


def parity_audit():
    """Programmatic parity checks + code-inspection gaps. A gap is
    any live/paper behaviour the backtest does not reproduce (or
    vice versa). Zero gaps is the gate; listing is honest, not
    cosmetic."""
    from . import backtest as bt, portfolio as pf
    checks = []
    for m in ("IN", "US"):
        cfg = MARKETS[m]
        checks.append({
            "check": f"{m} fee parity config vs backtest",
            "ok": abs(bt.FEES[m] - (cfg.fee_round_trip
                                    + cfg.fx_round_trip)) < 1e-12})
        for adtv in (None, 1e6, 1e8, 1e10):
            slip_paper, fee_paper = pf._costs(m, adtv=adtv)
            checks.append({
                "check": f"{m} ADTV slippage parity adtv={adtv}",
                "ok": slip_paper == cfg.slippage_for(adtv)
                and abs(fee_paper - bt.FEES[m]) < 1e-12})
    checks.append({"check": "exit variant default shared (config.EXIT)",
                   "ok": EXIT.variant == "trail_only"})
    checks.append({"check": "trail ATR paper == config",
                   "ok": pf.TRAIL_ATR == RISK.trail_atr})
    checks.append({"check": "confidence cap live == backtest",
                   "ok": bt.hist_confidence(100, 100)
                   == RISK.confidence_cap})
    gaps = [
        "news/sentiment/swarm/persona/debate: live only; backtest "
        "renormalises F/T 54/46, no historical N/S archive",
        "red-flag + severe-news thesis exit: paper only; backtest "
        "has no PIT daily news/red-flag archive",
        "fill timing: shared contract now (paper pending queue -> "
        "next daily bar open; backtest T+1 open) BUT paper fills on "
        "next SCAN's bar, so a missed scan day fills later than T+1; "
        "pre-30Dec paper positions filled at signal quote",
        "exits: shared daily-bar contract both engines; paper falls "
        "back to labelled degenerate snapshot bar when no daily bar "
        "is fetched, and red-flag/news thesis remains paper-only",
        "sector cap in sim uses CURRENT cached sectors (not PIT); "
        "turbulence sim universe = frames given vs live top-30 liquid",
        "earnings-48h veto: live exact timestamp vs backtest "
        "counterfactual filing-date proxy (US cache only, IN none)",
        "fundamentals: US live now EDGAR PIT adapter (Yahoo keeps "
        "sector/PE/earnings ts); IN live .info vs lagged-annual "
        "approx, schema-diff logged, still not PIT",
    ]
    # Concrete DB schema gap: Phase-2 fill columns missing in a book
    # that has not opened a position since the migration code landed.
    fp = forward_paper()
    for m in ("IN", "US"):
        missing = [c for c in ("adtv", "slippage", "fill_time",
                               "fill_source", "delayed_flag",
                               "exit_variant")
                   if c not in fp[m]["position_columns"]]
        if missing:
            gaps.append(f"{m} paper DB missing Phase-2 columns "
                        f"{missing} (migration not yet applied)")
    return {"checks": checks, "all_checks_ok":
            all(c["ok"] for c in checks), "gaps": gaps,
            "gap_count": len(gaps)}


def gate_verdict(markets: dict, paper: dict, parity: dict) -> dict:
    # Fail closed on missing evidence: all() over an empty dict is
    # True, so gate_verdict({}, {}, clean parity) returned PASS /
    # proven / ready with no market evaluated and no paper trades.
    # Both markets must be present, and every metric finite.
    def fin(v):
        # bool is an int subclass: expectancy_pct=True read as +1 and
        # max_drawdown_pct=True as 1% before this guard.
        return (not isinstance(v, bool)
                and isinstance(v, (int, float)) and math.isfinite(v))
    if not isinstance(markets, dict):
        markets = {}
    if not isinstance(paper, dict):
        paper = {}
    if not isinstance(parity, dict):
        parity = {}
    # Non-dict per-market entries crashed on .get; treat as missing.
    markets = {m: (v if isinstance(v, dict) else {})
               for m, v in markets.items()}
    paper = {m: (v if isinstance(v, dict) else {})
             for m, v in paper.items()}
    for m in markets:
        for k in ("strategy_equity", "trade_metrics_taken"):
            if not isinstance(markets[m].get(k), dict):
                markets[m] = {**markets[m], k: {}}
    both = all(m in markets for m in ("IN", "US"))
    both_paper = all(m in paper for m in ("IN", "US"))
    crit = {}
    crit["beat_benchmark_oos_net_costs"] = both and all(
        markets[m].get("beat_benchmark_risk_adjusted") is True
        for m in ("IN", "US"))
    crit["max_dd_le_8pct"] = both and all(
        fin(markets[m].get("strategy_equity", {})
            .get("max_drawdown_pct"))
        and markets[m]["strategy_equity"]["max_drawdown_pct"]
        <= GATE["max_dd_pct"] for m in ("IN", "US"))
    crit["pf_ge_1_4"] = both and all(
        fin(markets[m].get("trade_metrics_taken", {})
            .get("profit_factor"))
        and markets[m]["trade_metrics_taken"]["profit_factor"]
        >= GATE["min_pf"] for m in ("IN", "US"))
    crit["forward_paper_20_closed_positive"] = both_paper and all(
        fin(paper[m].get("closed_real"))
        and paper[m]["closed_real"] >= GATE["min_closed_per_market"]
        and fin(paper[m].get("expectancy_pct"))
        and paper[m]["expectancy_pct"] > 0 for m in ("IN", "US"))
    crit["zero_parity_gaps"] = parity.get("gap_count") == 0 \
        and parity.get("all_checks_ok") is True
    passed = all(crit.values())
    return {"criteria": crit, "gate": "PASS" if passed else "FAIL",
            "proven": passed, "ready": passed,
            "validation_freeze_remains": not passed,
            "freeze_flag_in_config": VALIDATION_FREEZE}
