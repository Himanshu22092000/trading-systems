import sys, random, time; sys.path.insert(0, ".")
from core.swarm import (vote, abstain, consensus, run_pods, swarm_map,
                        analyst_votes, persona_votes)

def V(agent, pod, action, score):
    return vote(agent, pod, "TEST", action, score, ["ev"],
                "dissent" if action == "SELL" else None)

def strong_votes():
    return [
        V("fundamentals", "analyst", "BUY", 85),
        V("technical", "analyst", "BUY", 80),
        V("news", "analyst", "HOLD", 52),
        V("sentiment", "analyst", "HOLD", 52),
        V("Buffett", "persona", "BUY", 90),
        V("Graham", "persona", "HOLD", 60),
        V("Lynch", "persona", "BUY", 70),
        V("Taleb", "persona", "HOLD", 60),
        V("bull_bear_debate", "adversarial", "BUY", 65),
        V("risk_gatekeeper", "gatekeeper", "BUY", 80),
    ]

# Quorum met -> BUY, agreement string, capped confidence
c = consensus(strong_votes())
assert c["action"] == "BUY" and c["quorum_met"], c
assert c["agreement"] == "6B/4H/0S", c["agreement"]
assert 0 < c["consensus_confidence"] <= 85

# Determinism: shuffled vote order -> identical consensus
for seed in range(5):
    vs = strong_votes(); random.Random(seed).shuffle(vs)
    assert consensus(vs) == c, seed

# Analyst quorum fails: only 1 analyst BUY
vs = strong_votes(); vs[1] = V("technical", "analyst", "HOLD", 55)
c2 = consensus(vs)
assert c2["action"] == "HOLD" and not c2["quorum"]["analyst"], c2

# Persona quorum fails: 2 persona SELLs
vs = strong_votes()
vs[5] = V("Graham", "persona", "SELL", 25)
vs[7] = V("Taleb", "persona", "SELL", 30)
c3 = consensus(vs)
assert c3["action"] == "HOLD" and not c3["quorum"]["persona"], c3
assert len(c3["dissent"]) == 2

# Debate bear blocks
vs = strong_votes(); vs[8] = V("bull_bear_debate", "adversarial", "SELL", 35)
assert not consensus(vs)["quorum"]["debate"]

# Veto supreme: perfect votes + veto reasons -> HOLD
c4 = consensus(strong_votes(), veto_reasons=["red_flags:negative_fcf"])
assert c4["action"] == "HOLD" and not c4["quorum"]["veto_clear"], c4

# Dissent penalty: adding SELL dissent lowers consensus confidence
vs = strong_votes(); vs[5] = V("Graham", "persona", "SELL", 25)
assert consensus(vs)["consensus_confidence"] < c["consensus_confidence"]
assert consensus(vs)["dissent_penalty"] > c["dissent_penalty"]

# Abstention: failed analyst shrinks denominator, quorum can still pass
vs = strong_votes()
vs[2] = abstain("news", "analyst", "TEST", RuntimeError("feed down"))
c5 = consensus(vs)
assert c5["action"] == "BUY" and c5["counts"]["ABSTAIN"] == 1, c5
assert any("abstain" in d["reason"] for d in c5["dissent"])

# run_pods: parallel, failure isolated, declared-order results
def boom(): raise ValueError("agent died")
out = run_pods({"slow": lambda: (time.sleep(0.05), 1)[1],
                "bad": boom, "fast": lambda: 3}, workers=3)
assert out["slow"] == 1 and out["fast"] == 3
assert isinstance(out["bad"], ValueError)

# run_pods timeout -> TimeoutError instance, no crash
out = run_pods({"hang": lambda: time.sleep(1)}, timeout=0.05)
assert isinstance(out["hang"], TimeoutError)

# swarm_map: input order preserved despite completion order; errors slotted
def worker(i):
    time.sleep(0.02 * (5 - i))  # later items finish first
    if i == 2: raise RuntimeError("nope")
    return i * 10
res = swarm_map(list(range(5)), worker, workers=5)
assert res[0] == 0 and res[1] == 10 and isinstance(res[2], RuntimeError)
assert res[3] == 30 and res[4] == 40

# Vote builders from real report/committee shapes
reports = {n: {"agent": n, "score": s, "evidence": ["e"], "red_flags": []}
           for n, s in [("fundamentals", 85), ("technical", 80),
                        ("news", 40), ("sentiment", 52)]}
av = analyst_votes(reports, "TEST")
assert [v["action"] for v in av] == ["BUY", "BUY", "SELL", "HOLD"], av
com = {"votes": [{"agent": "Buffett", "signal": "BUY", "score": 90,
                  "reasoning": "quality"}]}
pv = persona_votes(com, "TEST")
assert pv[0]["pod"] == "persona" and pv[0]["confidence"] == 80

print("swarm tests pass", c["agreement"], c["consensus_confidence"])
