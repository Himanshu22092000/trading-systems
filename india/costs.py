"""India delivery-equity cost model (all-in, discount broker approx).
STT 0.1% both sides, exchange txn ~0.003%, SEBI, stamp, GST, DP charge.
Gemini baseline: ~0.42% round trip including slippage reserve."""
def round_trip_cost_pct(price=1000, qty=100, slippage_pct=0.15):
    value = price * qty
    stt = 0.001 * value * 2
    exchange = 0.00003 * value * 2
    sebi = 0.000001 * value * 2
    stamp = 0.00015 * value          # buy side
    brokerage = 0                     # delivery usually zero (discount)
    dp = 15.34                        # per sell scrip per day approx
    gst = 0.18 * (exchange + sebi + brokerage)
    total = stt + exchange + sebi + stamp + dp + gst
    return round(total / value * 100 + 2 * slippage_pct, 3)

BASELINE_RT_PCT = 0.42
