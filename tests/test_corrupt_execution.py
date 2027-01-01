"""Corrupt execution inputs fail closed (02:09 loop, 1 Jan 2027).
Bool prices faked a 1.0 fill/bar, string ctx values crashed the scan,
initial_stop >= entry faked a target exit below entry.
Run: .venv/bin/python tests/test_corrupt_execution.py"""
import math, sys
sys.path.insert(0, ".")
from core.execution import (trader_levels, entry_fill, snapshot_bar,
                            bar_from_row, evaluate_exit_bar)

POS = {"entry": 100, "stop_loss": 90, "initial_stop": 90, "atr": 2,
       "variant": "full_target", "partial_done": False}
BAR = {"open": 101, "high": 102, "low": 99, "close": 101}

def test_normal_unchanged():
    assert trader_levels(100, 2, 92, 118) == (94, 118, 6)
    assert abs(entry_fill(101, 0.001) - 101.101) < 1e-9
    assert evaluate_exit_bar(POS, BAR)["action"] == "none"
    assert evaluate_exit_bar(POS, dict(BAR, low=89))["action"] == "stop"

def test_bool_is_never_money():
    assert all(math.isnan(v) for v in trader_levels(True, 0.1, 0.5, 2))
    assert math.isnan(entry_fill(True, 0))
    assert math.isnan(entry_fill(100, True))
    assert math.isnan(snapshot_bar(True)["close"])
    dec = evaluate_exit_bar(dict(POS, entry=True), BAR)
    assert dec["action"] == "none" and dec["invalid_bar"]

def test_corrupt_ctx_never_crashes_or_exits():
    for ctx in [{"ema50": "x", "thesis_ema50": True},
                {"news_impact": "x"},
                {"bars_held": "x", "time_stop_bars": 1},
                {"target_price": "x"}, {"target_price": True},
                {"trail_atr": "x"}, {"trail_activate_r": float("nan")}]:
        dec = evaluate_exit_bar(POS, BAR, ctx)
        assert dec["action"] == "none", ctx
    assert evaluate_exit_bar(POS, BAR, ctx="x")["action"] == "none"
    assert evaluate_exit_bar(None, BAR)["action"] == "none"
    assert evaluate_exit_bar(POS, None)["invalid_bar"]

def test_corrupt_levels_no_fake_target():
    for initial in [100, 110, 0, "x"]:
        dec = evaluate_exit_bar(dict(POS, initial_stop=initial), BAR)
        assert dec["action"] == "none" and dec["invalid_bar"], initial

def test_corrupt_atr_and_row():
    dec = evaluate_exit_bar(dict(POS, atr="x"), BAR)
    assert dec["action"] == "none" and dec["new_stop"] == 90
    assert math.isnan(bar_from_row(None)["close"])
    assert math.isnan(snapshot_bar(float("nan"))["close"])
    assert snapshot_bar(50)["close"] == 50.0

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print(name, "ok")
    print("test_corrupt_execution OK")
