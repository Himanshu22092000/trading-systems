"""Portfolio manager: final word within runtime clamps. Applies position
sizing / exposure / drawdown checks from core.risk against the paper book.
Approves a paper position or downgrades to HOLD with reasons. No broker."""
from core.risk import position_size, exposure_check, drawdown_state

def portfolio_decision(sig: dict, capital: float, held: list,
                       sector: str = None, equity_curve: list = None) -> dict:
    if sig["action"] != "BUY":
        return {"decision": sig["action"], "reasons": sig.get("veto_reasons", [])}
    sizing = position_size(capital, sig["entry"], sig["stop_loss"])
    reasons = list(sizing.reasons)
    reasons += exposure_check(held, capital, sizing.position_value, sector)
    if equity_curve:
        from config import RISK
        dd = drawdown_state(
            [e for _, e in equity_curve],
            halt_pct=RISK.max_drawdown_halt_pct,
            reset_pct=RISK.drawdown_reset_pct,
            dates=[ts for ts, _ in equity_curve],
            rebase_after_days=RISK.drawdown_rebase_days)
        if dd["halted"]:
            reasons.append(f"drawdown_halt:{dd['drawdown_pct']}%")
    if sig.get("ticker") and any(p["ticker"] == sig["ticker"] for p in held):
        reasons.append("already_held")
    if reasons:
        return {"decision": "HOLD", "reasons": reasons}
    return {"decision": "BUY", "reasons": [], "quantity": sizing.quantity,
            "position_value": sizing.position_value,
            "risk_amount": sizing.risk_amount,
            "risk_pct_of_capital": round(sizing.risk_amount / capital * 100, 2)}
