"""Book A (core quant) vs Book B (overlay) split (Gemini Phase A).

Book A = exactly what the backtest can reproduce: fundamental +
technical pillars renormalised 54/46 (hist_confidence), hard gates
(fundamental>=55, no red flags, confidence>=65, liquidity, RR>=1.8,
earnings-48h, circuit, extended). No news/sentiment/debate/persona/
swarm. Book B = full live pipeline (news+sentiment 35%, debate
modifier, persona committee, swarm quorum downgrade).
Logging both per signal measures overlay value forward instead of
assuming it; neither book's rules change here.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS, RISK

def book_a(f_score, t_score, candidate):
    """candidate: core.engine.Candidate. Returns core-quant verdict."""
    from .backtest import hist_confidence
    conf = hist_confidence(f_score, t_score, 0.0)
    reasons = []
    # Parity with engine.veto_reasons: NaN comparisons are False, so a
    # NaN adtv slipped past the liquidity floor and Book A said BUY
    # where the live engine vetoed invalid_market_data — corrupting
    # the A/B overlay measurement this split exists for.
    import math
    def _finite(*values):
        try:
            return all(math.isfinite(float(v)) for v in values)
        except (TypeError, ValueError):
            return False
    scores_ok = _finite(f_score, t_score)
    market_ok = _finite(candidate.entry, candidate.target,
                        candidate.stop_loss, candidate.adtv)
    if not scores_ok:
        reasons.append("invalid_scores")
    if not market_ok:
        reasons.append("invalid_market_data")
    if scores_ok and f_score < RISK.min_fundamental:
        reasons.append("fundamentals_below_55")
    if candidate.red_flags:
        reasons.append("red_flags:" + ",".join(candidate.red_flags))
    if conf < RISK.min_confidence_buy:
        reasons.append("confidence_below_65")
    mkt = MARKETS[candidate.market]
    if market_ok and (candidate.adtv < mkt.min_adtv
                      or candidate.entry < mkt.min_price):
        reasons.append(f"illiquid_{candidate.market.lower()}")
    if candidate.risk_reward < RISK.min_risk_reward:
        reasons.append("risk_reward_below_1.8")
    if candidate.earnings_within_48h:
        reasons.append("earnings_within_48h")
    if candidate.circuit_last_session:
        reasons.append("circuit_last_session")
    if candidate.extended:
        reasons.append("extended_above_ema20_8pct")
    return {"action": "HOLD" if reasons else "BUY", "confidence": conf,
            "veto_reasons": reasons,
            "f_score": round(f_score, 1) if scores_ok else None,
            "t_score": round(t_score, 1) if scores_ok else None}

def split_books(f_score, t_score, candidate, live_action,
                live_confidence, live_veto_reasons, debate_modifier=0.0,
                swarm_quorum_met=None):
    a = book_a(f_score, t_score, candidate)
    overlay_reasons = [r for r in (live_veto_reasons or [])
                       if r not in a["veto_reasons"]]
    return {
        "book_a": a,
        "book_b": {"action": live_action, "confidence": live_confidence,
                   "veto_reasons": list(live_veto_reasons or []),
                   "debate_modifier": debate_modifier,
                   "swarm_quorum_met": swarm_quorum_met},
        "overlay_delta_confidence": live_confidence - a["confidence"],
        "overlay_changed_action": live_action != a["action"],
        "overlay_reasons": overlay_reasons,
    }
