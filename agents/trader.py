"""Trader agent: converts analyst scores + debate into a concrete proposal
(entry/target/stop). Levels are arithmetic from ATR/support/resistance,
never free-form LLM numbers."""

def trader_proposal(tech: dict, debate: dict) -> dict:
    entry = tech["price"]
    atr = tech["atr"]
    from core.execution import trader_levels
    stop, target, risk = trader_levels(entry, atr, tech["support"],
                                       tech["resistance"])
    proposed = "BUY" if debate["verdict"] != "bear" else "HOLD"
    atr_mult = round(risk / atr, 1) if atr > 0 else 0.0
    return {"proposed_action": proposed, "entry": round(entry, 2),
            "target": round(target, 2), "stop_loss": round(stop, 2),
            "risk_per_share": round(risk, 2),
            "risk_reward": round((target - entry) / risk, 2) if risk > 0 else 0.0,
            "rationale": f"stop {atr_mult}xATR below entry; "
                         f"target at resistance/2-3R clamp"}
