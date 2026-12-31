"""Risk team: aggressive / neutral / conservative reviewers (TradingAgents)
reading the same proposal, then the deterministic veto decides. Reviewers
can only recommend downgrade; they cannot upgrade past core.engine veto."""
import math
from core.engine import Candidate, Scores, veto_reasons, confidence

def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False

def risk_review(candidate: Candidate, scores: Scores, proposal: dict) -> dict:
    # Corrupt inputs fail closed: a missing/non-dict proposal crashed
    # with KeyError/TypeError and took the scan down; a non-numeric
    # fundamental crashed the conservative comparison. Never approve.
    action = proposal.get("proposed_action") \
        if isinstance(proposal, dict) else None
    conf = confidence(scores) if scores is not None else 0
    if action == "BUY" and (candidate is None or scores is None):
        vetoes = ["invalid_candidate_or_scores"]
    elif action == "BUY":
        vetoes = veto_reasons(candidate, scores)
    elif action in ("HOLD", "SELL"):
        vetoes = []
    else:
        vetoes = ["invalid_proposal"]
    rr = candidate.risk_reward if candidate is not None else 0.0
    fundamental = getattr(scores, "fundamental", None)
    reviewers = [
        {"stance": "aggressive",
         "view": "take it" if conf >= 65 and not vetoes else "pass",
         "note": f"confidence {conf}/100, RR {rr:.2f}"},
        {"stance": "neutral",
         "view": "take it" if conf >= 65 and not vetoes else "wait",
         "note": "65+ is the v2 live+backtest entry bar; below that, watchlist only"},
        {"stance": "conservative",
         "view": "take it" if conf >= 75 and not vetoes
                 and _finite(fundamental) and float(fundamental) >= 70
                 else "wait",
         "note": "wants quality (F>=70) and high conviction together"},
    ]
    return {"reviewers": reviewers, "veto_reasons": vetoes,
            "approved": action == "BUY" and not vetoes}
