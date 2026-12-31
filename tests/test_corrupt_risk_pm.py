"""Corrupt risk-team / portfolio-manager inputs must fail closed.

A missing/non-dict proposal or signal, corrupt held rows and malformed
equity rows crashed the scan (KeyError/TypeError); a non-numeric
fundamental crashed the veto comparison; a bare-string veto_reasons
leaked through as a string. Unknown exposure is never no exposure.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agents.risk_team import risk_review
from agents.portfolio_manager import portfolio_decision
from core.engine import Candidate, Scores, veto_reasons

C = Candidate("X", "US", 100, 120, 90, adtv=1e9)
S = Scores(80, 80, 80, 80)
BUY = {"action": "BUY", "entry": 100, "stop_loss": 95, "ticker": "X"}

# Clean inputs unchanged.
assert risk_review(C, S, {"proposed_action": "BUY"})["approved"]
assert not risk_review(C, S, {"proposed_action": "HOLD"})["approved"]
assert portfolio_decision(BUY, 100000, [])["decision"] == "BUY"
assert portfolio_decision({"action": "HOLD", "veto_reasons": ["x"]},
                          100000, []) == {"decision": "HOLD",
                                          "reasons": ["x"]}

# Corrupt proposals: never approved, never crash.
for proposal in (None, {}, {"proposed_action": None}, "BUY", 5):
    out = risk_review(C, S, proposal)
    assert not out["approved"] and out["veto_reasons"], out
assert not risk_review(None, S, {"proposed_action": "BUY"})["approved"]
assert not risk_review(C, None, {"proposed_action": "BUY"})["approved"]

# Non-numeric scores / levels / red_flags: vetoed, not a crash.
for c, s in ((C, Scores("x", 80, 80, 80)),
             (C, Scores("80", 80, 80, 80)),
             (Candidate("X", "US", "100", "120", "90", adtv=1e9), S),
             (Candidate("X", "US", 100, 120, 90, adtv=1e9, red_flags=5), S)):
    assert veto_reasons(c, s), (c, s)
    assert not risk_review(c, s, {"proposed_action": "BUY"})["approved"]

# Corrupt signals / held / equity: HOLD with reasons, never BUY/crash.
for sig, held, curve in (
        (None, [], None), ({}, [], None), ({"action": None}, [], None),
        ({"action": "BUY"}, [], None),
        (BUY, None, None), (BUY, [None], None), (BUY, "X", None),
        (BUY, [], [100, 200]), (BUY, [], "junk"),
        (BUY, [], [("2026-12-31", 100, 200)])):
    out = portfolio_decision(sig, 100000, held, equity_curve=curve)
    assert out["decision"] == "HOLD" and out["reasons"], out

# Bare-string veto_reasons normalises to a list.
out = portfolio_decision({"action": "HOLD", "veto_reasons": "x"}, 100000, [])
assert out == {"decision": "HOLD", "reasons": ["x"]}, out

print("ok")
