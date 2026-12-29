"""US equity cost model: zero commission, SEC fee + FINRA TAF on sells,
FX conversion spread for an India-based investor via INDmoney (~0.3%/order
observed Dec 2026), slippage reserve. Gemini baseline ~0.25% round trip
excluding FX; with FX closer to 0.6-0.8% — small US trades are expensive."""
def round_trip_cost_pct(price=100, qty=10, slippage_pct=0.10,
                        fx_spread_pct=0.0):
    import math
    # Fail closed on corrupt inputs (see india/costs.py): zero value
    # crashed, NaN/negative values returned NaN or understated costs.
    if not (math.isfinite(price) and price > 0
            and math.isfinite(qty) and qty > 0
            and math.isfinite(slippage_pct) and slippage_pct >= 0
            and math.isfinite(fx_spread_pct) and fx_spread_pct >= 0):
        raise ValueError("invalid price/qty/slippage_pct/fx_spread_pct")
    value = price * qty
    sec_fee = 0.0000278 * value       # sell side
    taf = min(0.000166 * qty, 8.30)   # sell side
    total = sec_fee + taf
    return round(total / value * 100 + 2 * slippage_pct
                 + 2 * fx_spread_pct, 3)

# Phase 1 parity baseline incl. FX buffer: 0.25 excl. FX + 0.60 FX = 0.85.
BASELINE_RT_PCT = 0.85
BASELINE_RT_PCT_EXCL_FX = 0.25
