"""Trader agent: converts analyst scores + debate into a concrete proposal
(entry/target/stop). Levels are arithmetic from ATR/support/resistance,
never free-form LLM numbers."""

def trader_proposal(tech: dict, debate: dict) -> dict:
    entry = tech["price"]
    atr = tech["atr"]
    # Stop: wider of swing support and 2xATR, clamped to [0.5, 3]xATR away.
    raw_stop = min(tech["support"], entry - 2 * atr) \
        if tech["support"] < entry else entry - 2 * atr
    stop = max(entry - 3 * atr, min(entry - 0.5 * atr, raw_stop))
    risk = entry - stop
    target = min(max(tech["resistance"], entry + 2 * risk), entry + 3 * risk)
    proposed = "BUY" if debate["verdict"] != "bear" else "HOLD"
    atr_mult = round(risk / atr, 1) if atr > 0 else 0.0
    return {"proposed_action": proposed, "entry": round(entry, 2),
            "target": round(target, 2), "stop_loss": round(stop, 2),
            "risk_per_share": round(risk, 2),
            "risk_reward": round((target - entry) / risk, 2) if risk > 0 else 0.0,
            "rationale": f"stop {atr_mult}xATR below entry; "
                         f"target at resistance/2-3R clamp"}
