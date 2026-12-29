"""Phase 4 gate tests: purge selection, verdict logic fails closed."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
from core.phase4 import (oos_folds, select_oos_trades, gate_verdict,
                         benchmark_metrics, parity_audit)

idx = pd.DataFrame({"Close": range(100, 1000)},
                   index=pd.date_range("2020-01-01", periods=900,
                                       freq="B"))
folds = oos_folds(idx)
assert folds and all(f["test_start"] > f["train_end"] for f in folds)
# embargo: test starts at least 20 bars after train end
assert (idx.index.get_loc(folds[0]["test_start"])
        - idx.index.get_loc(folds[0]["train_end"]) >= 20), folds[0]
trades = [{"entry_day": folds[0]["train_end"], "return_pct": 5.0},
          {"entry_day": folds[0]["test_start"], "return_pct": 2.0},
          {"entry_day": "2019-01-01", "return_pct": 9.0}]
oos, per = select_oos_trades(trades, folds)
assert len(oos) == 1 and oos[0]["return_pct"] == 2.0, oos  # purged

b = benchmark_metrics(idx, folds[0]["test_start"], folds[-1]["test_end"])
assert b["total_return_pct"] > 0 and b["max_drawdown_pct"] == 0.0, b

def mk(beat, dd, pf):
    return {"beat_benchmark_risk_adjusted": beat,
            "strategy_equity": {"max_drawdown_pct": dd},
            "trade_metrics_taken": {"profit_factor": pf}}
paper_ok = {m: {"closed_real": 20, "expectancy_pct": 0.5}
            for m in ("IN", "US")}
parity_ok = {"gap_count": 0, "all_checks_ok": True}
v = gate_verdict({"IN": mk(True, 5, 1.5), "US": mk(True, 5, 1.5)},
                 paper_ok, parity_ok)
assert v["gate"] == "PASS" and v["proven"] and not v["validation_freeze_remains"]
# any single failure => FAIL, freeze remains, never proven
for markets, paper, parity in (
        ({"IN": mk(False, 5, 1.5), "US": mk(True, 5, 1.5)}, paper_ok, parity_ok),
        ({"IN": mk(True, 8.1, 1.5), "US": mk(True, 5, 1.5)}, paper_ok, parity_ok),
        ({"IN": mk(True, 5, 1.39), "US": mk(True, 5, 1.5)}, paper_ok, parity_ok),
        ({"IN": mk(True, 5, 1.5), "US": mk(True, 5, 1.5)},
         {"IN": {"closed_real": 0, "expectancy_pct": None},
          "US": {"closed_real": 20, "expectancy_pct": 0.5}}, parity_ok),
        ({"IN": mk(True, 5, 1.5), "US": mk(True, 5, 1.5)}, paper_ok,
         {"gap_count": 1, "all_checks_ok": True})):
    v = gate_verdict(markets, paper, parity)
    assert v["gate"] == "FAIL" and not v["proven"] and not v["ready"]
    assert v["validation_freeze_remains"]

p = parity_audit()
assert p["all_checks_ok"], [c for c in p["checks"] if not c["ok"]]
assert p["gap_count"] >= 1  # known gaps listed honestly, not hidden
print("test_phase4 OK")

# --- parity-gap closures 30 Dec 2026 (measurement, no tuning) ---
def test_parity_gaps_reduced():
    from core.phase4 import parity_audit
    pa = parity_audit()
    joined = " ".join(pa["gaps"])
    assert "target/RR" not in joined and "sizing equity" not in joined
    assert "missing Phase-2 columns" not in joined
    assert pa["gap_count"] <= 7 and pa["all_checks_ok"]

def test_sizing_cap_and_live_clamps_sim():
    import pandas as pd
    from core.backtest import portfolio_equity
    idx = pd.bdate_range("2024-01-01", periods=80)
    frames = {"AAA": pd.DataFrame({"Close": [100.0]*80}, index=idx)}
    trades = [{"ticker": "AAA", "entry_day": str(idx[1].date()),
               "exit_day": str(idx[40].date()), "entry": 100.0,
               "stop": 90.0, "return_pct": 50.0, "reason": "time"}]
    eq = portfolio_equity(frames, trades, str(idx[0].date()),
                          str(idx[-1].date()), sizing_mode="risk",
                          sizing_equity_cap=100.0, live_clamps=True,
                          max_new_per_day=3)
    assert eq["taken_trades"] and eq["curve"][-1] > 100

test_parity_gaps_reduced(); test_sizing_cap_and_live_clamps_sim()
print("phase4 parity closures OK")
