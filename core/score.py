"""Composite score vs goal, in [-1, +1] (Hermes mechanism, adapted).
+1 = goal fully met, -1 = failure territory. Components: return vs
target, drawdown vs max, Sharpe vs min. Pure function, no network."""
import os

def load_goal(path=None):
    path = path or os.path.join(os.path.dirname(__file__), "..",
                                "state", "goal.yaml")
    goal = {}
    for line in open(path):
        line = line.split("#")[0].strip()
        if ":" in line:
            k, v = line.split(":", 1)
            try:
                goal[k.strip()] = float(v)
            except ValueError:
                pass
    return goal

def _clamp(x):
    return max(-1.0, min(1.0, x))

def composite_score(return_pct, max_dd_pct, sharpe, goal=None):
    g = goal or load_goal()
    r = _clamp(return_pct / g["target_return_pct"]) \
        if g.get("target_return_pct") else 0.0
    d = _clamp(1 - 2 * max_dd_pct / g["max_drawdown_pct"]) \
        if g.get("max_drawdown_pct") else 0.0
    s = _clamp(sharpe / g["min_sharpe"]) if g.get("min_sharpe") and sharpe is not None else 0.0
    score = round((r + d + s) / 3, 3)
    verdict = ("success" if return_pct >= g["target_return_pct"]
               and max_dd_pct <= g["max_drawdown_pct"]
               and (sharpe or 0) >= g["min_sharpe"]
               else "failure" if max_dd_pct > g["max_drawdown_pct"]
               else "in_progress")
    return {"score": score, "verdict": verdict,
            "components": {"return": round(r, 3), "drawdown": round(d, 3),
                           "sharpe": round(s, 3)}, "goal": g}
