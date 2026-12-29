# Phase 3 pre-registration (written BEFORE running ablation, 29 Dec 2026)

Max 6 hypotheses. No others will be tested for promotion in Phase 3.
Cumulative trial count for DSR: ~40 (35 prior variants + Phase 2 exit
variants + these). Survivorship bias: today's Nifty 1000 / S&P 500
constituents tested backwards; absolute returns inflated. If a factor
is negative/zero IC even with survivorship help, it is genuinely broken.

Method fixed in advance:
- Universe: liquid names only (IN ADTV >= Rs5cr, price >= Rs20;
  US ADTV >= $5M, price >= $5, measured at each rebalance date).
  Full universe fetched 5y where feasible; report actual N fetched.
- Rebalance every 20 bars, forward return = next 20 bars (non-
  overlapping). Warmup 260 bars. Purged walk-forward: first half /
  second half split-half + embargo 20 bars between halves.
- RankIC per period, ICIR = mean/std, Newey-West t (lag 1) reported.
- Net PF: top-quintile equal-weight, 20-bar hold, minus full RT cost
  (ADTV-bucketed slippage + fees + US FX) per rebalance.
- Fundamental score: PIT only (US EDGAR filing-date fenced; IN
  lagged-annual 60d). Where PIT unavailable for a name/date, that
  observation is dropped, never backfilled with today's snapshot.
- News/sentiment: no historical archive -> NOT ablated, weight not
  assumed alpha; forward logging only (already in signal ledger).

H1. Fundamental score alone has positive OOS RankIC (>0) both markets.
H2. Technical analyst score (0.6 technical + 0.4 factor) has
    non-positive OOS RankIC (diagnose, do not assume).
H3. Momentum 60d is the only momentum horizon with positive IC;
    20d momentum IC <= 60d IC (overextension/mean-reversion check).
H4. Reversal 20d (-20d return) IC >= momentum 20d IC in India.
H5. Low volatility (-volatility_60d) and distance-from-52w-high
    have non-positive IC as currently signed in factor_score.
H6. Combined F+T score (renormalised 54/46, as backtest) IC does
    not exceed fundamental-alone IC; confidence 75-85 bucket does
    not outperform 65-74 on forward 20d net return.

Decision rule fixed in advance: prune/invert/reweight a pillar ONLY
if IC sign is consistent in both split halves AND |IC| >= 0.02 in
the pooled OOS periods. Otherwise: no change, log candidate.
Confidence recalibration only if bucket difference is consistent
in both halves. No parameter sweep beyond these hypotheses.
