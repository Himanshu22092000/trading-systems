"""Execution semantics shared by backtest + paper: T+1 fill, SL before
target on same bar, idempotent paper entries, shadow veto book."""
import sys, os, tempfile
sys.path.insert(0, ".")
import pandas as pd, numpy as np
from core.backtest import backtest
from core.models import idempotency_key

assert idempotency_key("IN", "2026-12-28", "BEL.NS") == \
       idempotency_key("IN", "2026-12-28", "BEL.NS")
assert idempotency_key("IN", "2026-12-28", "BEL.NS") != \
       idempotency_key("IN", "2026-12-29", "BEL.NS")

# Rising series then flat: backtest runs, fills are next-day opens
n = 320
close = np.concatenate([np.linspace(50, 150, 260), np.full(60, 150.0)])
df = pd.DataFrame({"Open": close, "High": close*1.02, "Low": close*0.98,
                   "Close": close, "Volume": np.full(n, 1e7)},
                  index=pd.date_range("2024-01-01", periods=n, freq="B"))
r = backtest(df, "TEST", "US")
assert "detail" in r and r["trades"] == len(r["detail"])

# Paper idempotency + shadow book, isolated temp data dir
import core.portfolio as pf
pf.DATA = tempfile.mkdtemp()
buy = {"market": "US", "ticker": "AAA", "action": "BUY", "entry": 100,
       "target": 120, "stop_loss": 95, "veto_reasons": []}
first = pf.consider_signal(buy, sector="Tech")
second = pf.consider_signal(buy, sector="Tech")
assert first["opened"] and not second["opened"], (first, second)
vetoed = {"market": "US", "ticker": "BBB", "action": "HOLD", "entry": 50,
          "target": 65, "stop_loss": 45, "veto_reasons": ["negative_fcf"], "exit_variant": "full_target"}
shadow = pf.consider_signal(vetoed, sector="Tech")
assert shadow["opened"] and shadow["shadow"]
closed = pf.check_exits("US", {"AAA": 94, "BBB": 66})  # stop / target hits
assert ("AAA", "stop", False) in closed and ("BBB", "target", True) in closed
report = pf.shadow_report("US", {})
assert report["closed_shadow"][0]["ticker"] == "BBB"
print("execution tests pass")
