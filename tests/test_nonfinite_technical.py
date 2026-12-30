import sys
sys.path.insert(0, ".")
from core.indicators import technical_score

NAN, INF = float("nan"), float("inf")
BASE = dict(price=110.0, ema20=100.0, ema50=90.0, ema200=80.0,
            rsi=55.0, macd_hist=1.0, volume_z=2.0)

def test_normal_unchanged():
    assert technical_score(BASE) == 100
    weak = dict(BASE, price=70.0, ema20=100.0, rsi=80.0,
                macd_hist=-1.0, volume_z=0.0)
    assert technical_score(weak) == 50  # 50 +10 ema20>ema50 -10 RSI>75
    flat = dict(price=100.0, ema20=100.0, ema50=100.0, ema200=100.0,
                rsi=50.0, macd_hist=0.0, volume_z=0.0)
    assert technical_score(flat) == 60  # only RSI-in-band bonus

def test_corrupt_technicals_fail_closed():
    # inf price/MACD/volume_z previously earned every bullish bonus;
    # NaN price still scored 85; missing key crashed with KeyError.
    for key in BASE:
        for bad in (NAN, INF, -INF, None, "x"):
            t = dict(BASE); t[key] = bad
            assert technical_score(t) == 0.0, (key, bad)
        t = dict(BASE); del t[key]
        assert technical_score(t) == 0.0, key
    assert technical_score(dict(BASE, price=0.0)) == 0.0
    assert technical_score(dict(BASE, price=-5.0)) == 0.0
    assert technical_score({}) == 0.0

if __name__ == "__main__":
    test_normal_unchanged()
    test_corrupt_technicals_fail_closed()
    print("test_nonfinite_technical OK")
