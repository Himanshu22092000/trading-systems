# Phase 4 promotion gate — FAIL (30 Dec 2026)

Runner: `phase4_gate.py`, module `core/phase4.py`,
raw output `docs/phase4_results.json`. Measurement only, no tuning.

## Method / coverage limits
- Purged walk-forward: train 504 / embargo 20 / test 126 bars,
  16 folds per market. No parameter fitting in any fold; OOS
  selection by entry date inside test windows only (train/embargo
  entries purged). Exits may cross fold boundaries.
- Core-20 per market, 10y fetch. Full Nifty-1000 / S&P-500 PIT
  backtest NOT run (fetch/compute + survivorship). Today's core
  constituents backwards = survivorship bias, returns inflated.
- Net full ADTV costs/slippage (config buckets, paper parity).
  Equity sim: risk sizing 1%/trade, 15% cap, max 10 positions,
  max 3 new/day, daily MTM. Benchmark: index buy-hold, same window.
- DSR at 40 historical trials.

## Results
| Market | OOS window | Taken/Gen | PF taken | Exp% | Equity% | Sharpe | MaxDD% | DSR40 | Index BH% | Index Sharpe |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| IN | 2019-02-12–2026-12-28 | 358/679 | 1.75 | 2.09 | +114.9 | 0.87 | 22.16 | 0.611 | +133.4 | 0.72 |
| US | 2019-01-31–2026-12-29 | 400/640 | 1.70 | 2.25 | +105.1 | 0.69 | 33.32 | 0.410 | +174.4 | 0.75 |

Fold PFs are unstable (IN 0.11–8.08, US 0.10–6.08); recent folds
include IN 2026 PF 0.19 and US 2025–26 PF 0.57/0.79. Long-window
PF > 1.4 is carried by 2020–21/2023, consistent with Phase 2/3
split-half decay. Avg exposure IN 72.4% / US 75.3% (cash drag is
part of why total return trails BH).

## Gate verdict per criterion
1. Beat benchmark risk-adjusted OOS net costs: **FAIL** — IN
   Sharpe 0.87 > 0.72 but total +114.9% < +133.4%; US worse on
   both (0.69 < 0.75, +105.1% < +174.4%).
2. Max DD <= 8%: **FAIL** — IN 22.16%, US 33.32%.
3. PF >= 1.4: **PASS** on this long core-20 window (IN 1.75,
   US 1.70 taken; generated 1.95/1.74). Survivorship-flattered.
4. Forward paper >= 20 closed/market, positive expectancy:
   **FAIL** — IN 0 closed real (6 open), US 0 closed real
   (8 open). Shadow closed (IN 1, US 43) never counted.
   Window runs to 20 closed/market or 6 weeks, review 13 Feb 2027.
5. Zero parity gaps: **FAIL** — 10 gaps (all programmatic
   cost/exit/cap checks pass; gaps are structural):
   news/sentiment/swarm live-only; red-flag/news thesis paper-only;
   fill timing quote vs T+1 open; paper snapshot exits vs intrabar;
   live clamps (sector/correlation/cooldown/daily-loss/DD-reset/
   turbulence/daily-risk) absent in backtest sim; earnings/circuit
   vetoes live-only; target/RR definition differs; fundamentals
   source differs; sizing-equity cap differs; IN paper DB missing
   Phase-2 fill columns (migration not yet applied).

## Bottom line
**Gate FAIL. NOT proven, NOT ready. Validation freeze remains.**
No tuning was done to chase the gate. Next honest step is forward
paper accumulation to 20 closed/market (review 13 Feb 2027) and
closing parity gaps as measurement work, not strategy changes.

## Parity closures 30 Dec 2026 (measurement only, gate still FAIL)
Closed: IN/US paper DB Phase-2 fill columns migrated; live
target/RR (resistance clamped 2-3R, gate on actuals, target stored
under trail_only); circuit veto in backtest gates; sizing-equity
cap parity in equity sim; live clamps in sim (gross 90%, daily risk
2%, daily-loss halt, DD halt/reset, cooldown, stoploss-guard,
correlation cap). Gap count 10 -> 7. Remaining: news/swarm live-only,
red-flag/news thesis paper-only, fill timing, snapshot vs intrabar
exits, sector cap (no PIT sector map) + turbulence gate, earnings-48h
veto (no PIT calendar), fundamentals source. Forward paper still
0 closed real/market; review 13 Feb 2027. No tuning, no profit claim.

## Gemini Phase A parity (30 Dec 2026, zero tuning)
Shared execution contract (pending next-open paper fills, daily-bar
OHLC exits stop-first gap-through), sector+turbulence clamps in sim,
Book A/B logging, US EDGAR live adapter, India schema-diff log,
earnings filing-date counterfactual, parity replay 0 diffs/40
tickers last 30 bars. Baseline rerun: IN taken 334 PF1.59 +61.8%
Sharpe0.76 DD15.21 DSR0.491; US taken 134 PF1.63 +26.0% Sharpe0.44
DD16.15 DSR0.180. Gate still FAIL. Finding: DD-halt permanent
lockout after 2022 in US sim (flat equity never resets) — strategy
change to fix, not done. Detail docs/PHASE_A_PARITY.md.

## DD-halt permanent lockout fixed (30 Dec 2026)
30-day cooling-off rebase in shared DrawdownHalt (paper+backtest);
see docs/PHASE_A_PARITY.md. US taken 134->331 (1 rebase), Sharpe
0.44->0.99, equity +26.0%->+105.5%, MaxDD 16.15%->17.51% (worse);
IN unchanged (0 rebases). Gate still FAIL, not proven, not ready.
