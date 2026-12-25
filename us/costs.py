"""US equity cost model: zero commission, SEC fee + FINRA TAF on sells,
FX conversion spread for an India-based investor via INDmoney (~0.3%/order
observed Dec 2026), slippage reserve. Gemini baseline ~0.25% round trip
excluding FX; with FX closer to 0.6-0.8% — small US trades are expensive."""
def round_trip_cost_pct(price=100, qty=10, slippage_pct=0.10,
                        fx_spread_pct=0.0):
    value = price * qty
    sec_fee = 0.0000278 * value       # sell side
    taf = min(0.000166 * qty, 8.30)   # sell side
    total = sec_fee + taf
    return round(total / value * 100 + 2 * slippage_pct
                 + 2 * fx_spread_pct, 3)

BASELINE_RT_PCT = 0.25
