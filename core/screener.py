"""Universe screener, two-stage for 1000-stock universes.

Stage 1 (all names): parallel daily-bar fetch (bounded concurrency,
12h disk cache), technicals + factors, liquidity/price prefilter,
pre-score = technical analyst score. Cheap, no fundamentals.
Stage 2 (shortlist, default top 100 eligible): fundamentals fetched
in parallel ONLY for the shortlist, live quotes in parallel when the
market is open, full agent pipeline per name.
Cross-sectional composite factor rank spans the whole universe
(time-series factors for all; fundamental factors where fetched).
Non-shortlisted names return a lightweight row (pre_score, stage)
instead of a full signal — the digest prints the shortlist.
Output dict shape for shortlisted names is unchanged.
"""
import math, time
from .factors import composite_rank, fundamental_factors, factors as ts_factors
from .data import fetch_many, fundamentals_many

SHORTLIST_N = 100
# Liquidity floors from config.py (single source, same as engine veto).
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS
MIN_ADTV = {k: v.min_adtv for k, v in MARKETS.items()}
MIN_PRICE = {k: v.min_price for k, v in MARKETS.items()}

def _real(v):
    """Finite real number, or None. Bool/string are corrupt, not 1.0/parsed."""
    import numbers
    if isinstance(v, bool) or not isinstance(v, numbers.Real):
        return None
    f = float(v)
    return f if math.isfinite(f) else None

def stage1_eligible(tech: dict, pre_score, market: str, n_bars: int) -> bool:
    """Liquidity/price prefilter, fail closed on corrupt values.

    inf ADTV (inf volume) passed `>= floor` and took a shortlist slot
    on a high pre-score from the remaining fields; a non-finite
    pre-score also breaks the ranked/light sorts (NaN comparisons).
    Bool/string values read as numbers (pre_score=True eligible),
    an unknown market crashed on the floor lookup, and a string
    n_bars crashed the comparison.
    """
    import numbers
    if not isinstance(tech, dict) or market not in MIN_ADTV:
        return False
    if isinstance(n_bars, bool) or not isinstance(n_bars, numbers.Integral):
        return False
    adtv, price, pre = _real(tech.get("adtv")), _real(tech.get("price")), \
        _real(pre_score)
    if adtv is None or price is None or pre is None:
        return False
    return (adtv >= MIN_ADTV[market] and price >= MIN_PRICE[market]
            and n_bars >= 60)

def analyse(ticker: str, market: str, **kw) -> dict:
    from agents.pipeline import run_pipeline
    return run_pipeline(ticker, market, **kw)

