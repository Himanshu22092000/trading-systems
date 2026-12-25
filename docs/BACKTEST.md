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

---

# v2 diagnosis + fixes — 25 Dec 2026 (user: "if there any issue find kindly fix it")

## Why v1 had no edge (evidence, core 20, 5y)
1. **Backtest never tested the live system.** F fixed 70 + N=S=50 made
   confidence = 42 + 0.30×T, so the ≥72 entry bar required technical
   score exactly 100. All 592 trades in the 5y matrix had confidence
   exactly 72 — every entry was a maxed-out breakout. Live T is a
   0.6 indicator / 0.4 factor blend; backtest used raw indicator score.
2. **Signals have weak/negative predictive power.** Cross-sectional
   RankIC (20d forward, sampled every 10 bars, 5y): technical score
   IN −0.020 / US −0.035; factor score IN +0.004 / US −0.027;
   momentum-60 IN −0.002 / US −0.029; distance-from-52w-high
   US −0.066 (buying near highs predicted *worse* returns — the
   breakout-zone filter was actively harmful).
3. **Exit payoff too thin.** 76–77% of exits were stops (incl. trailing),
   avg win IN +4.9% / US +5.5% vs avg loss −3.1% / −3.0%, win rate
   36–40% → expectancy ≈ 0 before friction error.
4. **Equity curve was fiction-adjacent**: 10% notional sequential
   approximation, no concurrency cap, no cash-drag/exposure reporting.
5. **Costs**: IN 0.42% RT (STT both sides + fees + 0.15%/side slippage)
   is plausible-conservative for Groww delivery. US 0.35% RT excludes
   INDmoney FX spread (~0.3%/order observed Dec 2026); with FX the US
   round trip is ~0.9% — the 2x-cost column is the honest US proxy.

## Fixes (genuine issues, not curve-fitting)
- Scoring parity: T = live 0.6/0.4 blend; F = SEC EDGAR point-in-time
  (filing-date fenced, incl. YoY revenue growth) for US; India F =
  labelled neutral proxy 60 (no free PIT source; today's .info never
  used in history). N/S unavailable → weights renormalise 54F/46T.
- BUY bar aligned live+backtest at confidence ≥65 (High band);
  anti-extension veto live+backtest (price > EMA20×1.08 = chasing);
  breakout-zone filter removed (negative RankIC evidence).
- Trailing stop 2ATR → 3ATR (variant table below; paper book now
  trails identically). Initial stop/target unchanged (2ATR / 2–3R).
- Proper portfolio equity: concurrent 10% positions, max 9 (90% gross
  cap), daily MTM, exposure % + skipped-by-cap reported.
- Vectorised indicators (5y matrix: minutes → seconds); legacy mode
  (`--legacy`) reproduces v1 numbers exactly for comparison.

## Variant evidence (5y, split-half PF; defaults chosen for robustness,
## not max return — H2 = last 2.5y)
| Variant | IN PF / eq / H1 / H2 | US PF / eq / H1 / H2 |
|---|---|---|
| v2 conf65 | 1.21 / +20.4% / 1.58 / 0.73 | 1.14 / +12.8% / 1.46 / 0.93 |
| conf70 | 1.21 / +15.2% / 1.61 / 0.70 | 1.17 / +17.0% / 1.53 / 0.93 |
| breakout zone (v1 filter) | 1.09 / +1.1% / 1.42 / 0.70 | 1.17 / +13.2% / 1.44 / 0.97 |
| trail 3ATR | 1.26 / +18.4% / 1.73 / 0.69 | 1.22 / +21.3% / 1.56 / 0.97 |
| conf65+ext8+trail3 (adopted) | 1.24 / +13.5% / 1.69 / 0.70 | 1.18 / +21.0% / 1.45 / 1.01 |
| no regime filter | 1.14 / +17.9% / 1.43 / 0.77 | 1.13 / +17.7% / 1.36 / 0.96 |

