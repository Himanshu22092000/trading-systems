"""Composite score vs goal, in [-1, +1] (Hermes mechanism, adapted).
+1 = goal fully met, -1 = failure territory. Components: return vs
target, drawdown vs max, Sharpe vs min. Pure function, no network."""
import math
import os

def load_goal(path=None):
    path = path or os.path.join(os.path.dirname(__file__), "..",
                                "state", "goal.yaml")
    goal = {}
    try:
        lines = open(path).readlines()
    except (OSError, TypeError, ValueError):
        return goal  # missing/corrupt goal file: no goal, never crash
    for line in lines:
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

def _finite(x):
    """Float value, or None for missing/non-finite/non-numeric input.

    Corrupt metrics must fail closed: _clamp(NaN) returned +1.0 (min/max
    comparisons with NaN are False), so NaN return/drawdown/Sharpe scored
    a perfect 1.0 and inf return read as "success".
    """
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None

def composite_score(return_pct, max_dd_pct, sharpe, goal=None):
    g = load_goal() if goal is None else goal
    if not isinstance(g, dict):
        g = {}  # corrupt goal: components 0, never crash / fake success
    ret, dd, shp = _finite(return_pct), _finite(max_dd_pct), _finite(sharpe)
    if dd is not None and dd < 0:
        dd = None  # drawdown cannot be negative: corrupt, not perfect
    target = _finite(g.get("target_return_pct"))
    max_dd = _finite(g.get("max_drawdown_pct"))
    min_shp = _finite(g.get("min_sharpe"))
    # Non-positive goal thresholds are corrupt, not trivially met:
    # target=-5 / min_sharpe=-1 reported verdict=success at 0/0/0.
    if target is not None and target <= 0:
        target = None
    if max_dd is not None and max_dd <= 0:
        max_dd = None
    if min_shp is not None and min_shp <= 0:
        min_shp = None
    r = _clamp(ret / target) if ret is not None and target and target > 0 else 0.0
    d = _clamp(1 - 2 * dd / max_dd) if dd is not None and max_dd and max_dd > 0 else 0.0
    s = _clamp(shp / min_shp) if shp is not None and min_shp and min_shp > 0 else 0.0
    score = round((r + d + s) / 3, 3)
    verdict = ("success" if None not in (ret, dd, shp, target, max_dd, min_shp)
               and ret >= target and dd <= max_dd and shp >= min_shp
               else "failure" if dd is not None and max_dd and dd > max_dd
               else "in_progress")
    return {"score": score, "verdict": verdict,
            "components": {"return": round(r, 3), "drawdown": round(d, 3),
                           "sharpe": round(s, 3)}, "goal": g}
