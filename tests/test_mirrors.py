import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.mirrors import (AlpacaPaperClient, PaperOnlyError, confirm_manual,
    mirror_status, normalize_us, order_payload, reconcile_plan, sync_alpaca,
    validate_paper_env)

assert normalize_us("BRK-B") == "BRK.B"
# Live endpoint / live flag fail closed
for env in ({"APCA_API_BASE_URL": "https://api.alpaca.markets"},
            {"ALPACA_PAPER_TRADE": "false"}, {"ALPACA_LIVE": "1"}):
    try:
        validate_paper_env(env); assert False, env
    except PaperOnlyError: pass
assert validate_paper_env({}) == "https://paper-api.alpaca.markets"

desired = [{"symbol": "AAPL", "qty": 10, "entry": 200, "stop_loss": 190, "target": 220},
           {"symbol": "MSFT", "qty": 5, "entry": 400, "stop_loss": 380, "target": 440}]
plan = reconcile_plan(desired, {"AAPL": 4, "TSLA": 3, "NVDA": 2}, managed=["TSLA"])
assert {(p["symbol"], p["side"], p["qty"]) for p in plan} == \
    {("AAPL", "buy", 6), ("MSFT", "buy", 5), ("TSLA", "sell", 3)}  # NVDA unmanaged kept
pay = order_payload(plan[0])
assert pay["order_class"] == "bracket" and pay["client_order_id"].startswith("eywa-paper-")

calls = []
def transport(method, url, headers, body):
    assert url.startswith("https://paper-api.alpaca.markets/")
    assert headers["APCA-API-KEY-ID"] == "k"
    calls.append((method, url, body))
    if url.endswith("/v2/account"):
        return 200, {"account_number": "PA123", "equity": "10000"}
    if url.endswith("/v2/positions"):
        return 200, [{"symbol": "AAPL", "qty": "4"}]
    if "by_client_order_id" in url:
        return 404, {"message": "not found"}
    if method == "POST":
        return 200, {"id": "ord1", "status": "accepted"}
    return 200, {}

with tempfile.TemporaryDirectory() as d:
    ledger = os.path.join(d, "m.db")
    client = AlpacaPaperClient("k", "s", env={}, transport=transport)
    dry = sync_alpaca(execute=False, client=client, desired=desired,
                      ledger_path=ledger, env={})
    assert dry["status"] == "ok" and all(o["status"] == "dry_run" for o in dry["orders"])
    assert not [c for c in calls if c[0] == "POST"]
    # Execute without enable flag refuses
    try:
        sync_alpaca(execute=True, client=client, desired=desired,
                    ledger_path=ledger, env={}); assert False
    except PaperOnlyError: pass
    live = sync_alpaca(execute=True, client=client, desired=desired,
                       ledger_path=ledger,
                       env={"ALPACA_PAPER_MIRROR_ENABLED": "1"})
    assert all(o["status"] == "accepted" for o in live["orders"])
    assert len([c for c in calls if c[0] == "POST"]) == 2
    # Manual confirmation requires ref, starts pending
    st = mirror_status(ledger_path=ledger, env={})
    assert st["paper_only"] and st["alpaca"] == "not_configured"
    try:
        confirm_manual("frontpage", "RELIANCE", "", ledger_path=ledger); assert False
    except ValueError: pass

# Non-paper account aborts
bad = AlpacaPaperClient("k", "s", env={}, transport=lambda *a: (200, {"account_number": "12345"}))
try:
    bad.account(); assert False
except PaperOnlyError: pass
# Unconfigured sync is honest, no fake orders
assert sync_alpaca(env={}, desired=desired)["status"] == "not_configured"
print("mirrors ok")
