"""CLI: python run.py IN|US  -> scan universe, record paper signals, print report."""
import sys
from core.screener import scan
from core.paper import record
market = sys.argv[1].upper()
universe = (__import__("india.universe", fromlist=["UNIVERSE"]).UNIVERSE if market=="IN"
            else __import__("us.universe", fromlist=["UNIVERSE"]).UNIVERSE)
for r in scan(universe, market):
    if "error" in r: print(r["ticker"], "ERROR", r["error"]); continue
    record(r)
    print(f"{r['ticker']:14} {r['action']:4} entry {r['entry']} target {r['target']} "
          f"stop {r['stop_loss']} conf {r['confidence']}/100 RR {r['risk_reward']} "
          f"{' '.join(r['veto_reasons'])}")