**Warning: H2 PF < 1 in both markets for nearly every variant** — the
edge, such as it was, decayed in the last 2.5 years. Recent windows
(IN 2y PF 0.65) are hostile. This is not a proven system.

## v2 results (core 20; equity = concurrent-position curve)
| Mkt | Win | Trades | Win% | PF | Equity | Sharpe | MaxDD | Exposure | Index B&H |
|---|---|---|---|---|---|---|---|---|---|
| IN | 2y | 206 | 30.6% | 0.65 | −11.9% | −0.75 | 12.9% | 51% | +6.5% |
| IN | 3y | 361 | 36.3% | 1.01 | +1.0% | 0.08 | 22.1% | 56% | +17.9% |
| IN | 5y | 652 | 39.9% | 1.24 | +13.5% | 0.33 | 22.0% | 55% | +48.7% |
| US | 2y | 176 | 33.5% | 1.02 | −0.8% | −0.02 | 8.3% | 46% | +23.0% |
| US | 3y | 312 | 38.5% | 1.19 | +11.9% | 0.50 | 8.3% | 53% | +55.6% |
| US | 5y | 448 | 36.4% | 1.18 | +21.0% | 0.49 | 9.0% | 49% | +55.1% |

2x costs: IN 5y equity −6.8% (PF 1.02), US 5y −0.3% (PF 1.00);
2y cells deeply negative. Walk-forward 5y (fold-reset): IN PF 1.24,
US PF 1.19. Before/after 5y: IN equity +2.4%→+13.5%, PF 1.05→1.24;
US +0.9%→+21.0%, PF 1.02→1.18 (equity definitions also changed —
concurrent vs sequential — so trade PF is the cleaner comparison).

## Honest verdict
Better, still not good. v2 trails buy-hold on return in every window
(partly mechanical: ~50% average exposure in bull markets), with
lower US drawdown (9% vs index) but worse India drawdown (22%).
Risk-adjusted: US Sharpe ~0.5 over 5y is respectable for a swing
system; India recent performance is poor. Remaining limits: India F
proxy, no historical news/sentiment, survivorship bias, RankIC of
the technical pillar is negative — the 2-week paper test + Saturday
reflection must decide whether the live F/N/S pillars rescue it.
Paper only. No parameter was tuned on the full sample and claimed
as edge; adopted defaults are documented above with split-half data.

---

# Thorough timeframe matrix — 25 Dec 2026 (1y / 2-5y / 5-10y)

User request: backtest 1y, 2-5y, 5-10y. Windows 1/2/3/5/7/10y ending
24 Dec 2026, core 20/market (500-name backtest infeasible: US EDGAR PIT
per scan point; survivorship would be worse). Current v2 system, no
parameter tuning for this run. Swarm quorum is NOT in the backtest path
(live scan only) — backtest = engine + gates, so live BUYs are a subset.
Fetch extended beyond Yahoo's 10y daily cap via period1/period2
(range=max silently returns monthly bars — bug avoided); 12y fetched so
warmup precedes the 10y window. Coverage: IN 20/20 fetched, 19/20 full
warmup at 10y (HAL listed Apr 2018, joins late); US 20/20 everywhere.

