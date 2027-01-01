"""CLI.

Backward compatible (scheduled digests depend on this):
    python run.py IN|US            scan full universe (IN 1000 / US 503),
                                   record, print
Subcommands:
    python run.py scan IN|US [--core] [--json] [--top N]
                         (default: Nifty 1000 / S&P 500, two-stage screen;
                          --core = original 20; --full kept as alias)
    python run.py backtest IN|US [--full] [--walk-forward] [--years N]
                         [--cost-mult X]   (default: core 20, 2y, 1x costs;
                          --full = full universe, slow, survivorship-biased)
    python run.py evaluate IN|US [--full] [--years N]
                         statistical tearsheet: DSR, bootstrap CI, 1x/2x cost
                         sensitivity, random-entry Monte Carlo, calibration
    python run.py paper IN|US      paper portfolio + shadow-veto report
    python run.py autotrade IN|US  autonomous paper cycle: scan, buy/sell/exit, report
    python run.py paper-report [YYYY-MM-DD]  yesterday paper P&L report (digest)
    python run.py mirror-status   Alpaca/TradingView/FrontPage/INDmoney mirror status
    python run.py mirror-sync [--execute]  Alpaca PAPER mirror (dry-run default)
    python run.py mirror-confirm PLATFORM SYMBOL REF  confirm manual/browser order read-back
    python run.py quote TICKER...  near-real-time quote + timestamp + age
    python run.py swarm IN|US [--core] [--top N]
                         agent-swarm consensus + dissent for top names
                         (read-only: records nothing)
    python run.py odds TICKER      Monte Carlo target/stop odds for a plan
                         [--entry X --stop Y --target Z] (default: scan plan)
    python run.py calendar IN|US
    python run.py dashboard        local dashboard on 127.0.0.1:8501
    python run.py reflect          self-improvement reflection (evidence-gated)
    python run.py score            composite score vs state/goal.yaml
    python run.py export-trades    paper trades -> state/trades.jsonl
    python run.py migrate-phase1   backup DBs, repair legacy signal rows,
                                   sync outcomes, snapshot equity (paper only)
Signals + paper only. No broker orders anywhere.
"""
import sys, json

def _universe(market, full=False):
    mod = __import__("india.universe" if market == "IN" else "us.universe",
                     fromlist=["UNIVERSE", "CORE"])
    return mod.UNIVERSE if full else mod.CORE

def _daily_bars(tickers):
    """Latest daily bar per ticker {date,open,high,low,close}."""
    from core.data import ohlcv
    bars = {}
    for tk in set(tickers):
        try:
            df = ohlcv(tk)
            row = df.iloc[-1]
            bars[tk] = {"date": str(df.index[-1].date()),
                        "open": float(row.Open), "high": float(row.High),
                        "low": float(row.Low), "close": float(row.Close)}
        except Exception:
            pass
    return bars

