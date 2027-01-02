"""Corrupt reflection/paper inputs fail closed: non-string market
crashed closed_trades on .lower(), "../" market escaped the data
dir, a non-text idem_key crashed sync on .endswith, string qty
crashed the P&L fallback, and inf net_pnl must not fake a win.
Paper only, temp DBs, no network."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core.paper as paper
from core.reflection import closed_trades

for bad in [None, 123, True, "", "XX", "../../etc/passwd", "in"]:
    assert closed_trades(bad) == [], bad

with tempfile.TemporaryDirectory() as tmp:
    c = sqlite3.connect(os.path.join(tmp, "paper_in.db"))
    c.execute("CREATE TABLE positions(idem_key, status, reason,"
              " net_pnl, qty, entry, exit)")
    c.executemany("INSERT INTO positions VALUES(?,?,?,?,?,?,?)", [
        (123, "closed", "target", 10, 1, 100, 110),       # corrupt key
        ("k-strqty", "closed", "target", None, "x", 100, 110),
        ("k-infnet", "closed", "target", float("inf"), 1, 100, 110),
        ("k-win", "closed", "target", 10.0, 1, 100, 110),
        ("k-fallback", "closed", "target", None, 2, 100, 110),
    ])
    c.commit(); c.close()
    paper.DB = os.path.join(tmp, "paper.db")
    c = paper._db()
    for i, key in enumerate(["k-strqty", "k-infnet",
                             "k-win", "k-fallback"]):
        c.execute("INSERT INTO signals(id,ts,market,ticker,action,"
                  "idem_key,status) VALUES(?,?,?,?,?,?,?)",
                  (i + 1, "2020-01-01", "IN", "AAA", "BUY", key, "open"))
    # Corrupt stored ts must not crash the expiry recompute.
    c.execute("INSERT INTO signals(id,ts,market,ticker,action,"
              "idem_key,status) VALUES(?,?,?,?,?,?,?)",
              (99, 12345, "IN", "BBB", "BUY", "k-corrupt-ts", "open"))
    c.commit(); c.close()
    result = paper.sync_signal_outcomes(data_dir=tmp)
    assert result == {"closed_win": 2, "closed_loss": 2,
                      "expired": 1}, result

print("test_corrupt_reflection_paper OK")