| Mkt | Win | Trades | Win% | PF | Equity | CAGR | Sharpe | MaxDD | Exposure | Index B&H | EW B&H | 2x-cost Equity/PF |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IN | 1y | 97 | 28.9 | 0.63 | -7.1% | -6.9% | -0.91 | 9.8% | 44% | -3.3% | -3.7% | -10.7% / 0.54 |
| IN | 2y | 206 | 30.6 | 0.65 | -11.9% | -5.9% | -0.75 | 12.9% | 52% | +6.5% | +5.2% | -20.2% / 0.52 |
| IN | 3y | 361 | 36.3 | 1.01 | +1.0% | +0.3% | 0.08 | 22.1% | 56% | +17.9% | +25.8% | -12.9% / 0.84 |
| IN | 5y | 652 | 39.9 | 1.24 | +13.5% | +2.5% | 0.33 | 22.0% | 55% | +48.7% | +128.7% | -6.8% / 1.02 |
| IN | 7y | 972 | 40.8 | 1.40 | +69.5% | +7.6% | 0.82 | 22.0% | 57% | +107.0% | +300.7% | +17.1% / 1.15 |
| IN | 10y | 1343 | 39.8 | 1.31 | +87.0% | +6.2% | 0.70 | 22.0% | 58% | +219.7% | +673.1% | +20.5% / 1.10 |
| US | 1y | 83 | 37.3 | 1.09 | +2.0% | +2.0% | 0.32 | 5.2% | 43% | +7.2% | +12.2% | -4.0% / 0.84 |
| US | 2y | 176 | 33.5 | 1.02 | -0.8% | -0.4% | -0.02 | 8.3% | 46% | +23.0% | +22.8% | -10.4% / 0.83 |
| US | 3y | 312 | 38.5 | 1.19 | +11.9% | +3.7% | 0.50 | 8.3% | 53% | +55.6% | +71.5% | -1.6% / 1.02 |
| US | 5y | 448 | 36.4 | 1.18 | +21.0% | +3.8% | 0.49 | 9.0% | 49% | +55.1% | +106.9% | -0.3% / 1.00 |
| US | 7y | 655 | 37.1 | 1.27 | +42.4% | +5.0% | 0.58 | 17.9% | 52% | +130.5% | +310.3% | +7.5% / 1.08 |
| US | 10y | 956 | 38.5 | 1.31 | +71.8% | +5.4% | 0.65 | 17.9% | 53% | +227.5% | +678.6% | +22.8% / 1.14 |

Walk-forward 10y (fold-reset): IN 1593 trades PF 1.20 win 41.9%;
US 1130 trades PF 1.27 win 42.2%.
Split-half 10y PF: IN first5y 1.38 -> last5y 1.21; US 1.46 -> 1.19.
Per-year PF (10y run): IN strong 2017/2020/2023 (1.64/2.12/2.06),
weak 2018/2019/2025/2026 (0.68/0.82/0.71/0.61); US strong
2017/2019/2020/2023 (2.10/1.76/1.86/2.23), weak 2018/2022
(0.79/0.57, both index-down years), 2026 0.92.

Reading: longer windows look better because they include the strong
2017-2024 trend regimes; the edge is decaying (split-half PF down both
markets, IN last 2y PF 0.65, US 1-2y ~breakeven at 1x, negative at 2x).
System trails index buy-hold on return in EVERY window (partly ~50%
exposure), with lower drawdown than a fully-invested book in US, worse
in IN. Survivorship bias grows with window length (today's core 20;
EW B&H +673%/+679% at 10y shows how flattered the universe is), IN
fundamentals are a labelled proxy, news/sentiment absent in history,
swarm quorum untested historically. Paper only.

---

# Fix round — 25 Dec 2026 (v3 defaults)

User: "can you fix if something can be fix". Method: diagnose first,
then one-variable hypotheses (1/2/5/10y both markets, 1x; candidates
also 3/7y, 2x costs, split-half, walk-forward). Accept only if recent
windows improve without destroying long windows and 2x survival
improves. Every hypothesis logged in `state/hypotheses.jsonl`.

## Diagnosis (adjusted-close baseline, 10y, core 20)

- Exits: stop 63-64%, target 34-35%, time 1-3%. Hold mean ~16-17 bars,
  median 13. Avg win IN +8.1% / US +7.4%, avg loss -4.1% / -3.6%,
  win ~40%. Cost drag ~0.42%/trade IN, ~0.35% US (gross avg +1.24% /
  +1.09% vs net +0.82% / +0.74%) — costs eat ~1/3 of gross edge.
