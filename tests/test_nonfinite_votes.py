import math, sys
sys.path.insert(0, ".")
from core import personas, swarm

NAN, INF = float("nan"), float("inf")

def test_swarm_vote_nonfinite_is_neutral_not_max():
    for bad in (NAN, INF, -INF):
        v = swarm.vote("a", "p", "T", "BUY", bad, [])
        assert v["score"] == 50.0 and v["confidence"] == 0
    assert swarm.vote("a", "p", "T", "BUY", 80, [])["score"] == 80.0

def test_persona_nonfinite_fs_is_neutral_not_buy():
    v = personas.buffett({}, NAN)
    assert v["score"] == 50 and v["signal"] == "HOLD" and v["confidence"] == 0
    c = personas.committee({}, NAN, {"volatility_20d": 0.2,
                                     "distance_52w_high": 0.0})
    assert math.isfinite(c["committee_score"])
    assert math.isfinite(c["debate_modifier"]) and c["debate_modifier"] < 10

def test_taleb_nonfinite_factors_neutral():
    v = personas.taleb({"volatility_20d": NAN, "distance_52w_high": 0.0})
    assert v["score"] == 50 and v["signal"] == "HOLD"

def test_consensus_ignores_nonfinite_scores():
    votes = [swarm.vote("a", "analyst", "T", "BUY", 70, []),
             {"agent": "b", "pod": "analyst", "ticker": "T", "action": "BUY",
              "score": NAN, "confidence": 100, "evidence": [],
              "dissent_reason": None}]
    r = swarm.consensus(votes)
    assert math.isfinite(r["mean_score"]) and r["mean_score"] == 70.0
    assert r["consensus_confidence"] <= 85

if __name__ == "__main__":
    # Documented test loop runs files directly; without this the
    # def test_ functions above never execute (no pytest in .venv).
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_"):
            _fn()
    print("test_nonfinite_votes ok")
