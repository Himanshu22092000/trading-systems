"""Gate tests: veto, turbulence, regime, freshness, validator, classifier."""
import sys, datetime
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.engine import Scores, Candidate, signal
from core.turbulence import turbulence_index, dissimilarity_index, regime_gate
from core.data import validate_ohlcv, freshness
from core.news_classifier import classify, news_score
from core.evaluation import (purged_walk_forward, deflated_sharpe,
                             bootstrap_ci, calibration, rank_ic_series)

# veto still absolute even at max confidence inputs
c = Candidate("X", "US", 100, 130, 90, adtv=1e9, red_flags=["negative_fcf"])
assert signal(c, Scores(95, 95, 95, 95))["action"] == "HOLD"
# turbulence: calm vs correlated crash day
rng = np.random.default_rng(3)
calm = rng.normal(0, 0.01, (300, 10))
crash = np.vstack([calm, np.full(10, -0.08)])
assert turbulence_index(crash) > turbulence_index(calm) * 5
assert dissimilarity_index([5, 5], rng.normal(0, 1, (100, 2))) > 3
assert regime_gate(list(np.linspace(100, 200, 300)))["regime"] == "bull"
assert regime_gate(list(np.linspace(200, 100, 300)))["regime"] == "bear"
# validator
good = pd.DataFrame({"Open": [1]*250, "High": [1.1]*250, "Low": [0.9]*250,
                     "Close": [1.0]*250, "Volume": [100]*250})
assert validate_ohlcv(good) == []
assert "warmup_bars:10<200" in validate_ohlcv(good.head(10))
bad = good.copy(); bad.loc[5, "Close"] = np.nan
assert "nan_prices" in validate_ohlcv(bad)
# freshness: last bar Friday, checked Monday -> fresh; checked next week stale
df = pd.DataFrame({"Close": [1, 1]},
                  index=pd.to_datetime(["2026-12-24", "2026-12-28"]))
assert freshness(df, "US", today=datetime.date(2026, 12, 28))["fresh"]
assert not freshness(df, "US", today=datetime.date(2027, 1, 8))["fresh"]
# news classifier
assert classify("Company bags order worth Rs 500 crore")["polarity"] == "positive"
assert classify("SEBI probe into fraud allegations")["impact"] <= -3
assert 25 <= news_score(["profit jumps, record profit"]*5)["score"] <= 75
# evaluation harness sanity
splits = purged_walk_forward(1500)
assert splits and all(te + 20 == ts for te, ts, _ in splits)
assert deflated_sharpe(0.10, n_trials=100, n_obs=500) < \
       deflated_sharpe(0.10, n_trials=1, n_obs=500)
ci = bootstrap_ci([5, -2, 8, 3, -1, 6, 4, 2])
assert ci["ci95_low"] < ci["mean_pct"] < ci["ci95_high"]
cal = calibration([{"confidence": 82, "return_pct": 5},
                   {"confidence": 55, "return_pct": -3}])
assert cal["80-89"]["win_rate"] == 100.0
ic = rank_ic_series({"d1": {t: i for i, t in enumerate("abcdefgh")}},
                    {"d1": {t: i for i, t in enumerate("abcdefgh")}})
assert ic["rank_ic"] == 1.0
print("gate tests pass")

# corrupt data must fail closed, never open (NaN comparisons are False)
_r = rng.normal(0, 0.01, (150, 5)); _r[-1, 0] = np.nan
from core.turbulence import turbulence_gate
assert turbulence_gate(_r)["blocked"] is True
assert dissimilarity_index([np.nan, 0], rng.normal(0, 1, (100, 2))) == float("inf")
assert regime_gate([100.0] * 100 + [np.nan])["risk_on"] is False