- Per-year PF: IN 2025 0.65, 2026 0.67 (2023 2.10, 2024 1.44);
  US 2025 1.13, 2026 0.98 (2022 0.59). Decay is recent-regime, not
  uniform.
- RankIC (20d fwd): technical/factor pillars negative in EVERY period
  both markets (t_score IN -0.043/-0.011/-0.023, US -0.025/-0.020/
  -0.053 for 2016-21/2022-26/last2y). distance-52w-high worst
  (US -0.048/-0.052/-0.059). US fundamental pillar the only positive
  one (+0.059/+0.031/+0.041); India lagged-annual F negative
  (-0.018/-0.037) where measurable. Confidence buckets confirm:
  IN conf 65-70 PF 1.39 > 70-75 PF 1.28.
- Sectors: Healthcare negative both markets (IN PF 0.86, US 0.75 —
  CIPLA/LUPIN/MRK); IN Communication/Energy strongest, US
  Consumer Defensive/Communication strongest. Not acted on (sector
  exclusion on the same sample = curve-fit).
- Parity gaps found (backtest was NOT testing the live system):
  live stop = wider of swing support/2ATR (backtest used flat 2ATR);
  live scans daily (backtest scanned every 5th bar, arbitrary phase);
  swarm quorum live-only; India F fixed proxy 60; prices unadjusted
  for dividends (total return understated, high-yield names worst).

## Non-parameter fixes (adopted)

1. Dividend-adjusted OHLC everywhere (Yahoo adjclose ratio; latest
   bar ratio 1.0 so live prices unchanged). Baseline PF barely moved
   (IN 5y 1.24) but equity/DD became honest (IN 5y +21.5% vs +13.5%).
2. India lagged-annual fundamentals: Yahoo annual statements, usable
   only 60d after period-end, labelled `lagged_annual_approx` (values
   may be restated; ~5y coverage, proxy fallback before). Alone:
   IN PF 1y 0.70->0.87, 2y 0.65->0.75, 5y 1.24->1.27, DD 24.4->17.5.
3. Swarm wired into backtest (`swarm=True`): analyst/persona/debate
   votes on PIT data, news/sentiment abstain (no archive). US: PF up
   long windows (10y 1.34->1.38 alone; 1.71->1.70 on v3) but 1y down.
   IN: persona quorum impossible before ~2021 (no fund data), so 7/10y
   exposure collapses — data artifact, not a swarm verdict. Kept
   optional, NOT default; live swarm stays downgrade-only.
4. Empty-trade metrics bug fixed (swarm IN = 0 trades crashed).

## Hypotheses: accepted

- trail 3->4ATR: PF/equity/DD improve most windows both markets
  (US 5y PF 1.22->1.35, IN 10y equity +89->+134); 2ATR worse, 5ATR
  mixed = plateau, not a spike. Paper trail updated to match.
- Live-support stop as backtest default (parity): PF 10y IN
  1.34->1.54, US 1.34->1.59 alone; fewer, larger trades.
- Daily scan (scan_step 5->1, parity): on v3 stack IN 2y PF
  0.70->0.76, US 1y 1.11->1.26, equity up both, DD up US long.
- Drop distance-52w-high factor term (negative RankIC everywhere):
  small consistent PF/equity gain both markets on v3 stack.

## Hypotheses: rejected (evidence in hypotheses.jsonl)

