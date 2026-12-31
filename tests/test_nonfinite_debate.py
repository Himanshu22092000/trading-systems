import sys
sys.path.insert(0, ".")
from agents.debate import bull_bear_debate

NAN, INF = float("nan"), float("inf")

def reports(f=50, t=50, n=50, s=50):
    return {name: {"agent": name, "score": score, "evidence": ["ev"],
                   "red_flags": []}
            for name, score in (("fundamentals", f), ("technical", t),
                                ("news", n), ("sentiment", s))}

# Corrupt committee modifier = no tilt, never clamped to +10 (NaN/inf)
# and never a crash (non-numeric/None/missing).
for bad in (NAN, INF, -INF, "x", None, True):
    d = bull_bear_debate(reports(), {"votes": [], "debate_modifier": bad})
    assert d["debate_modifier"] == 0.0 and d["verdict"] == "split", (bad, d)
assert bull_bear_debate(reports(), {})["debate_modifier"] == 0.0
assert bull_bear_debate(None, None)["debate_modifier"] == 0.0
# Finite out-of-range modifier still clamps to the [-10, +10] bound.
assert bull_bear_debate(reports(), {"votes": [],
                        "debate_modifier": 99})["debate_modifier"] == 10.0
assert bull_bear_debate(reports(), {"votes": [],
                        "debate_modifier": -99})["debate_modifier"] == -10.0

# Corrupt analyst scores abstain neutral: no fake bull/bear strength and
# the rebuttal must not claim quality+trend agree on a NaN fundamentals.
for bad in (NAN, INF, "x", None):
    d = bull_bear_debate(reports(f=bad, t=bad),
                         {"votes": [], "debate_modifier": 0})
    assert d["debate_modifier"] == 0.0, (bad, d)
    assert "binding constraint" in d["rounds"][1]["bull_rebuttal"]
# Finite scores clamp to the 0-100 contract (1000 cannot fake strength).
d = bull_bear_debate(reports(f=1000, t=1000),
                     {"votes": [], "debate_modifier": 0})
assert d["rounds"][0]["bull"]["strength"] == 50.0

# Malformed reports/votes/evidence/flags never crash the scan.
d = bull_bear_debate(
    {"fundamentals": {"score": 70, "evidence": [], "red_flags": "junk"},
     "technical": "junk", "news": {"score": 30}},
    {"votes": ["junk", {"signal": "BUY"}, {"agent": "a", "signal": "SELL",
                                           "reasoning": "r"}],
     "debate_modifier": 1})
assert -10 <= d["debate_modifier"] <= 10 and len(d["rounds"]) == 2

# Valid inputs unchanged: strong F/T + committee anchor tilts bullish.
d = bull_bear_debate(reports(f=80, t=80, n=70, s=70),
                     {"votes": [{"agent": "buffett", "signal": "BUY",
                                 "reasoning": "moat"}],
                      "debate_modifier": 4})
assert d["debate_modifier"] == 6.5 and d["verdict"] == "bull", d
print("test_nonfinite_debate OK")
