import os, sqlite3, sys, tempfile
sys.path.insert(0, ".")
from core.phase4 import gate_verdict, dsr_from_curve, forward_paper

CLEAN = {"gap_count": 0, "all_checks_ok": True}
GM = {"beat_benchmark_risk_adjusted": True,
      "strategy_equity": {"max_drawdown_pct": 5.0},
      "trade_metrics_taken": {"profit_factor": 1.6}}
GP = {"closed_real": 25, "expectancy_pct": 0.8}

def test_bool_metrics_never_pass():
    # bool is int: expectancy True=+1, DD True=1%, PF True... <1.4 anyway
    p = {"IN": GP, "US": {"closed_real": 25, "expectancy_pct": True}}
    assert gate_verdict({"IN": GM, "US": GM}, p, CLEAN)["gate"] == "FAIL"
    m = {"IN": GM, "US": {**GM, "strategy_equity":
                          {"max_drawdown_pct": True}}}
    assert gate_verdict(m, {"IN": GP, "US": GP}, CLEAN)["gate"] == "FAIL"
    p2 = {"IN": GP, "US": {"closed_real": True, "expectancy_pct": 0.8}}
    assert gate_verdict({"IN": GM, "US": GM}, p2, CLEAN)["gate"] == "FAIL"

def test_non_dict_entries_fail_not_crash():
    for markets, paper, parity in (
            ({"IN": "x", "US": GM}, {"IN": GP, "US": GP}, CLEAN),
            ({"IN": GM, "US": GM}, {"IN": None, "US": GP}, CLEAN),
            ({"IN": {**GM, "strategy_equity": "x"}, "US": GM},
             {"IN": GP, "US": GP}, CLEAN),
            (None, None, None), ("x", [], 5)):
        assert gate_verdict(markets, paper, parity)["gate"] == "FAIL"

def test_dsr_bool_curve_undefined():
    assert dsr_from_curve([100.0] * 20 + [True] * 20) is None
    assert dsr_from_curve("not-a-curve") is None
    assert dsr_from_curve(None) is None

def test_forward_paper_missing_db_no_file_created():
    with tempfile.TemporaryDirectory() as d:
        out = forward_paper(d)
        assert out["IN"]["closed_real"] == 0
        assert out["IN"]["expectancy_pct"] is None
        assert os.listdir(d) == []  # connect must not create books

def test_forward_paper_corrupt_rows_fail_closed():
    with tempfile.TemporaryDirectory() as d:
        for mkt in ("in", "us"):
            c = sqlite3.connect(os.path.join(d, f"paper_{mkt}.db"))
            c.execute("CREATE TABLE positions (shadow INT, status TEXT,"
                      " net_pnl, qty, entry, exit)")
            c.execute("INSERT INTO positions VALUES"
                      " (0,'closed',50.0,10,100.0,105.0)")
            c.execute("INSERT INTO positions VALUES"
                      " (0,'closed','oops','x',100.0,105.0)")
            c.commit(); c.close()
        out = forward_paper(d)
        assert out["IN"]["closed_real"] == 2
        assert out["IN"]["corrupt_closed_rows"] == 1
        assert out["IN"]["expectancy_pct"] is None
        assert out["IN"]["net_pnl_total"] is None

if __name__ == "__main__":
    test_bool_metrics_never_pass()
    test_non_dict_entries_fail_not_crash()
    test_dsr_bool_curve_undefined()
    test_forward_paper_missing_db_no_file_created()
    test_forward_paper_corrupt_rows_fail_closed()
    print("test_corrupt_phase4 OK")
