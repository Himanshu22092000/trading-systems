"""Portfolio manager: final word within runtime clamps. Applies position
sizing / exposure / drawdown checks from core.risk against the paper book.
Approves a paper position or downgrades to HOLD with reasons. No broker."""
from core.risk import position_size, exposure_check, drawdown_state

def _reasons(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return []

def portfolio_decision(sig: dict, capital: float, held: list,
                       sector: str = None, equity_curve: list = None) -> dict:
    # Corrupt inputs fail closed: a missing/non-dict signal, corrupt
    # held rows or malformed equity rows crashed the scan, and a bare
    # string veto_reasons leaked through as a string, not a list.
    # Unknown exposure is never treated as no exposure.
    if not isinstance(sig, dict) or not isinstance(sig.get("action"), str):
        return {"decision": "HOLD", "reasons": ["invalid_signal"]}
    if sig["action"] != "BUY":
        return {"decision": sig["action"],
                "reasons": _reasons(sig.get("veto_reasons", []))}
    if not isinstance(held, (list, tuple)) \
            or any(not isinstance(p, dict) for p in held):
        return {"decision": "HOLD", "reasons": ["invalid_held_positions"]}
    held = list(held)
    sizing = position_size(capital, sig.get("entry"), sig.get("stop_loss"))
    reasons = list(sizing.reasons)
    reasons += exposure_check(held, capital, sizing.position_value, sector)
    if equity_curve:
        rows = list(equity_curve) \
            if isinstance(equity_curve, (list, tuple)) else None
        if rows is None or any(
                not isinstance(r, (list, tuple)) or len(r) != 2
                for r in rows):
            reasons.append("invalid_equity_curve")
        else:
            from config import RISK
            dd = drawdown_state(
                [e for _, e in rows],
                halt_pct=RISK.max_drawdown_halt_pct,
                reset_pct=RISK.drawdown_reset_pct,
                dates=[ts for ts, _ in rows],
                rebase_after_days=RISK.drawdown_rebase_days)
            if dd["halted"]:
                reasons.append(f"drawdown_halt:{dd['drawdown_pct']}%")
    if sig.get("ticker") and any(p.get("ticker") == sig["ticker"]
                                 for p in held):
        reasons.append("already_held")
    if reasons:
        return {"decision": "HOLD", "reasons": reasons}
    return {"decision": "BUY", "reasons": [], "quantity": sizing.quantity,
            "position_value": sizing.position_value,
            "risk_amount": sizing.risk_amount,
            "risk_pct_of_capital": round(sizing.risk_amount / capital * 100, 2)}
