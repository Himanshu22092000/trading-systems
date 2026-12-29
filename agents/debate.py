"""Bull vs bear debate (TradingAgents) + persona committee (ai-hedge-fund).

Deterministic: bull argues from the strongest analyst evidence, bear from
the weakest + red flags, over two rounds (opening + rebuttal). Output is a
bounded debate_modifier in [-10, +10]; it can tilt confidence, never create
a BUY past the veto. Optional llm callable may add narrative only.
"""

def _side(name, points, strength):
    return {"side": name, "points": points, "strength": round(strength, 1)}

def bull_bear_debate(reports: dict, committee: dict, llm=None) -> dict:
    f, t = reports["fundamentals"], reports["technical"]
    n, s = reports["news"], reports["sentiment"]
    bull_pts, bear_pts = [], []
    for r in (f, t, n, s):
        if r["score"] >= 60:
            bull_pts.append(f"{r['agent']} {r['score']:.0f}: {r['evidence'][0]}")
        if r["score"] <= 45:
            bear_pts.append(f"{r['agent']} {r['score']:.0f}: {r['evidence'][0]}")
    for flag in f["red_flags"]:
        bear_pts.append(f"red flag: {flag}")
    for v in committee["votes"]:
        (bull_pts if v["signal"] == "BUY" else
         bear_pts if v["signal"] == "SELL" else []).append(
            f"{v['agent']} votes {v['signal']} ({v['reasoning']})")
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
    modifier = round(max(-10.0, min(10.0,
                       committee["debate_modifier"] + net / 12.0)), 1)
    out = {"rounds": rounds, "debate_modifier": modifier,
           "verdict": "bull" if modifier > 2 else "bear" if modifier < -2 else "split"}
    if llm is not None:  # narrative only; modifier already fixed above
        try:
            out["llm_narrative"] = str(llm(
                f"Summarise this bull/bear debate in 3 lines: {rounds}"))[:2000]
        except Exception as e:
            out["llm_narrative"] = f"unavailable: {e}"
    return out
