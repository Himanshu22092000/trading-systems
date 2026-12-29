"""Phase 3 ablation runner. Pre-registered: docs/PHASE3_PREREGISTRATION.md
Usage: .venv/bin/python phase3_ablation.py [--fund-n 250]
Technical/factors: full liquid universe, 5y cached bars.
Fundamental/combined/confidence: systematic sample (every k-th symbol)
because PIT statement/EDGAR fetch per name is the bottleneck; sample
size and coverage reported, never silently extrapolated."""
import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from india.universe import UNIVERSE as IN
from us.universe import UNIVERSE as US
from core.data import fetch_many, india_statements, edgar_facts
from core.ablation import collect, ablate, confidence_buckets, dsr_for


def prefetch_fund(market, tickers):
    fn = india_statements if market == "IN" else edgar_facts
    def one(tk):
        try:
            fn(tk); return tk, True
        except Exception as e:
            return tk, str(e)[:80]
    with ThreadPoolExecutor(max_workers=5) as ex:
        res = dict(ex.map(one, tickers))
    return [t for t, ok in res.items() if ok is True]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fund-n", type=int, default=250)
    a = ap.parse_args()
    out = {}
    for market, universe in (("IN", IN), ("US", US)):
        t0 = time.time()
        frames = fetch_many(universe, range_="5y", workers=10,
                            max_age_h=24 * 30)
        ok = {k: v for k, v in frames.items()
              if not isinstance(v, Exception)}
        step = max(1, len(universe) // a.fund_n)
        sample = universe[::step][:a.fund_n]
        fund_ok = prefetch_fund(market, sample)
        panel = collect(ok, market, fund_tickers=fund_ok)
        out[market] = {
            "universe": len(universe), "fetched_5y": len(ok),
            "fund_sample_requested": len(sample),
            "fund_sample_fetched": len(fund_ok),
            "panel_rows": len(panel),
            "panel_tickers": int(panel.ticker.nunique()) if len(panel) else 0,
            "periods": int(panel.period.nunique()) if len(panel) else 0,
            "date_range": [str(panel.date.min()), str(panel.date.max())]
            if len(panel) else None,
            "ablation": ablate(panel),
            "confidence_buckets": confidence_buckets(panel),
            "dsr_combined": dsr_for(panel, "combined_ft"),
            "dsr_fundamental": dsr_for(panel, "fundamental"),
            "seconds": round(time.time() - t0, 1),
        }
        print(market, out[market]["fetched_5y"], "panel",
              out[market]["panel_rows"], "periods",
              out[market]["periods"], flush=True)
    print(json.dumps(out, indent=1))
    with open("docs/phase3_results.json", "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