conf70 (IN worse), conf60 (recent IN worse, more cost drag), trail2,
trail5, trail-activate-1R, hold30/90, target cap 2/4 (neutral),
ext5/ext12/no-extension (market conflict), no-regime (DD 27%),
regime200, no-EMA50-requirement (US up / IN down), factor
no-momentum / indicator-only / factor-only (no consistent gain),
position 15%/7.5%, risk sizing + live clamps as backtest default
(equity down both — live PM sizing is more conservative than the
backtest's fixed 10%, noted not hidden), sector cap 25% / max-new-3
(neutral alone), drawdown halt 15% (permanent halt destroys long
windows; live halt needs a reset rule — flagged, not changed here),
swarm as default (above).

## Before / after (core 20, windows ending 24 Dec 2026)

Before = timeframe matrix above (unadjusted, v2). After = v3 defaults
re-run through the same harness (reproduces candidate L exactly).

| Mkt | Win | PF before->after | Equity before->after | Sharpe after | MaxDD after | Exposure after | Index B&H | Exp-adj index* | 2x PF/Equity after |
|---|---|---|---|---|---|---|---|---|---|
| IN | 1y | 0.63->0.66 | -7.1%->-4.4% | -0.46 | 10.7% | 59% | -3.3% | -1.9% | 0.56 / -7.5% |
| IN | 2y | 0.65->0.77 | -11.9%->-4.6% | -0.23 | 10.1% | 62% | +6.5% | +4.0% | 0.65 / -9.9% |
| IN | 3y | 1.01->1.07 | +1.0%->-1.4% | -0.00 | 20.6% | 65% | +17.9% | +11.2% | 0.89 / -10.8% |
| IN | 5y | 1.24->1.33 | +13.5%->+28.9% | 0.57 | 20.6% | 65% | +48.7% | +29.5% | 1.15 / +14.1% |
| IN | 7y | 1.40->1.64 | +69.5%->+96.4% | 0.95 | 20.6% | 67% | +107.0% | +62.6% | 1.43 / +73.3% |
| IN | 10y | 1.31->1.61 | +87.0%->+164.5% | 0.97 | 20.6% | 68% | +219.7% | +119.6% | 1.41 / +114.4% |
| US | 1y | 1.09->1.26 | +2.0%->+6.6% | 0.77 | 5.7% | 62% | +7.2% | +4.4% | 1.13 / +1.5% |
| US | 2y | 1.02->1.37 | -0.8%->+17.2% | 0.94 | 6.4% | 63% | +23.0% | +13.9% | 1.23 / +8.9% |
| US | 3y | 1.19->1.77 | +11.9%->+52.9% | 1.46 | 9.1% | 68% | +55.6% | +34.8% | 1.63 / +35.5% |
| US | 5y | 1.18->1.53 | +21.0%->+51.7% | 0.82 | 19.1% | 63% | +55.1% | +32.0% | 1.38 / +38.9% |
| US | 7y | 1.27->1.63 | +42.4%->+104.4% | 0.91 | 25.0% | 66% | +130.5% | +73.4% | 1.48 / +81.1% |
| US | 10y | 1.31->1.71 | +71.8%->+180.5% | 0.99 | 25.0% | 66% | +227.5% | +119.3% | 1.54 / +133.1% |

*Exposure-adjusted index = (1+index return)^exposure - 1: what a
passive book at the same average exposure would have made. v3 beats
it in every window except IN 1-3y; it still trails full buy-hold
everywhere (68%/66% exposure in bull markets is mechanical).

Walk-forward 10y PF: IN 1.21->1.52, US 1.33->1.51 (adjusted-close
baseline -> v3). Split-half PF still decays: IN 1.82->1.34,
US 1.85->1.59 — better level, same decay shape.

## Honest verdict after fixes

Materially better, still not proven. US now profitable in every
window at 1x and 2x costs; India recent 1-2y still losing (PF
0.66/0.77) though losses halved, and IN 3y equity slightly negative.
MaxDD IN 20.6% (was 22%), US long-window DD rose to 25% (wider
stops/trail + daily scan = more exposure). Still trails buy-hold in
every window; beats exposure-matched index except IN 1-3y.
Multiple-testing warning: ~35 variants were tried on the same sample;
accepted changes are parity fixes or plateau/consistent effects, but
some of the improvement is surely sample luck. Survivorship bias,
India fundamentals approximation, no historical news/sentiment, and
negative technical RankIC remain. Paper only; the 28 Dec-8 Jan paper
test + Saturday reflection decide. No live orders.
# v3 upgrade — 25 Dec 2026 (audit fixes + uncapped trailing exit)

## Code & data-integrity fixes (before strategy change)
- **SEC EDGAR PIT XBRL (`core/data.py`)**: cross-tag `_pit_latest()`
  fixes stale tag migrations (`MA` NetIncomeLoss stopped 2013 vs
  ProfitLoss 2025; `UNH`/`PG` StockholdersEquity vs
  `...IncludingPortionAttributableToNoncontrollingInterest`); financial
  debt tags replace total `Liabilities` in `debtToEquity`;
  `_same_period(..., 60d)` stops mixing fiscal years; full-year duration
  (`>=300d`) preferred; restatements win.
- **Bank exemption (`core/indicators.py`)**: `debt_equity_above_2` and
  `negative_fcf` skipped for financial/bank sectors (`JPM`: F 65→85).
  Negative equity now flags `negative_equity` instead of earning +10.
- **Gap-down realism (`core/backtest.py`, `core/portfolio.py`)**: stop
  fills at `min(open/price, stop)` (catches real -10% to -14% gaps).
  `volume_z` NaN parity fixed in backtest (`std==0 -> 0.0`).
- **Personas (`core/personas.py`)**: Graham requires `0 < pe < 15`
  (loss-makers penalized); `debtToEquity == 0.0` no longer treated as 999.
- **Evaluation (`core/evaluation.py`, `run.py`)**: fixed `deflated_sharpe`
  scaling (`1/sqrt(n_obs-1)` per Bailey & Lopez de Prado 2014); fixed
  `run.py evaluate` to pass daily equity Sharpe + skew/kurtosis + 20d
  cross-sectional RankIC.
- **Wired gates**: `is_circuit_hit`, `is_earnings_within_48h` (with Yahoo
  `earningsTimestamp*` kept), `turbulence_gate`, `correlation_check`,
  `cooldown_check`, `stoploss_guard`, FinGPT `news_classifier` + daily
  headline archive, word-boundary keyword matching, `SignalRecord`
  provenance in `core/paper.py`, NOFX exits-before-entries priority,
  split-half H2 check in `reflection.evidence_gate`, dashboard heartbeat
  & provenance columns.

## v3 exit change: uncapped trailing stop (3.5×ATR, 120d max hold)
Capped 2–3R targets cut off the right tail of the best signals and
inverted confidence calibration. Replacing the cap with `target_cap_r=None`,
`trail_atr=3.5`, `hold_days=120` (live paper matched via `trail_only`)
improved both markets across 3–7y, H1/H2, 2x costs, walk-forward, and
top-3-winner removal, and flipped calibration monotonic.

| Mkt | Win | Trades | Win% | PF | Equity | CAGR | Sharpe | MaxDD | Exp% | 2x-Cost Eq / PF | DSR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| IN | 1y | 78 | 24.4 | 0.40 | -11.9% | -11.5% | -1.45 | 13.3% | 48.6% | -13.6% / 0.31 | 0.001 |
| IN | 2y | 156 | 26.9 | 0.56 | -16.8% | -8.5% | -1.03 | 18.0% | 57.6% | -20.4% / 0.48 | 0.001 |
| IN | 3y | 249 | 33.7 | 1.01 | -7.4% | -2.4% | -0.22 | 26.0% | 62.7% | -11.8% / 0.88 | 0.020 |
| IN | 4y | 330 | 38.2 | 1.45 | +13.2% | +3.0% | 0.38 | 26.0% | 62.9% | +5.2% / 1.26 | 0.184 |
| IN | 5y | 419 | 38.7 | 1.39 | +21.9% | +3.9% | 0.46 | 26.0% | 62.0% | +14.4% / 1.21 | 0.266 |
| IN | 7y | 604 | 39.6 | 1.74 | +72.0% | +7.8% | 0.76 | 26.0% | 64.2% | +53.4% / 1.51 | 0.646 |
| US | 1y | 81 | 32.1 | 0.92 | -3.8% | -3.6% | -0.34 | 6.7% | 68.1% | -5.4% / 0.86 | 0.022 |
| US | 2y | 162 | 30.2 | 1.08 | +2.2% | +1.1% | 0.16 | 8.4% | 67.0% | -2.7% / 1.02 | 0.075 |
| US | 3y | 244 | 36.9 | 1.57 | +40.8% | +11.6% | 1.08 | 8.5% | 72.3% | +26.4% / 1.41 | 0.598 |
| US | 4y | 298 | 37.2 | 1.88 | +73.2% | +14.2% | 1.24 | 8.5% | 71.4% | +64.5% / 1.71 | 0.808 |
| US | 5y | 359 | 36.2 | 1.55 | +49.7% | +8.1% | 0.76 | 15.6% | 65.0% | +35.6% / 1.39 | 0.529 |
| US | 7y | 521 | 37.0 | 1.75 | +113.8% | +11.1% | 0.95 | 18.1% | 67.3% | +86.5% / 1.55 | 0.810 |

5y walk-forward (fold-reset): IN 564 trades PF 1.34 (avg +0.76%);
US 529 trades PF 1.30 (avg +0.79%).
5y bootstrap CI95: IN [+0.14%, +1.87%] (p>0 = 0.990);
US [+0.33%, +3.03%] (p>0 = 0.995).
5y calibration (now monotonic): IN 60-69 +0.90% < 70-79 +1.19%;
US 60-69 +0.96% / 70-79 +0.95% < 80-89 +2.19%.
10y w/o top 3 winners: IN PF 1.11→1.33 (+18.4%→+34.4%);
US PF 1.14→1.59 (+22.9%→+79.1%).

Rejected (failed cross-market robustness / WF smoothness): EMA200 regime,
stock EMA200, mom120>0, dip RSI<=50, RSI<=65 cap, trail_activate_r=1.0,
breakeven@1.5R, live ATR trail, 2.5ATR stop, breadth 50%/60%, turbulence
backtest gate, index EMA50 slope, inverse-vol sizing, slot sort by conf,
6×15% concentration. Paper-only until live forward results confirm edge.

---

# Merge reconciliation — 25 Dec 2026 late night (PR#1 + local v3)

User merged PR#1 (arjit-helloprint/v3-audit-fixes, 47edda8) on GitHub
while local commit 0fcef84 (dividend-adjusted bars, India lagged-annual
PIT, 4ATR trail, daily scan + live-support stop parity, dist52 drop,
swarm-in-backtest) was unpushed. Both branched from the timeframe
backtest. Merged preserving both: PR audit fixes (EDGAR cross-tag PIT,
bank exemption/negative-equity, personas, gap-down fills, DSR fix,
wired circuit/earnings/turbulence/correlation/cooldown/stoploss-guard/
news-classifier gates, provenance, exits-before-entries, evaluate CLI)
+ uncapped trailing exit, AND local data/parity fixes above.

Trail-width conflict resolved by merged-system 5y core-20 backtest
(uncapped, 120d, daily scan, live-support stop):
IN trail3.5 PF 1.44 eq +22.6% vs trail4.0 PF 1.51 eq +28.7%
(2x costs PF 1.26 vs 1.33); US 3.5 PF 1.56 eq +24.0% vs 4.0 PF 1.60
eq +41.8% (2x PF 1.43 vs 1.48). Capped-3R/60d trail4 was worse both
markets (PF 1.29/1.30), confirming PR uncapped exit. Adopted:
uncapped + 4.0ATR trail + 120d hold everywhere (backtest default,
paper TRAIL_ATR, strategy_config v3). Still trails buy-hold; paper only.
