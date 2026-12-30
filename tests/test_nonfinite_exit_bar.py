import sys
sys.path.insert(0, ".")
from core.execution import evaluate_exit_bar

NAN, INF = float("nan"), float("inf")
POS = {"entry": 100, "stop_loss": 90, "initial_stop": 90, "atr": 5,
       "variant": "full_target", "partial_done": False}
BAR = {"open": 101, "high": 103, "low": 99, "close": 102}

def test_normal_bar_unchanged():
    assert evaluate_exit_bar(POS, BAR)["action"] == "none"
    stop_bar = dict(BAR, low=89)
    dec = evaluate_exit_bar(POS, stop_bar)
    assert dec["action"] == "stop" and dec["raw_price"] == 90

def test_corrupt_bar_holds_never_exits():
    # NaN low never triggered the stop; NaN close could time-stop
    # exit at NaN; zero/negative low faked a stop fill.
    for bad in [dict(BAR, low=NAN), dict(BAR, close=NAN),
                dict(BAR, open=INF), dict(BAR, high=NAN),
                dict(BAR, low=0), dict(BAR, close=-5),
                dict(BAR, close=None)]:
        dec = evaluate_exit_bar(POS, bad,
                                {"bars_held": 99, "time_stop_bars": 1})
        assert dec["action"] == "none" and dec["invalid_bar"]
        assert dec["new_stop"] == 90 and "raw_price" not in dec

def test_corrupt_levels_hold():
    for pos in [dict(POS, stop_loss=NAN), dict(POS, entry=INF),
                dict(POS, initial_stop=-1)]:
        dec = evaluate_exit_bar(pos, dict(BAR, low=1))
        assert dec["action"] == "none" and dec["invalid_bar"]

def test_nan_target_and_atr_do_not_poison():
    dec = evaluate_exit_bar(dict(POS, atr=NAN), BAR,
                            {"target_price": NAN})
    assert dec["action"] == "none" and dec["new_stop"] == 90

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_nonfinite_exit_bar ok")