def cmd_scan(market, full=True, as_json=False, record_signals=True, top=40):
    from core.screener import scan
    from core.paper import record
    from core import portfolio
    stats = {}
    results = scan(_universe(market, full), market, stats=stats)
    try:
        from core.reflection import heartbeat
        heartbeat(f"scan {market} {stats.get('total_secs')}s")
    except Exception:
        pass
    turb = stats.get("turbulence") or {}
    turb_str = (f" | turb {turb.get('turbulence')}"
                f"{' BLOCKED' if turb.get('blocked') else ''}"
                if turb.get("threshold") is not None else "")
    regime = stats.get("regime") or {}
    print(f"{market} scan: regime {regime.get('regime')} "
          f"risk_on={regime.get('risk_on')} | universe {stats['universe']} | fetched "
          f"{stats['fetched']} | errors {stats['errors']} | liquid "
          f"{stats['eligible']} | shortlist {stats['shortlist']} | "
          f"{stats['total_secs']}s (fetch {stats['fetch_secs']}s) | "
          f"market {'open' if stats['market_open'] else 'closed'}{turb_str}")
    returns_map = {}
    if record_signals:
        from core.data import ohlcv
        # NOFX execution priority: check exits on held positions BEFORE entries
        held_all = (portfolio.open_positions(market)
                    + portfolio.open_positions(market, shadow=True))
        pending = portfolio.pending_entries(market)
        bars = _daily_bars([p["ticker"] for p in held_all]
                           + [p["ticker"] for p in pending])
        exit_prices = {tk: b["close"] for tk, b in bars.items()}
        contexts = {r["ticker"]: {"ema50": r.get("ema50"),
                    "red_flags": r.get("red_flags"),
                    "close": r.get("entry"), "bar": bars.get(r["ticker"])}
                    for r in results if r.get("ticker")}
        for tk, b in bars.items():
            contexts.setdefault(tk, {"bar": b, "close": b["close"]})
        if held_all:
            exited = portfolio.check_exits(market, exit_prices,
                                           contexts=contexts)
            if exited:
                print("exits first:", exited)
        if pending:
            filled = portfolio.process_pending_entries(
                market, bars, prices=exit_prices)
            if filled:
                print("pending fills (next-open):", filled)
                # Same-bar exits for newly filled (backtest parity).
                exited2 = portfolio.check_exits(market, exit_prices,
                                                contexts=contexts)
                if exited2:
                    print("same-bar exits:", exited2)
        held_tks = [p["ticker"] for p in portfolio.open_positions(market)]
        buy_tks = [r["ticker"] for r in results if r.get("action") == "BUY"]
        if held_tks and buy_tks:
            for tk in set(held_tks + buy_tks):
                try:
                    returns_map[tk] = list(
                        ohlcv(tk).Close.pct_change(fill_method=None)
                        .dropna().tail(60))
                except Exception:
                    pass
    shown = 0
    for r in results:
        if "error" in r:
            continue
        if r.get("stage") == "screened_out":
            continue  # counted above; full list via --json
        if record_signals:
            record(r)
            portfolio.consider_signal(r, sector=r.get("sector"),
                                      returns_map=returns_map or None)
        if as_json:
            print(json.dumps({k: v for k, v in r.items()
                              if k not in ("agents", "debate", "risk_team")},
                             default=str))
            shown += 1
        elif shown < top or r["action"] == "BUY":
            sw = r.get("swarm") or {}
            dissent = ",".join(d["agent"].split(" (")[0]
                                for d in sw.get("dissent", []))
            print(f"{r['ticker']:14} {r['action']:4} entry {r['entry']} "
                  f"[{r.get('price_label', 'daily close')}] "
                  f"target {r['target']} stop {r['stop_loss']} "
                  f"conf {r['confidence']}/100 RR {r['risk_reward']} "
                  f"rank {r.get('composite_rank','-')} "
                  f"swarm {sw.get('agreement','-')} "
                  f"cons{sw.get('consensus_confidence','-')} "
                  + (f"dissent:{dissent} " if dissent else "")
                  + f"{','.join(r.get('setups') or [])} "
                  f"{' '.join(r['veto_reasons'])}")
            shown += 1
    if record_signals:
        # Phase 1: daily equity snapshots (idempotent per day, real +
        # shadow) and signal-outcome sync on every recorded scan.
        try:
            from core.paper import sync_signal_outcomes
            snap_prices = {r["ticker"]: r["entry"] for r in results
                           if "entry" in r and r.get("ticker")}
            portfolio.snapshot_equity(market, snap_prices, note="scan")
            portfolio.snapshot_equity(market, snap_prices, note="scan",
                                      shadow=True)
            sync_signal_outcomes()
        except Exception as e:
            print("snapshot/sync warning:", e)
    buys = sum(1 for r in results if r.get("action") == "BUY")
    errs = [r for r in results if "error" in r]
    print(f"shortlist BUY {buys} | shown {shown} of {stats['shortlist']} "
          f"shortlisted | screened out "
          f"{stats['fetched'] - stats['shortlist']} | errors {len(errs)}"
          + (f" e.g. {errs[0]['ticker']}: {errs[0]['error'][:60]}" if errs else ""))
    return results

def _fetch_range(years):
    # Fetch extra history so the 200-bar indicator warmup sits BEFORE the
    # signal window; Yahoo valid ranges include 2y/3y/5y/10y (verified
    # 25 Dec 2026). 2-3y windows fetch 5y, 5-7y fetch 10y, 8y+ fetch
    # years+2 via period params (daily bars beyond Yahoo's 10y range cap).
    if years >= 8:
        return f"{years + 2}y"
    return "10y" if years >= 5 else "5y"

