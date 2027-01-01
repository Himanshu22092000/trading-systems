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
    reasons = []
    # Parity with engine.veto_reasons: NaN comparisons are False, so a
    # NaN adtv slipped past the liquidity floor and Book A said BUY
    # where the live engine vetoed invalid_market_data — corrupting
    # the A/B overlay measurement this split exists for.
    import math
    def _finite(*values):
        # bool is not a score/price: True counted as 1.0.
        # Real numbers only: bool True counted as 1.0 and string "2"
        # passed float() then crashed the threshold comparison.
        return all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) for v in values)
    # Corrupt candidate (None / missing attrs) must HOLD, not crash.
    get = lambda name: getattr(candidate, name, None)
    scores_ok = _finite(f_score, t_score)
    # String scores crashed hist_confidence before invalid_scores.
    conf = hist_confidence(f_score, t_score, 0.0) if scores_ok else 0
    market_ok = _finite(get("entry"), get("target"),
                        get("stop_loss"), get("adtv"))
    if not scores_ok:
        reasons.append("invalid_scores")
    if not market_ok:
        reasons.append("invalid_market_data")
    if scores_ok and f_score < RISK.min_fundamental:
        reasons.append("fundamentals_below_55")
    raw_flags = get("red_flags")
    if raw_flags is None:
        flags = []
    elif isinstance(raw_flags, str):
        flags = [raw_flags]
    elif isinstance(raw_flags, (list, tuple, set)):
        flags = [str(f) for f in raw_flags]
    else:  # corrupt container (e.g. int) crashed iteration: fail closed
        flags = ["invalid_red_flags"]
    if flags:
        reasons.append("red_flags:" + ",".join(flags))
    if conf < RISK.min_confidence_buy:
        reasons.append("confidence_below_65")
    mkt = MARKETS.get(get("market")) if isinstance(get("market"), str) else None
    if mkt is None:
        reasons.append("invalid_market")
    elif market_ok and (get("adtv") < mkt.min_adtv
                        or get("entry") < mkt.min_price):
        reasons.append(f"illiquid_{str(get('market')).lower()}")
    # NaN risk_reward passed the floor (NaN comparisons are False)
    # and Book A said BUY; a string crashed the comparison.
    if not _finite(get("risk_reward")):
        reasons.append("invalid_risk_reward")
    elif get("risk_reward") < RISK.min_risk_reward:
        reasons.append("risk_reward_below_1.8")
    if get("earnings_within_48h"):
        reasons.append("earnings_within_48h")
    if get("circuit_last_session"):
        reasons.append("circuit_last_session")
    if get("extended"):
        reasons.append("extended_above_ema20_8pct")
    return {"action": "HOLD" if reasons else "BUY", "confidence": conf,
            "veto_reasons": reasons,
            "f_score": round(f_score, 1) if scores_ok else None,
            "t_score": round(t_score, 1) if scores_ok else None}

def split_books(f_score, t_score, candidate, live_action,
                live_confidence, live_veto_reasons, debate_modifier=0.0,
                swarm_quorum_met=None):
    a = book_a(f_score, t_score, candidate)
    # Bare-string veto reasons exploded per character; a non-iterable
    # crashed. Corrupt container = no usable reasons, never chars.
    if isinstance(live_veto_reasons, str):
        live_veto_reasons = [live_veto_reasons]
    elif not isinstance(live_veto_reasons, (list, tuple, set)):
        live_veto_reasons = []
    else:
        live_veto_reasons = list(live_veto_reasons)
    overlay_reasons = [r for r in live_veto_reasons
                       if r not in a["veto_reasons"]]
    # Corrupt live confidence crashed the delta or stored NaN in the
    # overlay measurement; corrupt = unknown (None), never a number.
    import math
    def _num(v):
        if isinstance(v, bool):  # True stored as confidence 1.0
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None
    live_conf, debate = _num(live_confidence), _num(debate_modifier)
    return {
        "book_a": a,
        "book_b": {"action": live_action, "confidence": live_conf,
                   "veto_reasons": live_veto_reasons,
                   "debate_modifier": debate if debate is not None else 0.0,
                   "swarm_quorum_met": swarm_quorum_met},
        "overlay_delta_confidence": (live_conf - a["confidence"]
                                     if live_conf is not None else None),
        "overlay_changed_action": live_action != a["action"],
        "overlay_reasons": overlay_reasons,
    }
