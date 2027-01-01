import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core.autotrader as at

# Day/market validation: traversal and corrupt values never reach a path.
for bad in ("../../evil", "2026-13-01", "2026-1-1", 20261231, ["2026-12-31"]):
    try:
        at.daily_report(bad, write=False); raise AssertionError(bad)
    except ValueError:
        pass
try:
    at.market_report("../../etc", "2026-12-31"); raise AssertionError("market")
except ValueError:
    pass

with tempfile.TemporaryDirectory() as d:
    at.DATA = d
    # Missing DBs: report abstains instead of creating/crashing.
    rep, md = at.daily_report("2026-12-31", write="false")  # string never writes
    assert not os.path.exists(os.path.join(d, "reports"))
    assert rep["markets"][0]["equity"] == rep["markets"][0]["capital"]
    # Corrupt rows: text/NaN-ish P&L, text qty, corrupt equity.
    for m in ("in", "us"):
        c = sqlite3.connect(os.path.join(d, f"paper_{m}.db"))
        c.execute("CREATE TABLE positions (ticker TEXT, qty, entry, stop_loss, target,"
                  " opened TEXT, reason TEXT, exit, net_pnl, closed TEXT, status TEXT, shadow INT)")
        c.execute("CREATE TABLE equity (ts TEXT, equity, cash)")
        c.execute("INSERT INTO positions VALUES ('BAD','x','y','z',NULL,'2026-12-31','r',NULL,'lots','2026-12-31','closed',0)")
        c.execute("INSERT INTO positions VALUES ('OK',1,100,95,120,'2026-12-31','r',110,10,'2026-12-31','closed',0)")
        c.execute("INSERT INTO positions VALUES ('OPENBAD','x',100,95,120,'2026-12-31','r',NULL,NULL,NULL,'open',0)")
        c.execute("INSERT INTO equity VALUES ('2026-12-31','corrupt',0)")
        c.commit(); c.close()
    r = at.market_report("IN", "2026-12-31")
    assert r["realised_total"] == 10 and r["realised_yesterday"] == 10, r
    assert r["win_rate_pct"] == 100.0 and r["closed_total"] == 2
    assert r["risk_breaches_over_3pct"] == ["OPENBAD"]  # unknown risk fails closed
    assert r["equity"] == r["capital"] and r["pnl_pct"] == 0
    rep, md = at.daily_report("2026-12-31", write=True)
    assert os.path.exists(os.path.join(d, "reports", "paper-2026-12-31.md"))
print("corrupt autotrader ok")
