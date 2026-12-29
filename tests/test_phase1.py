"""Phase 1 tests: config single source, cost parity, rejection log,
shadow caps, snapshots, signal outcomes/cleanup, regime/daily-loss/
drawdown-reset gates. Paper only, temp DBs, no network."""
import sys, os, tempfile, sqlite3, datetime
sys.path.insert(0, ".")
import numpy as np, pandas as pd

# 1. Config single source + cost totals
from config import MARKETS, RISK
assert not os.path.exists("config/scoring.yaml")
assert abs(MARKETS["IN"].total_round_trip_cost - 0.0042) < 1e-12
assert abs(MARKETS["US"].total_round_trip_cost - 0.0085) < 1e-12
from core.backtest import FEES, SLIPPAGE, backtest
assert abs(FEES["IN"] + 2 * SLIPPAGE["IN"] - 0.0042) < 1e-12
assert abs(FEES["US"] + 2 * SLIPPAGE["US"] - 0.0085) < 1e-12
from india.costs import BASELINE_RT_PCT as IN_RT
from us.costs import BASELINE_RT_PCT as US_RT
assert IN_RT == 0.42 and US_RT == 0.85

# Backtest trade cost_pct reflects market parity (US 0.85, IN 0.42)
n = 400
close = np.concatenate([np.linspace(50, 150, 300), np.full(100, 150.0)])
df = pd.DataFrame({"Open": close, "High": close * 1.02, "Low": close * 0.98,
                   "Close": close, "Volume": np.full(n, 1e7)},
                  index=pd.date_range("2023-01-01", periods=n, freq="B"))
for mkt, expect in (("US", 0.75), ("IN", 0.32)):  # ADTV ~1.1bn = top bucket
    r = backtest(df, "TEST", mkt, fundamental_score=80)
    if r["detail"]:
        assert abs(r["detail"][0]["cost_pct"] - expect) < 1e-9, (mkt, r["detail"][0])

# 2. Regime gate parity + fail closed
from core.turbulence import regime_gate
assert regime_gate(list(np.linspace(100, 200, 300)))["risk_on"] is True
assert regime_gate(list(np.linspace(200, 100, 300)))["risk_on"] is False
assert regime_gate([100.0] * 30)["risk_on"] is False
assert regime_gate([100.0] * 100 + [np.nan])["risk_on"] is False

# 3. Drawdown halt/reset hysteresis + daily-loss fail closed
from core.risk import drawdown_state, daily_loss_halt
assert drawdown_state([100, 84])["halted"] is True          # -16%
assert drawdown_state([100, 84, 90])["halted"] is True      # -10% partial
assert drawdown_state([100, 84, 96])["halted"] is False     # -4% recovered
assert drawdown_state([100, 90])["halted"] is False
assert daily_loss_halt(100, 96) is True
assert daily_loss_halt(0, 96) is True  # corrupt fails closed

import core.portfolio as pf
import core.paper as paper

def buy(tk, entry=100.0, stop=90.0, target=130.0, **kw):
    return {"market": "IN", "ticker": tk, "action": "BUY", "entry": entry,
            "target": target, "stop_loss": stop, "confidence": 75,
            "veto_reasons": [], **kw}

