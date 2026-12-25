"""CLI.

Backward compatible (scheduled digests depend on this):
    python run.py IN|US            scan core universe, record, print
Subcommands:
    python run.py scan IN|US [--full] [--json]
    python run.py backtest IN|US [--full] [--walk-forward]
    python run.py paper IN|US      paper portfolio + shadow-veto report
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
                  f"target {r['target']} stop {r['stop_loss']} "
                  f"conf {r['confidence']}/100 RR {r['risk_reward']} "
                  f"rank {r.get('composite_rank','-')} "
                  f"{' '.join(r['veto_reasons'])}")
    return results

def cmd_backtest(market, full=False, walk=False):
    from core.data import ohlcv
    from core.backtest import portfolio_backtest, walk_forward
    index = ohlcv("^NSEI" if market == "IN" else "^GSPC", range_="2y")
    frames = {}
    for tk in _universe(market, full)[:8]:
        try:
            frames[tk] = ohlcv(tk, range_="2y")
        except Exception as e:
            print(tk, "ERROR", e)
    if walk:
        for tk, df in frames.items():
            r = walk_forward(df, tk, market, index_df=index)
            print(tk, "folds", r["folds"], "fold returns %",
                  r["fold_returns_pct"], "aggregate", r["aggregate"])
    else:
        r = portfolio_backtest(frames, market, index_df=index)
        print(json.dumps({k: r[k] for k in
                          ("per_ticker", "aggregate", "equity", "note")},
                         indent=1))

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

def main(argv):
    if not argv:
        print(__doc__); return 1
    if argv[0].upper() in ("IN", "US"):  # original digest invocation
        cmd_scan(argv[0].upper()); return 0
    cmd, rest = argv[0], argv[1:]
    market = rest[0].upper() if rest else "IN"
    if cmd == "scan":
        cmd_scan(market, full="--full" in rest, as_json="--json" in rest)
    elif cmd == "backtest":
        cmd_backtest(market, full="--full" in rest,
                     walk="--walk-forward" in rest)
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
