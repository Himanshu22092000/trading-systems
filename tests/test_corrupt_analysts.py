"""Corrupt analyst inputs fail closed: evidence formatting never crashes
the scan, and NaN/inf never print as evidence."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.analysts import fundamentals_analyst, technical_analyst

TECH = {"price": 100.0, "ema20": 99.0, "ema50": 98.0, "ema200": 90.0,
        "rsi": 55.0, "macd_hist": 0.1, "volume_z": 1.0,
        "support": 95.0, "resistance": 110.0}
FAC = {"momentum_60d": 0.05, "volatility_20d": 0.2}
good = technical_analyst(TECH, FAC)
assert len(good["evidence"]) == 6 and math.isfinite(good["score"]), good

for bad_tech, bad_fac in [
    ({**TECH, "price": float("nan")}, FAC),
    ({**TECH, "price": "100"}, FAC),
    ({k: v for k, v in TECH.items() if k != "rsi"}, FAC),
    (TECH, {}),
    (None, FAC),
    (TECH, None),
    (None, None),
]:
    r = technical_analyst(bad_tech, bad_fac)  # must not crash
    assert math.isfinite(r["score"]), r
    assert not any("nan" in e or "inf" in e for e in r["evidence"]), r

assert technical_analyst(None, None)["evidence"] == ["technical data unavailable"]

for bad_fund in [{"returnOnEquity": "high"}, {"returnOnEquity": float("nan")},
                 {"freeCashflow": "x"}, None, {}]:
    r = fundamentals_analyst(bad_fund)  # must not crash
    assert math.isfinite(r["score"]), r
    assert not any("nan" in e or "inf" in e for e in r["evidence"]), r

ok = fundamentals_analyst({"returnOnEquity": 0.2, "freeCashflow": 5})
assert any("ROE 20.0%" in e for e in ok["evidence"]), ok
print("test_corrupt_analysts OK")
