import math, sys
sys.path.insert(0, ".")
from core import swarm

NAN, INF = float("nan"), float("inf")

for bad in (None, "x", object()):
    v = swarm.vote("a", "analyst", "T", "BUY", bad, [])
    assert v["score"] == 50.0 and v["confidence"] == 0
assert swarm.vote("a", "analyst", "T", "BUY", 80, 5)["evidence"] == []

for reports in ({"fundamentals": {"score": "x"}},
                {"fundamentals": {"evidence": []}},
                {"fundamentals": {"score": NAN}},
                {"fundamentals": "junk"}, None):
    vs = swarm.analyst_votes(reports, "T")
    assert vs[0]["action"] == "ABSTAIN"
ok = swarm.analyst_votes({"fundamentals": {"score": 70,
                          "red_flags": [1, None]}}, "T")
assert ok[0]["action"] == "BUY" and "red flags" in ok[0]["dissent_reason"]

c = {"votes": [{"agent": "buffett"},
               {"agent": "lynch", "signal": "BUY", "score": INF,
                "reasoning": "r"},
               {"agent": "graham", "signal": "BUY", "score": 70,
                "reasoning": "r"}]}
vs = swarm.persona_votes(c, "T")
assert [v["action"] for v in vs] == ["ABSTAIN", "ABSTAIN", "BUY"]
assert swarm.persona_votes(None, "T") == []

for bad in ("x", NAN, INF, None):
    v = swarm.debate_vote({"verdict": "bull", "debate_modifier": bad}, "T")
    assert v["score"] == 50.0
assert swarm.debate_vote({"verdict": "bull", "debate_modifier": 99},
                         "T")["score"] == 80.0  # clamped to +10

def v(agent, pod, score):
    return {"agent": agent, "pod": pod, "ticker": "T", "action": "BUY",
            "score": score, "dissent_reason": None}
votes = [v("f", "analyst", 70), v("t", "analyst", 70),
         v("b", "persona", INF), v("d", "adversarial", 60),
         {"junk": True}, "junk"]
r = swarm.consensus(votes)
assert r["quorum"]["persona"] is False and r["action"] == "HOLD"
votes[2] = v("b", "persona", 70)
assert swarm.consensus(votes)["action"] == "BUY"
print("test_nonfinite_swarm_inputs OK")
