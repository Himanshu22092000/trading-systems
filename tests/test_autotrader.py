import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.autotrader import daily_report, market_report, MAX_TRADE_RISK_PCT
from config import RISK
assert RISK.risk_per_trade_pct <= MAX_TRADE_RISK_PCT == 3.0
for m in ("IN", "US"):
    r = market_report(m, "2026-12-31")
    assert r["capital"] > 0 and isinstance(r["open_positions"], list)
    assert r["risk_breaches_over_3pct"] == []
rep, md = daily_report("2026-12-31", write=False)
assert rep["paper_only"] and rep["indmoney_practice_api"] is False
assert "Dummy money only" in md and "phase4" in md
print("autotrader ok")
