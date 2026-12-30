import sys
sys.path.insert(0, ".")
from core.phase4 import gate_verdict, dsr_from_curve

CLEAN_PARITY = {"gap_count": 0, "all_checks_ok": True}
GOOD_MARKET = {"beat_benchmark_risk_adjusted": True,
               "strategy_equity": {"max_drawdown_pct": 5.0},
               "trade_metrics_taken": {"profit_factor": 1.6}}
GOOD_PAPER = {"closed_real": 25, "expectancy_pct": 0.8}

def test_empty_evidence_never_passes():
    # all() over empty dicts was True: PASS/proven/ready with nothing
    # evaluated. Missing evidence must fail every criterion it feeds.
    v = gate_verdict({}, {}, CLEAN_PARITY)
    assert v["gate"] == "FAIL" and not v["proven"] and not v["ready"]
    assert v["validation_freeze_remains"]
    assert not any(v["criteria"][k] for k in (
        "beat_benchmark_oos_net_costs", "max_dd_le_8pct", "pf_ge_1_4",
        "forward_paper_20_closed_positive"))

def test_one_market_only_never_passes():
    v = gate_verdict({"IN": GOOD_MARKET}, {"IN": GOOD_PAPER},
                     CLEAN_PARITY)
    assert v["gate"] == "FAIL" and not v["proven"]

def test_corrupt_metrics_never_pass():
    for bad in (float("nan"), float("inf"), None, "5"):
        m = {"IN": dict(GOOD_MARKET), "US": dict(GOOD_MARKET)}
        m["US"] = {**GOOD_MARKET,
                   "strategy_equity": {"max_drawdown_pct": bad}}
        assert gate_verdict(m, {"IN": GOOD_PAPER, "US": GOOD_PAPER},
                            CLEAN_PARITY)["gate"] == "FAIL", bad
        p = {"IN": GOOD_PAPER,
             "US": {"closed_real": 25, "expectancy_pct": bad}}
        assert gate_verdict({"IN": GOOD_MARKET, "US": GOOD_MARKET},
                            p, CLEAN_PARITY)["gate"] == "FAIL", bad

def test_genuine_pass_still_passes():
    v = gate_verdict({"IN": GOOD_MARKET, "US": GOOD_MARKET},
                     {"IN": GOOD_PAPER, "US": GOOD_PAPER}, CLEAN_PARITY)
    assert v["gate"] == "PASS" and v["proven"] and v["ready"]

def test_dsr_corrupt_curve_is_none_not_zero():
    base = [100 * (1.001 ** i) for i in range(60)]
    assert dsr_from_curve(base) is not None
    for bad in (float("nan"), float("inf"), 0, -5, "x", None):
        c = base.copy(); c[30] = bad
        assert dsr_from_curve(c) is None, bad

if __name__ == "__main__":
    test_empty_evidence_never_passes()
    test_one_market_only_never_passes()
    test_corrupt_metrics_never_pass()
    test_genuine_pass_still_passes()
    test_dsr_corrupt_curve_is_none_not_zero()
    print("test_phase4_gate_failclosed OK")
