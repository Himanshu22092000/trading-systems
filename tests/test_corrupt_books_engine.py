"""Corrupt candidate/book inputs fail closed: unknown market and
non-string red_flags crashed veto_reasons/book_a with KeyError/
TypeError (taking the scan down), a bare-string red_flags exploded
into per-character flags, and corrupt live confidence crashed
split_books or stored NaN as the overlay delta."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.books import book_a, split_books
from core.engine import Candidate, Scores, veto_reasons

GOOD = Candidate("X", "IN", 100, 120, 90, 1e9)
S = Scores(80, 80, 50, 50)
assert veto_reasons(GOOD, S) == []
assert book_a(80, 80, GOOD)["action"] == "BUY"
ok = split_books(80, 80, GOOD, "BUY", 80, [])
assert ok["overlay_delta_confidence"] == 80 - ok["book_a"]["confidence"]

for bad in [Candidate("X", "XX", 100, 120, 90, 1e9),
            Candidate("X", None, 100, 120, 90, 1e9)]:
    assert "invalid_market" in veto_reasons(bad, S)
    a = book_a(80, 80, bad)
    assert a["action"] == "HOLD" and "invalid_market" in a["veto_reasons"]

for flags, expect in [([123], "red_flags:123"),
                      ("fraud", "red_flags:fraud"),
                      (["a", "b"], "red_flags:a,b")]:
    c = Candidate("X", "IN", 100, 120, 90, 1e9, red_flags=flags)
    assert expect in veto_reasons(c, S), veto_reasons(c, S)
    assert expect in book_a(80, 80, c)["veto_reasons"]

for bad_conf in [float("nan"), float("inf"), "high", None]:
    r = split_books(80, 80, GOOD, "BUY", bad_conf, [],
                    debate_modifier=float("nan"))
    assert r["overlay_delta_confidence"] is None, r
    assert r["book_b"]["confidence"] is None, r
    assert r["book_b"]["debate_modifier"] == 0.0, r

print("test_corrupt_books_engine OK")
