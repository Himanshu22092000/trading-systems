import sys, os, json, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.models import SignalRecord

def _rec(**kw):
    d = dict(ticker="TCS", market="IN", action="HOLD", entry=100.0, target=110.0,
             stop_loss=95.0, confidence=50, risk_reward=2.0,
             scores={"F": 50.0}, veto_reasons=[], as_of="2027-01-01")
    d.update(kw); return SignalRecord(**d)

def test_corrupt_as_of_no_crash():
    assert _rec(as_of=None).idempotency_key
    assert _rec(as_of=20270101).idempotency_key

def test_nan_serialises_as_null_valid_json():
    r = _rec(entry=float("nan"), risk_reward=float("inf"),
             scores={"F": float("nan"), "T": [float("-inf")]})
    out = json.loads(r.to_json())  # strict parse must succeed
    assert out["entry"] is None and out["risk_reward"] is None
    assert out["scores"] == {"F": None, "T": [None]}

def test_valid_unchanged():
    out = json.loads(_rec().to_json())
    assert out["entry"] == 100.0 and out["scores"]["F"] == 50.0

if __name__ == "__main__":
    test_corrupt_as_of_no_crash(); test_nan_serialises_as_null_valid_json(); test_valid_unchanged()
    print("ok")
