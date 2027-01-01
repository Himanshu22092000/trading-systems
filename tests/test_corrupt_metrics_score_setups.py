"""Corrupt metrics/score/setup inputs must fail closed, never crash.

trades=None/[None]/a dict crashed trade_metrics, equity=None/a dict
crashed equity_metrics, bool values counted as real (+1% win / flat
curve), a non-dict goal crashed composite_score, a negative drawdown
scored a perfect "success", a missing goal file crashed load_goal
(and reflection's min-trades lookup), and None/missing-Close/string
frames crashed setup_tags.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
from core.metrics import trade_metrics, equity_metrics
from core.score import composite_score, load_goal
from core.setups import setup_tags
from core.reflection import deterministic_hypothesis

# Valid inputs still work.
m = trade_metrics([{"return_pct": 10.0}, {"return_pct": -5.0}])
assert m["trades"] == 2 and m["win_rate"] == 50.0 and m["profit_factor"] == 2.0, m
e = equity_metrics([100.0, 110.0, 105.0, 120.0])
assert e["total_return_pct"] == 20.0 and e["max_drawdown_pct"] > 0, e
goal = {"target_return_pct": 10, "max_drawdown_pct": 10, "min_sharpe": 1}
assert composite_score(10, 5, 1, goal=goal)["verdict"] == "success"
assert load_goal()["min_closed_trades_to_judge"] == 20
df = pd.DataFrame({"Close": [100.0 + i for i in range(70)]})
assert "breakout_20d_high" in setup_tags(df)

# Corrupt containers/rows: excluded / None metrics, never crash.
for bad in (None, "abc", {"return_pct": 5}, 5):
    assert trade_metrics(bad)["trades"] == 0, bad
assert trade_metrics([None, "x", {"return_pct": True},
                      {"return_pct": 4.0}])["trades"] == 1
for bad in (None, {1: 100, 2: 101, 3: 102}, "abc", [True, True, True]):
    assert equity_metrics(bad)["sharpe"] is None, bad
assert equity_metrics([100.0, 101.0, 102.0],
                      periods_per_year=True)["sharpe"] is None

# Corrupt goal / negative drawdown: never fake success.
for bad_goal in ("x", [1], 5):
    r = composite_score(10, 5, 1, goal=bad_goal)
    assert r["verdict"] != "success" and r["score"] == 0.0, r
r = composite_score(10, -5, 1, goal=goal)
assert r["verdict"] != "success" and r["components"]["drawdown"] == 0.0, r
assert composite_score(True, 5, 1, goal=goal)["verdict"] != "success"
assert load_goal("/nonexistent/goal.yaml") == {}
# Non-positive goal thresholds are corrupt, not trivially met:
# target=-5/min_sharpe=-1 used to report success at 0/0/0.
for bad_goal in ({"target_return_pct": -5, "max_drawdown_pct": 10,
                  "min_sharpe": -1},
                 {"target_return_pct": 0, "max_drawdown_pct": 10,
                  "min_sharpe": 1},
                 {"target_return_pct": 10, "max_drawdown_pct": 0,
                  "min_sharpe": 1},
                 {"target_return_pct": 10, "max_drawdown_pct": 10,
                  "min_sharpe": 0}):
    assert composite_score(10, 5, 1, goal=bad_goal)["verdict"] != "success", bad_goal
assert deterministic_hypothesis(None, None) is None
assert deterministic_hypothesis({"closed": 100}, {}) is None

# Corrupt frames: no tags, never crash.
assert setup_tags(None) == []
assert setup_tags(pd.DataFrame({"Open": [1] * 70})) == []
assert setup_tags(pd.DataFrame({"Close": ["a"] * 70})) == []
assert setup_tags(pd.DataFrame({"Close": [True] * 70})) == []  # bool faked breakout
print("ok")
