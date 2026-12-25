"""Universe screener: runs the agent pipeline per ticker, then adds the
cross-sectional composite factor rank (Qlib-style) across the universe.
Output dict shape is backward-compatible with the original digest CLI."""
from .factors import composite_rank, fundamental_factors, factors as ts_factors
from .data import ohlcv, fundamentals

def analyse(ticker: str, market: str, **kw) -> dict:
    from agents.pipeline import run_pipeline
    return run_pipeline(ticker, market)

def scan(universe: list, market: str) -> list:
    results, factor_table = [], {}
    for tk in universe:
        try:
            r = analyse(tk, market)
            results.append(r)
            merged = dict(ts_factors(ohlcv(tk)))
            merged.update(fundamental_factors(fundamentals(tk)))
            factor_table[tk] = merged
        except Exception as e:
            results.append({"ticker": tk, "error": str(e)})
    if len(factor_table) >= 3:
        ranks = composite_rank(factor_table)
        for r in results:
            if r["ticker"] in ranks:
                r["composite_rank"] = ranks[r["ticker"]]
    ok = [r for r in results if "confidence" in r]
    err = [r for r in results if "error" in r]
    return sorted(ok, key=lambda r: -r["confidence"]) + err
