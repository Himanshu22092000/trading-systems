"""Risk team: aggressive / neutral / conservative reviewers (TradingAgents)
reading the same proposal, then the deterministic veto decides. Reviewers
can only recommend downgrade; they cannot upgrade past core.engine veto."""
from core.engine import Candidate, Scores, veto_reasons, confidence

def risk_review(candidate: Candidate, scores: Scores, proposal: dict) -> dict:
    conf = confidence(scores)
    vetoes = veto_reasons(candidate, scores) \
        if proposal["proposed_action"] == "BUY" else []
    reviewers = [
        {"stance": "aggressive",
         "view": "take it" if conf >= 65 and not vetoes else "pass",
         "note": f"confidence {conf}/100, RR {candidate.risk_reward:.2f}"},
        {"stance": "neutral",
         "view": "take it" if conf >= 65 and not vetoes else "wait",
         "note": "65+ is the v2 live+backtest entry bar; below that, watchlist only"},
        {"stance": "conservative",
         "view": "take it" if conf >= 75 and not vetoes
                 and scores.fundamental >= 70 else "wait",
         "note": "wants quality (F>=70) and high conviction together"},
    ]
    return {"reviewers": reviewers, "veto_reasons": vetoes,
            "approved": proposal["proposed_action"] == "BUY" and not vetoes}