def cmd_backtest(market, full=False, walk=False, years=2, cost_mult=1.0, legacy=False):
    import pandas as pd
    from core.data import ohlcv
    from core.backtest import portfolio_backtest, walk_forward, benchmarks
    rng = _fetch_range(years)
    index = ohlcv("^NSEI" if market == "IN" else "^GSPC", range_=rng)
    from core.data import fetch_many
    got = fetch_many(_universe(market, full), range_=rng, workers=10)
    frames = {}
    for tk, df in got.items():
        if isinstance(df, Exception):
            print(tk, "ERROR", df)
        else:
            frames[tk] = df
    end = max(df.index[-1] for df in frames.values())
    cutoff = (end - pd.DateOffset(years=years)).strftime("%Y-%m-%d")
    print(f"{market} backtest: {len(frames)} tickers, signal window "
          f"{cutoff} -> {end.date()} ({years}y, fetch {rng} for warmup), "
          f"costs {cost_mult}x")
    if walk:
        agg = []
        for tk, df in frames.items():
            r = walk_forward(df, tk, market, index_df=index,
                             cost_mult=cost_mult, legacy=legacy)
            agg.append(r)
            print(tk, "folds", r["folds"], "fold returns %",
                  r["fold_returns_pct"], "aggregate", r["aggregate"])
        from core.metrics import trade_metrics
        all_trades = [t for r in agg for t in r["detail"]
                      if t["entry_day"] >= cutoff]
        print("WALK-FORWARD aggregate (window only):",
              json.dumps(trade_metrics(all_trades)))
    else:
        r = portfolio_backtest(frames, market, index_df=index,
                               signal_start=cutoff, cost_mult=cost_mult, legacy=legacy)
        print(json.dumps({k: r[k] for k in
                          ("per_ticker", "aggregate", "equity",
                           "avg_exposure_pct", "skipped_concurrency_cap",
                           "note")}, indent=1))
        print("benchmarks:", json.dumps(benchmarks(frames, index, cutoff)))

def cmd_paper(market):
    from core import portfolio
    from core.data import ohlcv
    held = (portfolio.open_positions(market)
            + portfolio.open_positions(market, shadow=True))
    pending = portfolio.pending_entries(market)
    bars = _daily_bars([p["ticker"] for p in held]
                       + [p["ticker"] for p in pending])
    prices = {tk: b["close"] for tk, b in bars.items()}
    contexts = {tk: {"bar": b, "close": b["close"]}
                for tk, b in bars.items()}
    print("closed:", portfolio.check_exits(market, prices,
                                           contexts=contexts))
    print("pending fills:", portfolio.process_pending_entries(
        market, bars, prices=prices))
    print("same-bar exits:", portfolio.check_exits(
        market, prices, contexts=contexts))
    print("pending remaining:", portfolio.pending_entries(market))
    print(json.dumps(portfolio.snapshot_equity(market, prices), indent=1))
    print("shadow equity:", json.dumps(
        portfolio.snapshot_equity(market, prices, shadow=True), indent=1))
    from core.paper import sync_signal_outcomes
    print("signal statuses:", sync_signal_outcomes())
    print("recent rejections:", json.dumps(
        portfolio.rejections(market, limit=10), indent=1))
    print("open:", json.dumps(portfolio.open_positions(market), indent=1))
    print("shadow veto audit:",
          json.dumps(portfolio.shadow_report(market, prices), indent=1))

