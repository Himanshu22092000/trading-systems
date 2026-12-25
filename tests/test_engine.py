import sys; sys.path.insert(0, ".")
from core.engine import Scores, Candidate, confidence, signal

# Hype-only: T/S/N max, weak fundamentals -> vetoed
c = Candidate("HYPE", "IN", 100, 130, 90, adtv=1e8)
out = signal(c, Scores(40, 100, 100, 100))
assert out["action"] == "HOLD" and "fundamentals_below_55" in out["veto_reasons"], out
# Clean BUY passes
c2 = Candidate("RELIANCE", "IN", 2500, 2850, 2350, adtv=5e9)
out2 = signal(c2, Scores(80, 75, 70, 65, debate_modifier=5))
assert out2["action"] == "BUY" and out2["confidence"] >= 70, out2
# Low RR vetoed
c3 = Candidate("MSFT", "US", 500, 530, 480, adtv=1e9)
assert "risk_reward_below_1.8" in signal(c3, Scores(90,90,90,90))["veto_reasons"]
# Illiquid US penny vetoed
c4 = Candidate("PENNY", "US", 3, 5, 2.5, adtv=1e5)
assert "illiquid_us" in signal(c4, Scores(90,90,90,90))["veto_reasons"]
print("all tests pass", out, out2)
