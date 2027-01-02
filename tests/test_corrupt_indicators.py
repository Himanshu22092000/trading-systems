import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.indicators import technical_score, fundamental_score, is_earnings_within_48h

BASE = {"price": 100, "ema20": 90, "ema50": 80, "ema200": 70,
        "rsi": 55, "macd_hist": 1, "volume_z": 2}

def test_technical_corrupt_types_fail_closed():
    assert technical_score(BASE) == 100
    assert technical_score({**BASE, "price": "100"}) == 0.0  # was TypeError crash
    assert technical_score({**BASE, "price": True, "ema20": 0.5,
                            "ema50": 0.4, "ema200": 0.3}) == 0.0  # was fake 100
    assert technical_score(None) == 0.0

def test_fundamental_corrupt_types():
    assert fundamental_score({}) == (50, [])
    assert fundamental_score({"returnOnEquity": True}) == fundamental_score({})
    assert fundamental_score(None) == (0, ["invalid_fundamentals"])
    score, flags = fundamental_score({"sector": 123, "debtToEquity": 300})
    assert "debt_equity_above_2" in flags  # non-str sector crashed on .lower()

def test_earnings_corrupt_types_keep_veto():
    assert is_earnings_within_48h("x") is True
    assert is_earnings_within_48h({"earningsTimestamp": True}, now_ts=0) is True
    assert is_earnings_within_48h({}, now_ts=0) is False
    assert is_earnings_within_48h({"earningsTimestamp": 72 * 3600}, now_ts=0) is False

if __name__ == "__main__":
    test_technical_corrupt_types_fail_closed()
    test_fundamental_corrupt_types()
    test_earnings_corrupt_types_keep_veto()
    print("ok")
