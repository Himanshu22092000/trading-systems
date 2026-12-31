"""Bull vs bear debate (TradingAgents) + persona committee (ai-hedge-fund).

Deterministic: bull argues from the strongest analyst evidence, bear from
the weakest + red flags, over two rounds (opening + rebuttal). Output is a
bounded debate_modifier in [-10, +10]; it can tilt confidence, never create
a BUY past the veto. Optional llm callable may add narrative only.
"""
import math

def _finite(value):
    """Finite float or None. Corrupt debate inputs fail closed: a NaN
    committee modifier used to clamp to +10 (min(10, NaN) keeps 10),
    faking a max-bullish debate, and non-numeric values crashed the scan."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None

def _report(reports, name):
    r = reports.get(name) if isinstance(reports, dict) else None
    r = r if isinstance(r, dict) else {}
    score = _finite(r.get("score"))
    evidence = r.get("evidence")
    flags = r.get("red_flags")
    return {
        "agent": r.get("agent") or name,
        # Corrupt/missing score abstains neutral (engine veto still sees
        # the original report); finite scores clamp to the 0-100 contract.
        "score": 50.0 if score is None else max(0.0, min(100.0, score)),
        "evidence": list(evidence) if isinstance(evidence, (list, tuple)) else [],
        "red_flags": list(flags) if isinstance(flags, (list, tuple)) else [],
    }

def _side(name, points, strength):
    return {"side": name, "points": points, "strength": round(strength, 1)}

def bull_bear_debate(reports: dict, committee: dict, llm=None) -> dict:
    f, t = _report(reports, "fundamentals"), _report(reports, "technical")
    n, s = _report(reports, "news"), _report(reports, "sentiment")
    committee = committee if isinstance(committee, dict) else {}
    bull_pts, bear_pts = [], []
    for r in (f, t, n, s):
        evidence = r["evidence"][0] if r["evidence"] else "no evidence"
        if r["score"] >= 60:
            bull_pts.append(f"{r['agent']} {r['score']:.0f}: {evidence}")
        if r["score"] <= 45:
            bear_pts.append(f"{r['agent']} {r['score']:.0f}: {evidence}")
    for flag in f["red_flags"]:
        bear_pts.append(f"red flag: {flag}")
    votes = committee.get("votes")
    for v in votes if isinstance(votes, (list, tuple)) else []:
        if not isinstance(v, dict):
            continue
        (bull_pts if v.get("signal") == "BUY" else
         bear_pts if v.get("signal") == "SELL" else []).append(
            f"{v.get('agent') or 'persona'} votes {v.get('signal')} "
            f"({v.get('reasoning') or ''})")
    bull_strength = max(0.0, (f["score"] + t["score"]) / 2 - 50)
    bear_strength = max(0.0, 50 - (f["score"] + t["score"]) / 2) \
        + 8 * len(f["red_flags"])
    rounds = [
        {"round": 1, "bull": _side("bull", bull_pts[:4], bull_strength),
         "bear": _side("bear", bear_pts[:4], bear_strength)},
        {"round": 2,
         "bull_rebuttal": ("Fundamentals gate is the binding constraint; "
                           "momentum without it does not qualify."
                           if f["score"] < 55 else
                           "Quality + trend agree; dip risk is sizing, not thesis."),
         "bear_rebuttal": ("Valuation/tail-risk votes cap conviction; "
                           "confidence is capped at 74 by design (Phase 3 calibration).")},
    ]
    net = bull_strength - bear_strength
    # Anchored on the persona committee (original calibration); bull/bear
    # net strength only nudges. Prevents debate-driven confidence inflation.
    # Corrupt committee modifier = no tilt (0), never a clamped extreme.
    anchor = _finite(committee.get("debate_modifier"))
    modifier = round(max(-10.0, min(10.0,
                       (anchor or 0.0) + net / 12.0)), 1)
    out = {"rounds": rounds, "debate_modifier": modifier,
           "verdict": "bull" if modifier > 2 else "bear" if modifier < -2 else "split"}
    if llm is not None:  # narrative only; modifier already fixed above
        try:
            out["llm_narrative"] = str(llm(
                f"Summarise this bull/bear debate in 3 lines: {rounds}"))[:2000]
        except Exception as e:
            out["llm_narrative"] = f"unavailable: {e}"
    return out
