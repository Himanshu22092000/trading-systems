"""Non-finite scoring inputs fail closed. Run: .venv/bin/python tests/test_nonfinite_scoring.py

Found 30 Dec 2026 loop: min(cap, NaN) keeps cap, so a NaN debate_modifier
clamped to +cap and NaN momentum to the maximum factor bonus (75 vs 50
neutral); NaN adtv and inf target passed every veto (NaN comparisons are
False, RR=inf); NaN fundamental crashed round() in confidence().
"""
import sys
sys.path.insert(0, ".")
from core.engine import Scores, Candidate, confidence, veto_reasons, signal
from core.factors import factor_score
from core.backtest import hist_confidence

NAN, INF = float("nan"), float("inf")
GOOD = Scores(80, 80, 50, 50)
CAND = Candidate("X", "IN", 100, 130, 90, adtv=1e9)

# Valid behaviour unchanged
assert confidence(GOOD) == 70
assert veto_reasons(CAND, GOOD) == []
assert CAND.risk_reward == 3.0
assert hist_confidence(80, 80) == 74  # capped, as before

# confidence: any non-finite input -> 0, never crash / cap / bonus
for bad in (Scores(NAN, 80, 50, 50), Scores(80, INF, 50, 50),
            Scores(80, 80, NAN, 50), Scores(80, 80, 50, -INF),
            Scores(80, 80, 50, 50, debate_modifier=NAN),
            Scores(80, 80, 50, 50, debate_modifier=INF),
            Scores(80, 80, 50, 50, stale_feeds=NAN)):
    assert confidence(bad) == 0, bad

# vetoes name corrupt inputs instead of slipping past thresholds
assert "invalid_market_data" in veto_reasons(
    Candidate("X", "IN", 100, 130, 90, adtv=NAN), GOOD)
assert "invalid_market_data" in veto_reasons(
    Candidate("X", "IN", NAN, 130, 90, adtv=1e9), GOOD)
assert "invalid_scores" in veto_reasons(CAND, Scores(NAN, 80, 50, 50))
assert Candidate("X", "IN", 100, INF, 90, adtv=1e9).risk_reward == 0.0
assert signal(Candidate("X", "IN", 100, INF, 90, adtv=1e9),
              GOOD)["action"] == "HOLD"

# factor_score: non-finite = neutral, valid extremes still clamp
base = {"momentum_60d": 0.0, "momentum_20d": 0.0,
        "distance_52w_high": -0.10, "volatility_20d": 0.2,
        "volume_trend": 1.0}
assert factor_score(base) == 50
assert factor_score({**base, "momentum_60d": NAN,
                     "momentum_20d": NAN}) == 50
assert factor_score({**base, "momentum_60d": INF}) == 50
assert factor_score({**base, "volume_trend": INF}) == 50
assert factor_score({**base, "momentum_60d": 1.0,
                     "momentum_20d": 1.0}) == 75  # real max bonus kept
assert factor_score({**base, "distance_52w_high": NAN},
                    "with_dist52") == 50

# backtest parity
assert hist_confidence(NAN, 80) == 0
assert hist_confidence(80, 80, debate_modifier=NAN) == 0
assert hist_confidence(80, INF) == 0

print("test_nonfinite_scoring: OK")
