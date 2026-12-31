"""Trader agent: converts analyst scores + debate into a concrete proposal
(entry/target/stop). Levels are arithmetic from ATR/support/resistance,
never free-form LLM numbers."""

import math


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def trader_proposal(tech: dict, debate: dict) -> dict:
    tech = tech if isinstance(tech, dict) else {}
    debate = debate if isinstance(debate, dict) else {}
    entry = _num(tech.get("price"))
    atr = _num(tech.get("atr"))
    from core.execution import trader_levels
    stop, target, risk = trader_levels(entry, atr, tech.get("support"),
                                       tech.get("resistance"))
    # Fail closed: corrupt entry/ATR gives NaN levels (downstream gates
    # reject them), but the proposal itself must never say BUY on them.
    levels_ok = all(math.isfinite(v) for v in (entry, atr, stop, target, risk)) \
        and entry > 0 and atr > 0 and risk > 0
    proposed = "BUY" if levels_ok and debate.get("verdict") != "bear" else "HOLD"
    atr_mult = round(risk / atr, 1) if levels_ok else 0.0
    return {"proposed_action": proposed, "entry": round(entry, 2),
            "target": round(target, 2), "stop_loss": round(stop, 2),
            "risk_per_share": round(risk, 2),
            "risk_reward": round((target - entry) / risk, 2) if levels_ok else 0.0,
            "rationale": f"stop {atr_mult}xATR below entry; "
                         f"target at resistance/2-3R clamp"}
