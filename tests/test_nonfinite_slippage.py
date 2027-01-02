import sys, math
sys.path.insert(0, ".")
from core.portfolio import _costs
from config import MARKETS

NAN, INF = float("nan"), float("inf")
MAX_IN = MARKETS["IN"].slippage_for(None)  # unknown ADTV = highest bucket

def test_valid_stored_slippage_unchanged():
    for s in (0.0, 0.0010, 0.0030):
        slip, fee = _costs("IN", stored_slippage=s)
        assert slip == s and fee > 0
    # No stored value: ADTV bucket, as before.
    assert _costs("IN", adtv=2e9)[0] == 0.0010
    assert _costs("IN")[0] == MAX_IN

def test_corrupt_stored_slippage_falls_back_conservative():
    # inf stored slip gave exit fill -inf (net P&L -inf in the book);
    # negative slipped the exit up into fake profit; >=1 zeroed it.
    for s in (INF, -INF, NAN, -0.05, 1.0, 1.5, "x", object()):
        slip, _ = _costs("IN", stored_slippage=s)
        assert slip == MAX_IN, (s, slip)
        assert math.isfinite(110 * (1 - slip)) and 110 * (1 - slip) < 110
    # Corrupt stored + known ADTV: that name's bucket, not the max.
    assert _costs("IN", adtv=2e9, stored_slippage=INF)[0] == 0.0010

def test_corrupt_adtv_type_gets_conservative_bucket():
    # A string ADTV parsed by float() faked top liquidity (cheapest
    # bucket, understated costs); bool/object likewise abstain.
    for a in ("10000000000", "2e9", True, object(), [2e9]):
        assert MARKETS["IN"].slippage_for(a) == MAX_IN, a
        assert MARKETS["US"].slippage_for(a) == 0.0015, a
    assert MARKETS["IN"].slippage_for(2e9) == 0.0010  # real number ok

if __name__ == "__main__":
    test_valid_stored_slippage_unchanged()
    test_corrupt_stored_slippage_falls_back_conservative()
    test_corrupt_adtv_type_gets_conservative_bucket()
    print("test_nonfinite_slippage OK")
