"""Corrupt portfolio inputs fail closed: a NaN exit price closed the
position with net_pnl=NaN (poisoning realised/cash/equity), a NaN
target opened a position that could never target-exit, and non-dict
signals / unknown markets / string confidence crashed the scan.
Paper only, temp DB, no network."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core.portfolio as pf

NAN, INF = float("nan"), float("inf")


def buy(tk, **kw):
    return {"market": "IN", "ticker": tk, "action": "BUY", "entry": 100.0,
            "target": 130.0, "stop_loss": 90.0, "confidence": 75,
            "veto_reasons": [], **kw}


with tempfile.TemporaryDirectory() as tmp:
    pf.DATA = tmp
    # Corrupt signals never crash, never open, never create a DB file
    # for an unknown/traversal market name.
    for bad, reason in [(None, "invalid_signal"), ("x", "invalid_signal"),
                        (buy("A.NS", market="../../evil"), "invalid_market"),
                        (buy("A.NS", market=None), "invalid_market"),
                        (buy(""), "invalid_ticker"),
                        (buy("A.NS", target=NAN), "invalid_levels"),
                        (buy("A.NS", target=INF), "invalid_levels"),
                        (buy("A.NS", target=90.0), "invalid_levels"),
                        (buy("A.NS", entry=True), "invalid_levels"),
                        (buy("A.NS", entry="100"), "invalid_levels"),
                        (buy("A.NS", stop_loss=NAN), "invalid_levels"),
                        (buy("A.NS", stop_loss=100.0), "invalid_levels")]:
        r = pf.consider_signal(bad, sector="Tech")
        assert not r["opened"] and r["reason"] == reason, (bad, r)
    assert not os.path.exists(os.path.join(tmp, "evil.db"))
    # String confidence on a vetoed signal: no shadow, no crash.
    r = pf.consider_signal(buy("V.NS", action="HOLD", veto_reasons=["x"],
                               confidence="high"), sector="Tech")
    assert r == {"opened": False, "reason": "not_a_buy"}, r

    # Valid signal still opens; corrupt ATR/quote-age are sanitised.
    r = pf.consider_signal(buy("AAA.NS", atr=NAN, quote_age_seconds="old",
                               price_source="yahoo_1m"), sector="Tech")
    assert r["opened"], r
    pos = pf.open_positions("IN")[0]
    assert pos["atr"] is None, pos

    # Corrupt exit price/qty: position stays open, no P&L booked.
    for bad_price in [NAN, INF, -50.0, 0, True, "120", None]:
        assert pf.close_position("IN", pos["id"], bad_price, "test") is None
        assert len(pf.open_positions("IN")) == 1, bad_price
    for bad_qty in [NAN, INF, True, "5"]:
        assert pf.close_position("IN", pos["id"], 120.0, "test",
                                 qty_to_close=bad_qty) is None
        assert len(pf.open_positions("IN")) == 1, bad_qty
    assert pf.close_position("XX", pos["id"], 120.0, "test") is None

    # Valid close still books finite net P&L.
    net = pf.close_position("IN", pos["id"], 120.0, "target")
    assert net is not None and net == net and abs(net) != INF, net
    assert pf.open_positions("IN") == []

print("test_corrupt_portfolio OK")
