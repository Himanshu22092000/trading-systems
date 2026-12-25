"""Backtest-fix tests (25 Dec 2026): dividend adjustment, India lagged
PIT fence, swarm-in-backtest, empty metrics, sizing clamps."""
import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
from core.data import _adjust_ohlc, india_fundamentals_as_of
from core.metrics import trade_metrics
from core.backtest import backtest, portfolio_equity, _swarm_check
from core.factors import factor_score

# dividend adjustment: historical prices scaled, latest bar unchanged
df = pd.DataFrame({"Open": [100., 100.], "High": [110., 110.],
                   "Low": [90., 90.], "Close": [100., 100.],
                   "Volume": [1e6, 1e6]})
adj = _adjust_ohlc(df, [90., 100.])
assert adj.Close.iloc[0] == 90 and adj.Close.iloc[1] == 100
assert adj.Open.iloc[0] == 90
assert _adjust_ohlc(df, None) is df

# India lagged PIT: statement usable only 60d after period-end
stmts = {"revenue": {"2024-03-31": 100.0, "2025-03-31": 120.0},
         "net_income": {"2024-03-31": 10.0, "2025-03-31": 15.0},
         "equity": {"2024-03-31": 50.0, "2025-03-31": 60.0},
         "total_debt": {"2025-03-31": 30.0},
         "free_cashflow": {"2025-03-31": 5.0}}
early = india_fundamentals_as_of("X.NS", "2025-04-15", statements=stmts)
assert early["profitMargins"] == 0.10  # FY25 not yet usable (lag)
late = india_fundamentals_as_of("X.NS", "2025-06-15", statements=stmts)
assert late["profitMargins"] == 0.125 and abs(late["revenueGrowth"] - 0.2) < 1e-9
assert late["pit"] == "lagged_annual_approx"

# empty trade metrics must not KeyError downstream (swarm IN = 0 trades)
m = trade_metrics([])
assert m["trades"] == 0 and m["avg_win_pct"] is None

# swarm check: strong F/T + quality fund passes; proxy fund cannot
fac = {"momentum_60d": 0.1, "momentum_20d": 0.05,
       "distance_52w_high": -0.02, "volatility_20d": 0.2,
       "volume_trend": 1.0}
fund = {"returnOnEquity": 0.25, "debtToEquity": 20, "trailingPE": 12,
        "revenueGrowth": 0.2, "profitMargins": 0.2, "freeCashflow": 1e9}
ok, mod, cons = _swarm_check("TEST", 85, 85, [], fund, fac)
assert ok and cons["quorum_met"], cons["quorum"]
ok2, _, cons2 = _swarm_check("TEST.NS", 60, 85, [], {}, fac)
assert not ok2  # persona quorum impossible without fund data

# factor variant drops distance-52w term only
f = dict(fac, distance_52w_high=-0.01)
assert factor_score(f, "live") == factor_score(f, "with_dist52") - 8

# backtest with swarm + live stop runs; portfolio clamps skip entries
n = 400
close = np.linspace(50, 160, n)
bdf = pd.DataFrame({"Open": close, "High": close * 1.02,
                    "Low": close * 0.98, "Close": close,
                    "Volume": np.full(n, 1e7)},
                   index=pd.date_range("2023-01-02", periods=n, freq="B"))
r = backtest(bdf, "TEST", "US", swarm=True, stop_mode="live_support",
             fundamental_score=85)
assert "detail" in r
trades = [{"ticker": "TEST", "entry_day": "2023-06-01",
           "exit_day": "2023-06-20", "entry": 100.0, "stop": 90.0,
           "return_pct": 5.0}] * 5
eq = portfolio_equity({"TEST": bdf}, trades, "2023-06-01", "2023-07-01",
                      sizing_mode="risk", max_new_per_day=2,
                      sector_map={"TEST": "Tech"}, max_sector_pct=25.0)
assert eq["skipped_concurrency_cap"] >= 3
print("backtest-fix tests pass")