def cmd_swarm(market, full=True, top=20):
    """Agent-swarm consensus table. Read-only: no paper fills recorded."""
    from core.screener import scan
    stats = {}
    results = scan(_universe(market, full), market, stats=stats)
    rows = [r for r in results if r.get("stage") == "shortlist"]
    print(f"{market} swarm: universe {stats['universe']} | shortlist "
          f"{stats['shortlist']} in {stats.get('sector_pods','-')} sector "
          f"pods | {stats['total_secs']}s | market "
          f"{'open' if stats['market_open'] else 'closed'}")
    print(f"{'ticker':14} {'act':4} {'conf':>4} {'cons':>4} "
          f"{'votes':9} {'quorum':22} dissent")
    for r in rows[:top]:
        sw = r.get("swarm") or {}
        quorum = ",".join(k for k, ok in (sw.get("quorum") or {}).items()
                          if not ok) or "all met"
        dissent = "; ".join(f"{d['agent'].split(' (')[0]}:{d['action']}"
                             for d in sw.get("dissent", [])) or "-"
        print(f"{r['ticker']:14} {r['action']:4} {r['confidence']:>4} "
              f"{sw.get('consensus_confidence','-'):>4} "
              f"{sw.get('agreement','-'):9} {quorum:22} {dissent}")
    buys = [r for r in rows if r["action"] == "BUY"]
    blocked = [r for r in rows if any("swarm_quorum" in v
                                      for v in r["veto_reasons"])]
    print(f"BUY {len(buys)} of {len(rows)} shortlisted | "
          f"swarm-quorum blocked {len(blocked)}"
          + (": " + ",".join(r["ticker"] for r in blocked[:8]) if blocked else ""))

def cmd_quote(tickers):
    from core.live import live_quotes, format_age
    from core.calendar import is_market_open
    print(f"market open: IN={is_market_open('IN')} US={is_market_open('US')} "
          f"(Yahoo 1m; US ~real-time, NSE may lag ~15m)")
    for tk, q in live_quotes(tickers).items():
        if q is None:
            print(f"{tk:14} ERROR quote unavailable"); continue
        state = "fresh" if q["is_fresh"] else "STALE/closed"
        print(f"{tk:14} {q['price']}  @{q['market_time'][:19]}Z  "
              f"{format_age(q['age_seconds'])}  [{state}, {q['source']}]")

def cmd_odds(ticker, entry=None, stop=None, target=None):
    from core.data import ohlcv
    from core.timemachine import odds
    df = ohlcv(ticker)
    if entry is None:
        from core.screener import analyse
        market = "IN" if ticker.endswith(".NS") else "US"
        r = analyse(ticker, market, df=df)
        entry, stop, target = r["entry"], r["stop_loss"], r["target"]
        print(ticker, r["action"], "conf", r["confidence"],
              "setups", ",".join(r.get("setups") or []))
    print(f"plan entry {entry} stop {stop} target {target}")
    print(json.dumps(odds(df, entry, stop, target), indent=1))

