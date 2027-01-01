import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.mirrors import (AlpacaPaperClient, PaperOnlyError, confirm_manual,
    desired_in_positions, desired_us_positions, order_payload, reconcile_plan,
    sync_alpaca, validate_paper_env)
NAN, INF = float("nan"), float("inf")

# Paper-only guard: missing/unknown account number fails closed (was fail-open)
for acct in ({}, {"account_number": ""}, {"account_number": None},
             {"account_number": 123}, [], "PA123"):
    c = AlpacaPaperClient("k", "s", env={}, transport=lambda *a, r=acct: (200, r))
    try: c.account(); assert False, acct
    except PaperOnlyError: pass
# Live flags with whitespace / synonyms refuse
for env in ({"ALPACA_PAPER_TRADE": " live "}, {"ALPACA_PAPER_TRADE": "no"},
            {"ALPACA_LIVE": " true "}, {"ALPACA_LIVE": "on"}, "junk"):
    try: validate_paper_env(env); assert False, env
    except PaperOnlyError: pass

# Corrupt quantities never become an order (NaN actual used to plan sell qty=nan)
for desired, actual in ([{"symbol": "AAPL", "qty": 10}], {"AAPL": NAN}), \
        ([{"symbol": "AAPL", "qty": INF}], {}), ([{"symbol": "AAPL", "qty": True}], {}), \
        ([{"symbol": "AAPL", "qty": -1}], {}), ([{"symbol": None, "qty": 1}], {}), \
        ("AAPL", {}), ([], {"AAPL": "bad"}), ([], []):
    try: reconcile_plan(desired, actual); assert False, (desired, actual)
    except ValueError: pass
# Bare-string managed = that one symbol, not per-character
plan = reconcile_plan([], {"TSLA": 3}, managed="TSLA")
assert plan[0]["symbol"] == "TSLA" and plan[0]["qty"] == 3
# Valid plan unchanged
plan = reconcile_plan([{"symbol": "BRK-B", "qty": 2}], {"BRK.B": 1})
assert plan[0]["symbol"] == "BRK.B" and plan[0]["qty"] == 1

for item in ({"symbol": "AAPL", "side": "buy", "qty": NAN, "desired_qty": 1},
             {"symbol": "AAPL", "side": "buy", "qty": 0, "desired_qty": 0},
             {"symbol": "", "side": "buy", "qty": 1, "desired_qty": 1},
             {"symbol": "AAPL", "side": "hold", "qty": 1, "desired_qty": 1}, None):
    try: order_payload(item); assert False, item
    except PaperOnlyError: pass
pay = order_payload({"symbol": "AAPL", "side": "buy", "qty": 6, "desired_qty": 10,
                     "entry": True, "stop_loss": 1, "target": 2})
assert pay["qty"] == "6" and "order_class" not in pay  # bool entry: no bracket

# Corrupt Alpaca positions payload aborts instead of poisoning reconcile
for payload in ([{"symbol": "AAPL", "qty": "nan"}], [{"qty": "1"}], {"AAPL": 1}, [None]):
    c = AlpacaPaperClient("k", "s", env={}, transport=lambda *a, r=payload: (200, r))
    try: c.positions(); assert False, payload
    except PaperOnlyError: pass
c = AlpacaPaperClient("k", "s", env={},
    transport=lambda *a: (200, [{"symbol": "BRK.B", "qty": "4"}]))
assert c.positions() == {"BRK.B": 4.0}

# submit validates payload; execute must be exactly True
c = AlpacaPaperClient("k", "s", env={}, transport=lambda *a: (200, {}))
for payload in ({"symbol": "AAPL", "side": "buy", "qty": "nan"}, None, {"side": "buy"}):
    try: c.submit(payload); assert False, payload
    except PaperOnlyError: pass
calls = []
def transport(method, url, headers, body):
    calls.append(method)
    if url.endswith("/v2/account"): return 200, {"account_number": "PA1"}
    if url.endswith("/v2/positions"): return 200, []
    if "by_client_order_id" in url: return 404, {"message": "not found"}
    return 200, {"id": "o1", "status": "accepted"}
with tempfile.TemporaryDirectory() as d:
    client = AlpacaPaperClient("k", "s", env={}, transport=transport)
    out = sync_alpaca(execute="false", client=client,
                      desired=[{"symbol": "AAPL", "qty": 1}],
                      ledger_path=os.path.join(d, "m.db"),
                      env={"ALPACA_PAPER_MIRROR_ENABLED": "1"})
    assert out["execute"] is False and "POST" not in calls

# IN desired positions: corrupt qty/ticker skipped, never crash (US parity)
with tempfile.TemporaryDirectory() as d:
    for name, fn in (("in.db", desired_in_positions), ("us.db", desired_us_positions)):
        p = os.path.join(d, name); con = sqlite3.connect(p)
        con.execute("CREATE TABLE positions(ticker TEXT,qty REAL,entry REAL,"
                    "stop_loss REAL,target REAL,shadow INT,status TEXT)")
        con.executemany("INSERT INTO positions VALUES(?,?,?,?,?,0,'open')",
            [("INFY.NS", INF, 1, 1, 2), ("TCS", "bad", 1, 1, 2), (None, 5, 1, 1, 2),
             ("RELIANCE.NS", 3, NAN, 1, 2)])
        con.commit(); con.close()
        rows = fn(p)
        assert len(rows) == 1 and rows[0]["qty"] == 3 and rows[0]["entry"] is None, rows

# confirm_manual corrupt inputs raise ValueError, not crash
for args in ((None, "AAPL", "ref"), ("frontpage", None, "ref"),
             ("frontpage", "AAPL", None), ("nope", "AAPL", "ref")):
    try: confirm_manual(*args, ledger_path=":memory:"); assert False, args
    except ValueError: pass
print("corrupt mirrors ok")
