"""Corrupt signal values must not enter the paper ledger as 'ok'.

NaN binds to SQLite as NULL and inf is stored as inf, so a corrupt
scan result was recorded with data_quality='ok' (and confidence
capped to 85 via min(85, nan)), polluting calibration. A closed
position with inf net P&L likewise synced as a fake closed_win.
"""
import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import paper

BASE = {"market": "IN", "ticker": "AAA.NS", "action": "BUY",
        "entry": 100.0, "target": 130.0, "stop_loss": 90.0,
        "confidence": 70, "risk_reward": 3.0, "veto_reasons": [],
        "fundamental_score": 80, "technical_score": 80}

with tempfile.TemporaryDirectory() as tmp:
    paper.DB = os.path.join(tmp, "paper.db")

    # Clean signal still records as ok.
    assert paper.record(dict(BASE)) is True
    c = paper._db()
    row = c.execute("SELECT entry,confidence,data_quality FROM signals "
                    "WHERE ticker='AAA.NS'").fetchone()
    assert row == (100.0, 70, "ok"), row
    c.close()

    # Corrupt numerics: stored as NULL/0, flagged, never 'ok'/85.
    for i, bad in enumerate((float("nan"), float("inf"), "junk")):
        sig = dict(BASE, ticker=f"BAD{i}.NS", entry=bad, target=bad,
                   stop_loss=bad, confidence=bad, risk_reward=bad,
                   fundamental_score=bad)
        assert paper.record(sig) is True
        c = paper._db()
        row = c.execute("SELECT entry,target,stop_loss,confidence,"
                        "risk_reward,f_score,data_quality FROM signals "
                        "WHERE ticker=?", (f"BAD{i}.NS",)).fetchone()
        c.close()
        assert row[:3] == (None, None, None), row
        assert row[3] == 0 and row[4] is None and row[5] is None, row
        assert row[6] != "ok", row

    # Legitimately missing entry (invalid daily close -> HOLD) is
    # not corruption: still 'ok'.
    sig = dict(BASE, ticker="HOLD.NS", action="HOLD", entry=None,
               target=None, stop_loss=None)
    assert paper.record(sig) is True
    c = paper._db()
    row = c.execute("SELECT entry,data_quality FROM signals "
                    "WHERE ticker='HOLD.NS'").fetchone()
    c.close()
    assert row == (None, "ok"), row

    # Closed position with inf net P&L must not sync as a win.
    pc = sqlite3.connect(os.path.join(tmp, "paper_in.db"))
    pc.execute("CREATE TABLE positions(idem_key TEXT,status TEXT,"
               "reason TEXT,net_pnl REAL,qty REAL,entry REAL,exit REAL)")
    from core.models import idempotency_key
    import datetime
    key = idempotency_key("IN", datetime.date.today().isoformat(), "AAA.NS")
    pc.execute("INSERT INTO positions VALUES(?,?,?,?,?,?,?)",
               (key, "closed", "target", float("inf"), 10, 100.0, 130.0))
    pc.commit(); pc.close()
    paper.sync_signal_outcomes(data_dir=tmp)
    c = paper._db()
    status = c.execute("SELECT status FROM signals "
                       "WHERE ticker='AAA.NS'").fetchone()[0]
    c.close()
    assert status == "closed_loss", status

print("test_nonfinite_paper_ledger OK")