def cmd_evaluate(market, full=False, years=2, n_trials=6):
    """Statistical evaluation harness (DSR from daily equity curve with sample
    skew/kurtosis, bootstrap CI, cost stress, random-entry Monte Carlo,
    confidence calibration, and Qlib cross-sectional RankIC)."""
    import math
    import pandas as pd
    from core.data import ohlcv, fetch_many
    from core.backtest import portfolio_backtest, FEES
    from core.indicators import rsi
    from core.evaluation import (deflated_sharpe, bootstrap_ci,
                                 cost_sensitivity, random_entry_monte_carlo,
                                 calibration, rank_ic_series)
    rng = _fetch_range(years)
    index = ohlcv("^NSEI" if market == "IN" else "^GSPC", range_=rng)
    got = fetch_many(_universe(market, full), range_=rng, workers=10)
    frames = {tk: df for tk, df in got.items() if not isinstance(df, Exception)}
    end = max(df.index[-1] for df in frames.values())
    cutoff = (end - pd.DateOffset(years=years)).strftime("%Y-%m-%d")
    bt = portfolio_backtest(frames, market, index_df=index, signal_start=cutoff)
    trades = bt["detail"]
    rets = [t["return_pct"] for t in trades]
    # Proper per-period Sharpe + skew + kurtosis from daily equity returns
    curve = bt.get("equity_curve") or []
    daily_rets = [curve[i] / curve[i - 1] - 1
                  for i in range(1, len(curve)) if curve[i - 1] > 0]
    dsr = None
    if len(daily_rets) >= 30:
        mu = sum(daily_rets) / len(daily_rets)
        var = sum((r - mu) ** 2 for r in daily_rets) / len(daily_rets)
        sd = math.sqrt(var)
        if sd > 0:
            sr_daily = mu / sd
            skew = sum(((r - mu) / sd) ** 3 for r in daily_rets) / len(daily_rets)
            kurt = sum(((r - mu) / sd) ** 4 for r in daily_rets) / len(daily_rets)
            dsr = deflated_sharpe(sr_daily, n_trials, len(daily_rets),
                                  skew=skew, kurtosis=kurt)
    # Cross-sectional RankIC (20d forward, sampled every 10 bars)
    fac_mom60, fac_dist52, fac_rsi, fwd_20 = {}, {}, {}, {}
    for tk, df in frames.items():
        w = df[df.index >= cutoff]
        if len(w) < 80:
            continue
        c = df.Close
        mom60_s = c / c.shift(60) - 1
        dist52_s = c / c.rolling(252).max() - 1
        rsi_s = rsi(c)
        fwd_s = c.shift(-20) / c - 1
        dates = df.index[df.index >= cutoff]
        for dt in dates[::10]:
            ds = str(dt.date())
            val_f = fwd_s.loc[dt]
            if pd.isna(val_f):
                continue
            fwd_20.setdefault(ds, {})[tk] = float(val_f)
            if not pd.isna(mom60_s.loc[dt]):
                fac_mom60.setdefault(ds, {})[tk] = float(mom60_s.loc[dt])
            if not pd.isna(dist52_s.loc[dt]):
                fac_dist52.setdefault(ds, {})[tk] = float(dist52_s.loc[dt])
            if not pd.isna(rsi_s.loc[dt]):
                fac_rsi.setdefault(ds, {})[tk] = float(rsi_s.loc[dt])
    from config import MARKETS as _M
    base_cost = _M[market].total_round_trip_cost * 100  # all-in RT % (Phase 1)
    mc_ref = next(iter(frames.values()), None)
    mc = random_entry_monte_carlo(mc_ref, len(trades)) if mc_ref is not None else None
    out = {
        "market": market, "years": years, "trades": len(trades),
        "aggregate": bt["aggregate"], "equity": bt["equity"],
        "deflated_sharpe_daily": dsr,
        "daily_obs": len(daily_rets),
        "bootstrap_ci": bootstrap_ci(rets),
        "cost_sensitivity": cost_sensitivity(trades, base_cost),
        "random_entry_mc": mc,
        "calibration": calibration(trades),
        "factor_rank_ic_20d": {
            "momentum_60d": rank_ic_series(fac_mom60, fwd_20),
            "distance_52w_high": rank_ic_series(fac_dist52, fwd_20),
            "rsi_14": rank_ic_series(fac_rsi, fwd_20),
        },
    }
    print(json.dumps(out, indent=1, default=str))

def cmd_migrate_phase1():
    """Phase 1 ledger repair: backup, cleanup, outcome sync, snapshots."""
    import os, shutil, datetime
    from core import portfolio
    from core.paper import cleanup_legacy, sync_signal_outcomes, DB as SIG_DB
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = os.path.join(portfolio.DATA, "backups", f"phase1-{stamp}")
    os.makedirs(backup_dir, exist_ok=True)
    for path in (SIG_DB, os.path.join(portfolio.DATA, "paper_in.db"),
                 os.path.join(portfolio.DATA, "paper_us.db")):
        if os.path.exists(path):
            shutil.copy2(path, backup_dir)
    print("backups:", backup_dir)
    print("signal cleanup:", json.dumps(cleanup_legacy(), indent=1))
    # Ensure new tables/columns exist in both market DBs, then snapshot
    # with entry-price marks (no network): equity rows start today.
    for market in ("IN", "US"):
        portfolio._db(market).close()
        prices = {p["ticker"]: p["entry"] for p in
                  portfolio.open_positions(market)
                  + portfolio.open_positions(market, shadow=True)}
        print(market, "equity:", portfolio.snapshot_equity(
            market, prices, note="phase1_migrate"))
        print(market, "shadow equity:", portfolio.snapshot_equity(
            market, prices, note="phase1_migrate", shadow=True))
    print("signal statuses:", sync_signal_outcomes())

