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
    rets = [curve[i] / curve[i - 1] - 1 for i in range(1, len(curve))
            if curve[i - 1] > 0]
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
    eq = portfolio_equity(
        frames, oos, start, end, sizing_mode="risk",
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
        "avg_exposure_pct": eq["avg_exposure_pct"],
        "trade_metrics_taken": trade_metrics(taken),
        "trade_metrics_generated": trade_metrics(oos),
        "strategy_equity": strat,
        "benchmark_index_bh": bench,
        "dsr_40trials": dsr_from_curve(eq["curve"]),
        "beat_benchmark_risk_adjusted": bool(
            strat.get("sharpe") is not None
            and bench.get("sharpe") is not None
            and strat["sharpe"] > bench["sharpe"]
            and (strat.get("total_return_pct") or -1e9)
            >= (bench.get("total_return_pct") or 1e9)),
    }


def forward_paper(data_dir=None):
    """Closed REAL (shadow=0) paper trades per market. Shadow and
    signal statuses are reported separately and never counted."""
    base = data_dir or os.path.join(os.path.dirname(__file__), "..", "data")
    out = {}
    for market in ("IN", "US"):
        db = os.path.join(base, f"paper_{market.lower()}.db")
        c = sqlite3.connect(db); c.row_factory = sqlite3.Row
        cols = {r[1] for r in c.execute("PRAGMA table_info(positions)")}
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM positions WHERE shadow=0 AND status='closed'")]
        open_n = c.execute(
            "SELECT COUNT(*) FROM positions WHERE shadow=0 "
            "AND status='open'").fetchone()[0]
        shadow_closed = c.execute(
            "SELECT COUNT(*) FROM positions WHERE shadow=1 "
            "AND status='closed'").fetchone()[0]
        c.close()
        rets = []
        for r in rows:
            if r.get("net_pnl") is not None and r["qty"] and r["entry"]:
                rets.append(r["net_pnl"] / (r["qty"] * r["entry"]) * 100)
            elif r.get("exit") and r["entry"]:
                rets.append((r["exit"] / r["entry"] - 1) * 100)
        out[market] = {
            "closed_real": len(rows), "open_real": open_n,
            "closed_shadow_not_counted": shadow_closed,
            "expectancy_pct": (round(sum(rets) / len(rets), 3)
                               if rets else None),
            "net_pnl_total": (round(sum(r["net_pnl"] for r in rows
                                        if r.get("net_pnl") is not None), 2)
                              if rows else None),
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
        "fill timing: paper fills at signal quote (NSE Yahoo ~15m "
        "delayed, flagged) vs backtest T-close -> T+1 open",
        "paper exits evaluated on scan price snapshots, not bar "
        "high/low; backtest uses intrabar stop-before-target",
        "live clamps still absent in backtest sim: sector cap "
        "(no PIT sector map for core frames), turbulence gate "
        "(no historical turbulence series wired); gross/daily-risk/"
        "daily-loss/DD-reset/cooldown/guard/correlation now in sim",
        "earnings-48h veto: live only (no PIT earnings calendar "
        "in backtest); circuit veto now in backtest gates",
        "fundamentals source differs: live current .info vs "
        "backtest US EDGAR PIT / IN lagged-annual approx",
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
    crit = {}
    crit["beat_benchmark_oos_net_costs"] = all(
        markets[m].get("beat_benchmark_risk_adjusted") for m in markets)
    crit["max_dd_le_8pct"] = all(
        (markets[m]["strategy_equity"].get("max_drawdown_pct")
         is not None
         and markets[m]["strategy_equity"]["max_drawdown_pct"]
         <= GATE["max_dd_pct"]) for m in markets)
    crit["pf_ge_1_4"] = all(
        (markets[m]["trade_metrics_taken"].get("profit_factor")
         is not None
         and markets[m]["trade_metrics_taken"]["profit_factor"]
         >= GATE["min_pf"]) for m in markets)
    crit["forward_paper_20_closed_positive"] = all(
        paper[m]["closed_real"] >= GATE["min_closed_per_market"]
        and (paper[m]["expectancy_pct"] or 0) > 0 for m in paper)
    crit["zero_parity_gaps"] = parity["gap_count"] == 0 \
        and parity["all_checks_ok"]
    passed = all(crit.values())
    return {"criteria": crit, "gate": "PASS" if passed else "FAIL",
            "proven": passed, "ready": passed,
            "validation_freeze_remains": not passed,
            "freeze_flag_in_config": VALIDATION_FREEZE}
