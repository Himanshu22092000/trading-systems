"""Phase 4 promotion gate runner. Core-20 per market (full-universe
PIT backtest not feasible in session + survivorship bias; stated in
output). Writes docs/phase4_results.json. Measurement only."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core.data import ohlcv, fetch_many
from core.phase4 import (evaluate_market, forward_paper, parity_audit,
                         gate_verdict)
from india.universe import CORE as IN_CORE
from us.universe import CORE as US_CORE


def main():
    markets = {}
    for market, core, idx_tk in (("IN", IN_CORE, "^NSEI"),
                                 ("US", US_CORE, "^GSPC")):
        index = ohlcv(idx_tk, range_="10y")
        got = fetch_many(core, range_="10y", workers=10)
        frames = {tk: df for tk, df in got.items()
                  if not isinstance(df, Exception)}
        print(market, "frames", len(frames), "/", len(core),
              "errors", [tk for tk in got if tk not in frames])
        markets[market] = evaluate_market(frames, index, market)
        m = markets[market]
        print(market, m["oos_window"], "folds", len(m["folds"]),
              "taken", m["oos_trades_taken"], "/ generated",
              m["oos_trades_generated"])
        print(" strat", m["strategy_equity"], "PF",
              m["trade_metrics_taken"]["profit_factor"],
              "exp%", m["trade_metrics_taken"]["expectancy_pct"],
              "DSR40", m["dsr_40trials"])
        print(" bench", m["benchmark_index_bh"],
              "beat", m["beat_benchmark_risk_adjusted"])
    paper = forward_paper()
    parity = parity_audit()
    verdict = gate_verdict(markets, paper, parity)
    print("paper", {k: {x: v[x] for x in
                        ("closed_real", "open_real",
                         "closed_shadow_not_counted", "expectancy_pct")}
                    for k, v in paper.items()})
    print("parity gaps", parity["gap_count"],
          "checks_ok", parity["all_checks_ok"])
    print("VERDICT", json.dumps(verdict))
    out = {"coverage": "core-20 per market, 10y fetch, purged WF "
                       "train504/embargo20/test126; survivorship "
                       "bias (today's core backwards); full "
                       "Nifty1000/S&P500 PIT backtest not run",
           "markets": markets, "forward_paper": paper,
           "parity": parity, "verdict": verdict}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "docs", "phase4_results.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print("wrote", path)


if __name__ == "__main__":
    main()
