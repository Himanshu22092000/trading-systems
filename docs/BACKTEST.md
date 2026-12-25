# Backtest results — 25 Dec 2026

Matrix run at user request ("backtest on last 2-5 years data").
Command: `.venv/bin/python run.py backtest IN|US --years 2|3|5 [--cost-mult 2] [--walk-forward]`
Core universe (20 tickers/market, all fetched OK, no errors). Extra
history fetched (5y for 2/3y windows, 10y for 5y) so the 200-bar
indicator warmup sits before the signal window. Signal at close T,
fill T+1 open, SL-before-target same bar, trailing stop, 60d max hold,
confidence ≥72, breakout-zone + regime (index > EMA50) filters —
unchanged strategy parameters; nothing tuned for these results.

**Verdict: no proven edge. The system badly trails buy-hold in every
window.** Only US 3y / IN 5y / US 2y are even positive at 1x costs,
and every cell turns negative at 2x costs. Paper only.

## Results (1x costs: 0.15% slippage/side + fees IN 0.12% / US 0.05% RT)

| Mkt | Win | Window | Tickers | Trades | Win% | Trade-sum | Avg/trade | Sharpe* | MaxDD† | PF | Equity† | Index B&H | EW universe B&H |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IN | 2y | 2024-12-24→2026-12-24 | 20 | 87 | 27.6% | -70.86% | -0.81% | -1.25 | 7.24% | 0.65 | -6.92% | +6.54% | +5.15% |
| IN | 3y | 2023-12-24→2026-12-24 | 20 | 161 | 32.3% | -103.60% | -0.64% | -1.04 | 13.54% | 0.72 | -9.99% | +17.90% | +25.82% |
| IN | 5y | 2021-12-24→2026-12-24 | 20 | 273 | 39.9% | +26.63% | +0.10% | 0.16 | 12.64% | 1.05 | +2.40% | +48.68% | +128.66% |
| US | 2y | 2024-12-24→2026-12-24 | 20 | 111 | 40.5% | +17.33% | +0.16% | 0.26 | 7.81% | 1.08 | +1.62% | +23.03% | +22.83% |
| US | 3y | 2023-12-24→2026-12-24 | 20 | 218 | 39.4% | +83.59% | +0.38% | 0.68 | 7.28% | 1.21 | +8.43% | +55.63% | +71.50% |
| US | 5y | 2021-12-24→2026-12-24 | 20 | 319 | 35.7% | +12.34% | +0.04% | 0.07 | 8.22% | 1.02 | +0.88% | +55.10% | +106.88% |

\* Sharpe from trade returns, annualised by observed trade frequency.
† Equity/MaxDD: 10% notional per trade, sequential approximation
(overlapping positions not netted) — not a real portfolio curve.
Trade-sum is the unweighted sum of per-trade % returns.

## Cost sensitivity (2x = double slippage + fees)

| Mkt | Win | Costs | Trades | Win% | Trade-sum | PF | Equity† | MaxDD† |
|---|---|---|---|---|---|---|---|---|
| IN | 2y | .0x | 87 | 27.6% | -70.86% | 0.65 | -6.92% | 7.24% |
| IN | 2y | .0x | 86 | 27.9% | -106.97% | 0.51 | -10.22% | 10.22% |
| IN | 3y | .0x | 161 | 32.3% | -103.60% | 0.72 | -9.99% | 13.54% |
| IN | 3y | .0x | 159 | 29.6% | -165.87% | 0.58 | -15.43% | 18.09% |
| IN | 5y | .0x | 273 | 39.9% | +26.63% | 1.05 | +2.40% | 12.64% |
| IN | 5y | .0x | 272 | 36.8% | -103.30% | 0.82 | -10.07% | 18.07% |
| US | 2y | .0x | 111 | 40.5% | +17.33% | 1.08 | +1.62% | 7.81% |
| US | 2y | .0x | 110 | 40.0% | -20.70% | 0.91 | -2.17% | 8.94% |
| US | 3y | .0x | 218 | 39.4% | +83.59% | 1.21 | +8.43% | 7.28% |
| US | 3y | .0x | 224 | 37.1% | -18.00% | 0.96 | -2.04% | 9.92% |
| US | 5y | .0x | 319 | 35.7% | +12.34% | 1.02 | +0.88% | 8.22% |
| US | 5y | .0x | 325 | 32.9% | -135.95% | 0.81 | -13.02% | 16.31% |

Every positive cell flips negative at 2x costs: the apparent edge is
smaller than plausible friction error. Treat 1x results as optimistic.

## Walk-forward (5y window, expanding folds, 252 train / 63 test)

| Mkt | Win | Trades | Win% | Trade-sum | Avg/trade | PF |
|---|---|---|---|---|---|---|
| IN | 5y | 273 | 44.7% | +59.02% | +0.22% | 1.13 |
| US | 5y | 336 | 38.7% | +1.96% | +0.01% | 1.0 |

Fold windows reset position state at fold start, so WF trades differ
slightly from the continuous run; parameters are never tuned on test
folds (there is no parameter fitting at all currently).

## Mandatory caveats

- **Fundamental score fixed at 70** in backtest (EDGAR PIT exists for
  US, not yet wired into the backtest loop; India has no free PIT
  source). Live signals use real fundamentals + veto, so live ≠ this.
- **News/sentiment fixed at neutral 50** — no historical archive
  (archiving starts Dec 2026). Live N/S scores are untested here.
- **Survivorship bias**: today's hand-picked large-cap core 20 tested
  backwards; EW universe B&H (+129% IN 5y, +107% US 5y) is flattered
  by picking known winners. Index B&H is the fairer benchmark — and
  the system trails it everywhere.
- **Regimes differ**: IN 2y was near-flat for Nifty (+6.5%) yet the
  system lost heavily; US windows were strong bull markets the system
  mostly sat out (10% notional, strict entry filters).
- Prices are Yahoo unadjusted-for-dividends closes; corporate-action
  handling is Yahoo's. No taxes, no market-impact beyond slippage.

## Bugs fixed during this run (25 Dec 2026)

1. **Range-blind cache**: `ohlcv()` cached by ticker only, so a 5y
   request silently returned cached 1y data. Cache filename is now
   range-aware (default 1y name unchanged for digest scans).
2. **Warmup ate the window**: backtest started signals at bar 200 of
   the fetched range, so a "2y" run only traded ~14 months. Added
   `signal_start` + extra fetch history; windows are now full-length.
   (This makes numbers worse/more honest, not better.)
3. Walk-forward folds rescanned all prior history (O(n²), minutes per
   ticker on 10y); folds now start scanning at the fold boundary.
