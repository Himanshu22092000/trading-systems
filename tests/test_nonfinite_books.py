import sys
sys.path.insert(0, ".")
from core.books import book_a
from core.engine import Candidate, Scores, veto_reasons

NAN, INF = float("nan"), float("inf")

def _cand(**kw):
    base = dict(entry=100.0, target=130.0, stop_loss=90.0, adtv=1e9)
    base.update(kw)
    return Candidate("X", "IN", **base)

def test_normal_book_a_unchanged():
    r = book_a(80, 80, _cand())
    assert r["action"] == "BUY" and r["veto_reasons"] == []

def test_corrupt_market_data_fails_closed():
    # NaN adtv slipped past the liquidity floor (NaN < floor is False),
    # so Book A said BUY where engine.veto_reasons vetoed
    # invalid_market_data. Same for inf adtv / corrupt levels.
    for kw in ({"adtv": NAN}, {"adtv": INF}, {"adtv": None},
               {"entry": NAN}, {"target": INF}, {"stop_loss": NAN}):
        r = book_a(80, 80, _cand(**kw))
        assert r["action"] == "HOLD", kw
        assert "invalid_market_data" in r["veto_reasons"], kw
    # Parity: engine names the same reason for the NaN-adtv case.
    assert "invalid_market_data" in veto_reasons(
        _cand(adtv=NAN), Scores(80, 80, 50, 50))

def test_corrupt_scores_fail_closed():
    for f, t in ((NAN, 80), (80, NAN), (INF, 80), (None, 80)):
        r = book_a(f, t, _cand())
        assert r["action"] == "HOLD", (f, t)
        assert "invalid_scores" in r["veto_reasons"], (f, t)

if __name__ == "__main__":
    test_normal_book_a_unchanged()
    test_corrupt_market_data_fails_closed()
    test_corrupt_scores_fail_closed()
    print("test_nonfinite_books OK")