with tempfile.TemporaryDirectory() as tmp:
    pf.DATA = tmp
    paper.DB = os.path.join(tmp, "paper.db")
    # 4. Paper fill costs: entry slipped up, exit slipped down, fees in net
    r = pf.consider_signal(buy("AAA.NS"), sector="Tech")
    assert r["opened"] and abs(r["fill_entry"] - 100.30) < 1e-9, r  # unknown ADTV conservative
    assert r["cost_amount"] > 0
    pos = pf.open_positions("IN")[0]
    net = pf.close_position("IN", pos["id"], 110.0, "target")
    expect = pos["qty"] * (110 * (1 - 0.0030) - 100.30) - r["cost_amount"]
    assert abs(net - round(expect, 2)) < 0.02, (net, expect)
    assert net < pos["qty"] * 10  # strictly worse than zero-cost

    # 5. Rejection log: regime, already-held, duplicate
    r = pf.consider_signal(buy("BBB.NS", regime_blocked=True,
                               regime="bear"), sector="Tech")
    assert not r["opened"] and r["reason"] == "regime_gate:bear", r
    assert pf.consider_signal(buy("CCC.NS"), sector="Tech")["opened"]
    r = pf.consider_signal(buy("CCC.NS"), sector="Tech")
    assert not r["opened"] and r["reason"] in (
        "already_held", "duplicate_idempotency_key"), r
    reasons = [x["reason"] for x in pf.rejections("IN")]
    assert "regime_gate:bear" in reasons, reasons

    # 6. Shadow caps: same daily budget (3/day) + max positions logic.
    # Fresh book: 3 shadow opens allowed, 4th blocked by daily budget.
    pf.DATA = tempfile.mkdtemp()
    for i in range(3):
        v = {"market": "IN", "ticker": f"S{i}.NS", "action": "HOLD",
             "entry": 100.0, "target": 130.0, "stop_loss": 98.0,
             "confidence": 70, "veto_reasons": ["red_flags:negative_fcf"]}
        assert pf.consider_signal(v, sector=f"Sec{i}")["opened"], i
    v = {"market": "IN", "ticker": "S3.NS", "action": "HOLD", "entry": 100.0,
         "target": 130.0, "stop_loss": 98.0, "confidence": 70,
         "veto_reasons": ["red_flags:negative_fcf"]}
    r = pf.consider_signal(v, sector="Sec3")
    assert not r["opened"] and "max_new_positions_per_day" in r["reason"], r
    # Shadow equity is on the same Rs10L capital base
    mtm = pf.mark_to_market("IN", {}, shadow=True)
    assert mtm["equity"] < 1_000_000  # costs/slippage already bite

    # 7. Snapshot idempotent per day (real + shadow separate tables)
    pf.snapshot_equity("IN", {}, note="a")
    pf.snapshot_equity("IN", {}, note="b")
    pf.snapshot_equity("IN", {}, note="a", shadow=True)
    pf.snapshot_equity("IN", {}, note="b", shadow=True)
    assert len(pf.equity_curve("IN")) == 1
    assert len(pf.equity_curve("IN", shadow=True)) == 1

    # 8. Daily-loss halt wired: yesterday equity 10L, today MTM -4%
    pf.DATA = tempfile.mkdtemp()
    c = pf._db("IN")
    yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    c.execute("INSERT INTO equity(ts,equity,cash,note) VALUES(?,?,?,?)",
              (yday + "T15:30:00", 1_000_000, 100_000, "eod"))
    c.commit(); c.close()
    # Open a position first via a book with no halt, then crash its price:
    # simpler: seed open position directly, mark down >3% of day-start.
    c = pf._db("IN")
    c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,stop_loss,"
              "opened,shadow,cost_amount) VALUES(?,?,?,?,?,?,?,?,?)",
              ("BIG.NS", "Tech", 5000, 100.0, 130.0, 90.0,
               yday + "T09:15:00", 0, 1080.0))
    c.commit(); c.close()
    r = pf.consider_signal(buy("NEW.NS"), sector="Finance",
                           prices={"BIG.NS": 80.0})
    assert not r["opened"] and r["reason"] == "daily_loss_halt", r

# 9. Signal ledger: dedupe, cleanup, outcome sync
with tempfile.TemporaryDirectory() as tmp:
    pf.DATA = tmp
    paper.DB = os.path.join(tmp, "paper.db")
    sig = {"market": "IN", "ticker": "AAA.NS", "action": "BUY",
           "entry": 100.0, "target": 130.0, "stop_loss": 90.0,
           "confidence": 88, "risk_reward": 3.0, "veto_reasons": [],
           "fundamental_score": 80, "technical_score": 80}
    assert paper.record(sig) is True
    assert paper.record(sig) is False  # same-day duplicate ignored
    # Inject legacy junk: duplicate key, NULL scores, conf>85, old date.
    c = paper._db()
    c.execute("DROP INDEX IF EXISTS idx_signals_idem")
    old = (datetime.date.today() - datetime.timedelta(days=3)).isoformat()
    c.execute("INSERT INTO signals(ts,market,ticker,action,entry,target,"
              "stop_loss,confidence,risk_reward,veto,status,idem_key) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (old + "T09:15:00", "IN", "OLD.NS", "BUY", 50, 65, 45, 92,
               3.0, "[]", "open", "legacykey1"))
    c.execute("INSERT INTO signals(ts,market,ticker,action,entry,target,"
              "stop_loss,confidence,risk_reward,veto,status,idem_key) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (old + "T09:16:00", "IN", "OLD.NS", "BUY", 51, 65, 45, 92,
               3.0, "[]", "open", "legacykey1"))
    c.commit(); c.close()
    out = paper.cleanup_legacy()
    assert out["before"]["duplicate_idem_keys"] == 1, out
    assert out["after"]["duplicate_idem_keys"] == 0, out
    assert out["after"]["null_score_rows"] == 0, out
    assert out["after"]["confidence_over_85"] == 0, out
    # Old signal with no position expires; today's stays open.
    statuses = paper.sync_signal_outcomes(data_dir=tmp)
    assert statuses.get("expired") == 1 and statuses.get("open") == 1, statuses
    # Closed position decides win/loss on net P&L.
    pf.DATA = tmp
    r = pf.consider_signal(buy("AAA.NS"), sector="Tech")
    assert r["opened"], r
    pos = pf.open_positions("IN")[0]
    pf.close_position("IN", pos["id"], 120.0, "target")
    statuses = paper.sync_signal_outcomes(data_dir=tmp)
    assert statuses.get("closed_win") == 1, statuses

print("test_phase1 OK")
