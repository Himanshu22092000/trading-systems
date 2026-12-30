import sys, math
sys.path.insert(0, ".")
from core.factors import (fundamental_factors, zscores, rank_scores,
                          composite_rank, information_coefficient)

NAN, INF = float("nan"), float("inf")

def test_normal_unchanged():
    f = fundamental_factors({"trailingPE": 20.0, "returnOnEquity": 0.15,
                             "debtToEquity": 50.0, "profitMargins": 0.1,
                             "revenueGrowth": 0.2, "marketCap": math.e ** 10})
    assert f["value_earnings_yield"] == 0.05
    assert f["quality_roe"] == 0.15 and f["quality_low_leverage"] == -0.5
    assert abs(f["size_log_mcap"] - 10.0) < 1e-9
    assert zscores({"a": 1, "b": 2, "c": 3}) == {"a": -1.0, "b": 0.0, "c": 1.0}
    assert rank_scores({"a": 1, "b": 2}) == {"a": 50.0, "b": 100.0}

def test_corrupt_factors_fail_closed():
    # inf ROE used to poison composite_rank for EVERY ticker (all NaN);
    # inf ranked top in rank_scores; log(negative mcap) gave NaN.
    for bad in (NAN, INF, -INF, None, "x"):
        f = fundamental_factors({"trailingPE": bad, "returnOnEquity": bad,
                                 "debtToEquity": bad, "profitMargins": bad,
                                 "revenueGrowth": bad, "marketCap": bad})
        assert all(v is None for v in f.values()), (bad, f)
    assert fundamental_factors({"marketCap": -5})["size_log_mcap"] is None
    z = zscores({"a": 1, "b": 2, "c": 3, "d": INF, "e": NAN})
    assert z["d"] == 0.0 and z["e"] == 0.0
    assert all(math.isfinite(v) for v in z.values())
    r = rank_scores({"a": 1, "b": 2, "c": INF, "d": NAN})
    assert r["c"] == 50.0 and r["d"] == 50.0 and r["b"] == 100.0
    ranks = composite_rank({t: {"momentum_60d": 0.1, "quality_roe": roe}
                            for t, roe in [("A", 0.1), ("B", 0.2),
                                           ("C", 0.15), ("D", INF)]})
    assert all(math.isfinite(v) for v in ranks.values()), ranks
    assert ranks["B"] > ranks["A"]  # clean tickers still ordered
    ic = information_coefficient(
        {str(i): float(i) for i in range(10)} | {"x": INF},
        {str(i): float(i) for i in range(10)} | {"x": 0.0})
    assert ic == 1.0, ic
    assert information_coefficient({str(i): 1.0 for i in range(10)},
                                   {str(i): float(i) for i in range(10)}) is None

if __name__ == "__main__":
    test_normal_unchanged()
    test_corrupt_factors_fail_closed()
    print("test_nonfinite_factors OK")
