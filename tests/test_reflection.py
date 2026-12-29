"""Score / reflection guardrail tests — no network, no evidence run."""
import sys; sys.path.insert(0, ".")
from core.score import composite_score, load_goal
from core.reflection import deterministic_hypothesis, _config

g = load_goal()
assert g["target_return_pct"] == 3.0 and g["max_drawdown_pct"] == 8.0
assert composite_score(3, 4, 0.5)["verdict"] == "success"
assert composite_score(0, 12, 0)["verdict"] == "failure"
assert -1 <= composite_score(-5, 20, -1)["score"] <= 1
cfg = _config()
# tiny sample: never hypothesise
assert deterministic_hypothesis(
    {"closed": 5, "win_rate": 0, "avg_win_pct": 1, "avg_loss_pct": -5},
    cfg) is None
h = deterministic_hypothesis(
    {"closed": 30, "win_rate": 30, "avg_win_pct": 5, "avg_loss_pct": -3},
    cfg)
assert h and h["variable"] == "entry_conf" and h["to"] == cfg["entry_conf"] + 5

# corrupt metrics fail closed: NaN/inf must not score +1 or read as success
nan, inf = float("nan"), float("inf")
goal = {"target_return_pct": 3.0, "max_drawdown_pct": 8.0, "min_sharpe": 0.5}
bad = composite_score(nan, nan, nan, goal)
assert bad["score"] == 0.0 and bad["verdict"] == "in_progress", bad
assert composite_score(inf, 0, 1, goal)["verdict"] != "success"
assert composite_score(10, nan, 1, goal)["verdict"] != "success"
assert composite_score(10, 4, None, goal)["verdict"] != "success"
# missing/invalid goal keys: no KeyError, never success
assert composite_score(10, 4, 1, {})["verdict"] == "in_progress"
assert composite_score(10, 4, 1, {"target_return_pct": nan})["score"] == 0.0
print("test_reflection OK")