def scan(universe: list, market: str, shortlist_n: int = SHORTLIST_N,
         workers: int = 10, stats: dict = None) -> list:
    from agents.analysts import technical_analyst
    from core.indicators import technicals
    from core.calendar import is_market_open
    # Fail closed on corrupt scan args: unknown market crashed on the
    # config lookup, a bare-string universe iterated per character,
    # negative shortlist_n silently dropped eligible names from the
    # tail, and a non-dict stats crashed after the full scan ran.
    import numbers
    if market not in MARKETS or not isinstance(universe, (list, tuple)):
        return []
    for v in (shortlist_n, workers):
        if isinstance(v, bool) or not isinstance(v, numbers.Integral) \
                or v <= 0:
            return []
    if stats is not None and not isinstance(stats, dict):
        stats = None
    universe = list(universe)
    t0 = time.time()
    index_ticker = MARKETS[market].index_ticker
    frames = fetch_many(list(universe) + [index_ticker], workers=workers)
    index_frame = frames.pop(index_ticker, None)
    t_fetch = time.time() - t0

    stage1, factor_table, errors = {}, {}, []
    for tk in universe:
        df = frames.get(tk)
        if isinstance(df, Exception) or df is None:
            errors.append({"ticker": tk, "error": str(df)[:120]})
            continue
        try:
            tech, fac = technicals(df), ts_factors(df)
            pre = technical_analyst(tech, fac)["score"]
            eligible = stage1_eligible(tech, pre, market, len(df))
            if isinstance(pre, bool) or not (
                    isinstance(pre, (int, float)) and math.isfinite(pre)):
                pre = 0.0  # keep ranked/light sorts well-defined
            stage1[tk] = {"df": df, "tech": tech, "fac": fac,
                          "pre_score": pre, "eligible": eligible}
            factor_table[tk] = dict(fac)
        except Exception as e:
            errors.append({"ticker": tk, "error": str(e)[:120]})

    ranked = sorted((tk for tk in stage1 if stage1[tk]["eligible"]),
                    key=lambda tk: -stage1[tk]["pre_score"])
    shortlist = ranked[:shortlist_n] if len(universe) > shortlist_n else \
        [tk for tk in universe if tk in stage1]
    # small universes (CORE 20): full pipeline for every name, as before

    t1 = time.time()
    funds = fundamentals_many(shortlist, workers=5)
    market_open = is_market_open(market)
    quotes = {}
    if market_open:
        from core.live import live_quotes
        quotes = live_quotes(shortlist, workers=workers)

    # Swarm fan-out: shortlist grouped into sector pods, each name's
    # full agent swarm runs in parallel (bounded). Results are slotted
    # by input order — completion order never affects output. A failed
    # name becomes an error row, never a crashed scan.
    from core.swarm import swarm_map
    for tk in shortlist:
        fund = funds.get(tk)
        if isinstance(fund, Exception) or fund is None:
            fund = {}
            funds[tk] = fund
        factor_table[tk].update(fundamental_factors(fund))
    sector_pods = {}
    for tk in shortlist:
        sector_pods.setdefault(funds[tk].get("sector") or "unknown",
                               []).append(tk)

    def _run_one(tk):
        r = analyse(tk, market, df=stage1[tk]["df"], fund=funds[tk],
                    quote=quotes.get(tk), market_open=market_open,
                    parallel_pods=False)
        r["pre_score"] = stage1[tk]["pre_score"]
        r["stage"] = "shortlist"
        r["sector_pod"] = funds[tk].get("sector") or "unknown"
        return r

    results = []
    for tk, r in zip(shortlist, swarm_map(shortlist, _run_one,
                                          workers=workers, timeout=120)):
        if isinstance(r, Exception):
            errors.append({"ticker": tk, "error": str(r)[:120]})
        else:
            results.append(r)

    if len(factor_table) >= 3:
        ranks = composite_rank(factor_table)
        for r in results:
            if r["ticker"] in ranks:
                r["composite_rank"] = ranks[r["ticker"]]
    else:
        ranks = {}

    # Market-wide FinRL turbulence stress gate on top liquid names
    import pandas as pd
    from core.turbulence import turbulence_gate
    ret_cols = {tk: stage1[tk]["df"].Close.pct_change(fill_method=None)
                for tk in ranked[:30] if len(stage1[tk]["df"]) >= 120}
    if len(ret_cols) >= 3:
        ret_mat = pd.DataFrame(ret_cols).dropna()
        turb = turbulence_gate(ret_mat.values) if len(ret_mat) >= 120 else {
            "turbulence": 0.0, "threshold": None, "blocked": False,
            "note": "insufficient history"}
    else:
        turb = {"turbulence": 0.0, "threshold": None, "blocked": False,
                "note": "insufficient universe"}
    # Regime gate (Phase 1 backtest parity: index close > EMA50 for
    # new entries). Missing/corrupt index data fails closed.
    from core.turbulence import regime_gate
    if index_frame is None or isinstance(index_frame, Exception):
        regime = {"regime": "unknown", "risk_on": False,
                  "note": "index data unavailable: gate fails closed"}
    else:
        try:
            regime = regime_gate(list(index_frame.Close))
        except Exception:
            regime = {"regime": "unknown", "risk_on": False,
                      "note": "index data corrupt: gate fails closed"}
    for r in results:
        r["turbulence_blocked"] = bool(turb.get("blocked"))
        r["regime"] = regime.get("regime")
        r["regime_blocked"] = not regime.get("risk_on", False)

    light = [{"ticker": tk, "stage": "screened_out",
              "pre_score": stage1[tk]["pre_score"],
              "eligible": stage1[tk]["eligible"],
              "price": round(stage1[tk]["tech"]["price"], 2),
              "composite_rank": ranks.get(tk)}
             for tk in stage1 if tk not in shortlist]
    light.sort(key=lambda r: -r["pre_score"])

    if stats is not None:
        stats.update({
            "universe": len(universe), "fetched": len(stage1),
            "errors": len(errors), "eligible": len(ranked),
            "shortlist": len(shortlist), "market_open": market_open,
            "sector_pods": len(sector_pods),
            "turbulence": turb, "regime": regime,
            "fetch_secs": round(t_fetch, 1),
            "stage2_secs": round(time.time() - t1, 1),
            "total_secs": round(time.time() - t0, 1),
        })
    ok = sorted(results, key=lambda r: -r["confidence"])
    return ok + light + errors
