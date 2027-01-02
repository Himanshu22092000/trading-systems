import sys
sys.path.insert(0, ".")
from core import swarm

# Supreme gatekeeper fails closed: corrupt approval never reads as BUY.
for bad in ("false", "true", 1, [1], {"x": 1}):
    v = swarm.gatekeeper_vote({"approved": bad}, "T", [])
    assert v["action"] == "HOLD", bad
assert swarm.gatekeeper_vote({"approved": True}, "T", [])["action"] == "BUY"
assert swarm.gatekeeper_vote(None, "T", [])["action"] == "HOLD"
assert swarm.gatekeeper_vote({"approved": True}, "T", "veto")["action"] == "HOLD"
assert swarm.gatekeeper_vote({"approved": True}, "T", 5)["action"] == "HOLD"
assert "veto" in swarm.gatekeeper_vote(
    {"approved": True}, "T", "veto")["dissent_reason"]

# String scores are corrupt, not numbers; evidence is not per-character.
assert swarm.vote("a", "analyst", "T", "BUY", "90", [])["score"] == 50.0
assert swarm.vote("a", "analyst", "T", "BUY", 90, "abc")["evidence"] == []
vs = swarm.analyst_votes({"fundamentals": {"score": "90"}}, "T")
assert vs[0]["action"] == "ABSTAIN"

# Consensus: missing/bool scores and corrupt vetoes never crash or clear.
r = swarm.consensus([{"agent": "a", "pod": "analyst", "action": "BUY"}])
assert r["action"] == "HOLD" and r["mean_score"] == 50.0
r = swarm.consensus([{"agent": "a", "pod": "analyst", "action": "BUY",
                      "score": True}])
assert r["mean_score"] == 50.0
assert swarm.consensus([], 5)["quorum"]["veto_clear"] is False
assert swarm.consensus("junk")["action"] == "HOLD"

# Pod runners: corrupt workers/timeout/items abstain, never crash.
assert swarm.run_pods({"a": lambda: 1}, workers="x") == {"a": 1}
assert swarm.run_pods({"a": lambda: 1}, workers=None,
                      timeout="x") == {"a": 1}
assert swarm.run_pods("junk") == {}
assert swarm.swarm_map("ab", str.upper) == []
assert swarm.swarm_map([1, 2], lambda x: x + 1, workers=None) == [2, 3]
print("test_corrupt_swarm OK")
