"""CLI.

Backward compatible (scheduled digests depend on this):
    python run.py IN|US            scan core universe, record, print
Subcommands:
    python run.py scan IN|US [--full] [--json]
    python run.py backtest IN|US [--full] [--walk-forward] [--years N]
                         [--cost-mult X]   (default: core 20, 2y, 1x costs)
    python run.py paper IN|US      paper portfolio + shadow-veto report
    python run.py quote TICKER...  near-real-time quote + timestamp + age
    python run.py calendar IN|US
    python run.py dashboard        local dashboard on 127.0.0.1:8501
Signals + paper only. No broker orders anywhere.
"""
import sys, json

def _universe(market, full=False):
    mod = __import__("india.universe" if market == "IN" else "us.universe",
                     fromlist=["UNIVERSE", "CORE"])
    return mod.UNIVERSE if full else mod.CORE

def cmd_scan(market, full=False, as_json=False, record_signals=True):
    from core.screener import scan
    from core.paper import record
    from core import portfolio
    results = scan(_universe(market, full), market)
    for r in results:
        if "error" in r:
            print(r["ticker"], "ERROR", r["error"]); continue
        if record_signals:
            record(r)
            portfolio.consider_signal(r, sector=r.get("sector"))
        if as_json:
            print(json.dumps({k: v for k, v in r.items()
                              if k not in ("agents", "debate", "risk_team")},
                             default=str))
        else:
            print(f"{r['ticker']:14} {r['action']:4} entry {r['entry']} "
                  f"[{r.get('price_label', 'daily close')}] "
                  f"target {r['target']} stop {r['stop_loss']} "
                  f"conf {r['confidence']}/100 RR {r['risk_reward']} "
                  f"rank {r.get('composite_rank','-')} "
                  f"{' '.join(r['veto_reasons'])}")
    return results

def _fetch_range(years):
    # Fetch extra history so the 200-bar indicator warmup sits BEFORE the
    # signal window; Yahoo valid ranges include 2y/3y/5y/10y (verified
    # 25 Dec 2026). 2-3y windows fetch 5y, 5y window fetches 10y.
    return "10y" if years >= 5 else "5y"

def cmd_backtest(market, full=False, walk=False, years=2, cost_mult=1.0):
    import pandas as pd
    from core.data import ohlcv
    from core.backtest import portfolio_backtest, walk_forward, benchmarks
    rng = _fetch_range(years)
    index = ohlcv("^NSEI" if market == "IN" else "^GSPC", range_=rng)
    frames = {}
    for tk in _universe(market, full):
        try:
            frames[tk] = ohlcv(tk, range_=rng)
        except Exception as e:
            print(tk, "ERROR", e)
    end = max(df.index[-1] for df in frames.values())
    cutoff = (end - pd.DateOffset(years=years)).strftime("%Y-%m-%d")
    print(f"{market} backtest: {len(frames)} tickers, signal window "
          f"{cutoff} -> {end.date()} ({years}y, fetch {rng} for warmup), "
          f"costs {cost_mult}x")
    if walk:
        agg = []
        for tk, df in frames.items():
            r = walk_forward(df, tk, market, index_df=index,
                             cost_mult=cost_mult)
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
                               signal_start=cutoff, cost_mult=cost_mult)
        print(json.dumps({k: r[k] for k in
                          ("per_ticker", "aggregate", "equity",
                           "sharpe_trades", "note")}, indent=1))
        print("benchmarks:", json.dumps(benchmarks(frames, index, cutoff)))

def cmd_paper(market):
    from core import portfolio
    from core.data import ohlcv
    prices = {}
    for p in portfolio.open_positions(market) + \
            portfolio.open_positions(market, shadow=True):
        try:
            prices[p["ticker"]] = float(ohlcv(p["ticker"]).Close.iloc[-1])
        except Exception:
            pass
    print("closed:", portfolio.check_exits(market, prices))
    print(json.dumps(portfolio.snapshot_equity(market, prices), indent=1))
    print("open:", json.dumps(portfolio.open_positions(market), indent=1))
    print("shadow veto audit:",
          json.dumps(portfolio.shadow_report(market, prices), indent=1))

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

def main(argv):
    if not argv:
        print(__doc__); return 1
    if argv[0].upper() in ("IN", "US"):  # original digest invocation
        cmd_scan(argv[0].upper()); return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "quote":
        if not rest:
            print(__doc__); return 1
        cmd_quote(rest); return 0
    market = rest[0].upper() if rest else "IN"
    if cmd == "scan":
        cmd_scan(market, full="--full" in rest, as_json="--json" in rest)
    elif cmd == "backtest":
        def _opt(name, default, cast):
            return cast(rest[rest.index(name) + 1]) if name in rest else default
        cmd_backtest(market, full="--full" in rest,
                     walk="--walk-forward" in rest,
                     years=_opt("--years", 2, int),
                     cost_mult=_opt("--cost-mult", 1.0, float))
    elif cmd == "paper":
        cmd_paper(market)
    elif cmd == "calendar":
        from core.calendar import market_status
        print(json.dumps(market_status(market), indent=1))
    elif cmd == "dashboard":
        from dashboard.app import serve
        serve()
    else:
        print(__doc__); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