def main(argv):
    if not argv:
        print(__doc__); return 1
    if argv[0].upper() in ("IN", "US"):  # original digest invocation
        cmd_scan(argv[0].upper()); return 0
    cmd, rest = argv[0], argv[1:]
    def _opt(name, default, cast):
        """Option value, default if absent, None if present but
        missing/non-numeric (caller fails closed with usage)."""
        if name not in rest:
            return default
        try:
            return cast(rest[rest.index(name) + 1])
        except (IndexError, TypeError, ValueError):
            return None
    if cmd == "odds":
        entry, stop, target = (_opt("--entry", None, float),
                               _opt("--stop", None, float),
                               _opt("--target", None, float))
        # _opt returns None both for absent and corrupt; a present-but-
        # corrupt flag must not silently fall back to the scan plan.
        if not rest or any(f in rest and v is None for f, v in
                           (("--entry", entry), ("--stop", stop),
                            ("--target", target))):
            print(__doc__); return 1
        cmd_odds(rest[0], entry, stop, target)
        return 0
    if cmd == "quote":
        if not rest:
            print(__doc__); return 1
        cmd_quote(rest); return 0
    market = rest[0].upper() if rest else "IN"
    # Fail closed on an unknown market: scan/autotrade used to scan the
    # US universe under the bogus label (recording signals for it) and
    # paper created a stray paper_<market>.db before crashing.
    if cmd in ("scan", "backtest", "evaluate", "swarm", "paper",
               "autotrade", "calendar") and market not in ("IN", "US"):
        print(f"unknown market {market!r}: expected IN or US")
        print(__doc__); return 1
    if cmd == "scan":
        top = _opt("--top", 40, int)
        if top is None:
            print(__doc__); return 1
        cmd_scan(market, full="--core" not in rest,
                 as_json="--json" in rest, top=top)
    elif cmd == "backtest":
        years, cost_mult = _opt("--years", 2, int), _opt("--cost-mult", 1.0, float)
        if years is None or cost_mult is None:
            print(__doc__); return 1
        cmd_backtest(market, full="--full" in rest, legacy="--legacy" in rest,
                     walk="--walk-forward" in rest,
                     years=years, cost_mult=cost_mult)
    elif cmd == "evaluate":
        years = _opt("--years", 2, int)
        if years is None:
            print(__doc__); return 1
        cmd_evaluate(market, full="--full" in rest, years=years)
    elif cmd == "swarm":
        top = _opt("--top", 20, int)
        if top is None:
            print(__doc__); return 1
        cmd_swarm(market, full="--core" not in rest, top=top)
    elif cmd == "paper":
        cmd_paper(market)
    elif cmd == "autotrade":
        from core.autotrader import cycle
        print(cycle(market)[1])
    elif cmd == "paper-report":
        from core.autotrader import daily_report
        print(daily_report(rest[0] if rest else None)[1])
    elif cmd == "mirror-status":
        from core.mirrors import mirror_status
        print(json.dumps(mirror_status(), indent=1, default=str))
    elif cmd == "mirror-sync":
        from core.mirrors import sync_alpaca
        print(json.dumps(sync_alpaca(execute="--execute" in rest), indent=1, default=str))
    elif cmd == "mirror-confirm":
        if len(rest) < 3:
            print(__doc__); return 1
        from core.mirrors import confirm_manual
        print("confirmed rows:", confirm_manual(rest[0], rest[1], rest[2]))
    elif cmd == "calendar":
        from core.calendar import market_status
        print(json.dumps(market_status(market), indent=1))
    elif cmd == "reflect":
        from core.reflection import reflect
        print(json.dumps(reflect(), indent=1, default=str))
    elif cmd == "score":
        from core import portfolio
        from core.score import composite_score
        from core.metrics import equity_metrics
        for m in ("IN", "US"):
            curve = [e for _, e in portfolio.equity_curve(m)] or [portfolio.CAPITAL[m]]
            eq = equity_metrics(curve)
            print(m, json.dumps(composite_score(
                eq["total_return_pct"] or 0, eq["max_drawdown_pct"] or 0,
                eq["sharpe"])))
    elif cmd == "migrate-phase1":
        cmd_migrate_phase1()
    elif cmd == "export-trades":
        from core.reflection import export_trades_jsonl
        print(export_trades_jsonl())
    elif cmd == "dashboard":
        from dashboard.app import serve
        serve()
    else:
        print(__doc__); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
