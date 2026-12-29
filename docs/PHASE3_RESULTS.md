# Phase 3 RankIC ablation — results (29 Dec 2026)

Pre-registered in docs/PHASE3_PREREGISTRATION.md (committed e0337fe
BEFORE running). Raw output: docs/phase3_results.json.
Runner: phase3_ablation.py, module core/ablation.py.

## Coverage (actual, not claimed)
- IN: 999/1000 fetched 5y, panel 34,852 rows, 944 liquid tickers,
  48 non-overlapping 20-bar periods, 2023-01-13 to 2026-11-30.
- US: 503/503 fetched 5y, panel 24,240 rows, 500 tickers,
  49 periods, 2023-01-11 to 2026-11-13.
- Fundamental/combined/confidence: systematic sample 250 names/market
  (PIT fetch bottleneck), IN n=8,120 obs, US n=12,042 obs. Missing PIT
  dropped, never backfilled. IN fundamental = lagged-annual approx.
- Survivorship bias: today's constituents backwards; returns inflated.
  PF below is top-quintile period-portfolio PF net of full RT costs;
  in a rising survivorship-biased sample PF > 1 is NOT edge proof.

## RankIC pooled (half1 / half2), ICIR, NW-t, net PF
### India
| Signal | IC | H1 | H2 | ICIR | NWt | PF |
|---|---:|---:|---:|---:|---:|---:|
| fundamental | -0.0178 | -0.0249 | -0.0179 | -0.185 | -1.43 | 1.65 |
| technical | +0.0292 | +0.0575 | +0.0099 | 0.295 | 2.15 | 2.47 |
| momentum_20d | +0.0121 | +0.0399 | -0.0103 | 0.127 | 0.93 | 2.50 |
| momentum_60d | +0.0270 | +0.0449 | +0.0156 | 0.257 | 1.87 | 2.90 |
| momentum_120d | +0.0327 | +0.0596 | +0.0147 | 0.270 | 1.92 | 2.75 |
| reversal_20d | -0.0121 | -0.0399 | +0.0103 | -0.127 | -0.93 | 1.80 |
| neg_volatility_60d | +0.0102 | -0.0151 | +0.0235 | 0.074 | 0.53 | 1.68 |
| distance_52w_high | +0.0580 | +0.0703 | +0.0538 | 0.475 | 3.43 | 2.99 |
| combined_ft | -0.0007 | +0.0219 | -0.0244 | -0.008 | -0.06 | 1.57 |

### US
| Signal | IC | H1 | H2 | ICIR | NWt | PF |
|---|---:|---:|---:|---:|---:|---:|
| fundamental | -0.0056 | -0.0029 | -0.0122 | -0.061 | -0.42 | 1.26 |
| technical | -0.0224 | -0.0083 | -0.0430 | -0.148 | -1.21 | 1.38 |
| momentum_20d | -0.0076 | -0.0045 | -0.0156 | -0.047 | -0.37 | 1.61 |
| momentum_60d | -0.0194 | -0.0201 | -0.0320 | -0.107 | -0.81 | 1.58 |
| momentum_120d | -0.0076 | -0.0071 | -0.0137 | -0.039 | -0.33 | 1.60 |
| reversal_20d | +0.0076 | +0.0045 | +0.0156 | 0.047 | 0.37 | 1.95 |
| neg_volatility_60d | -0.0557 | -0.0389 | -0.0706 | -0.231 | -1.64 | 0.93 |
| distance_52w_high | -0.0174 | +0.0017 | -0.0409 | -0.082 | -0.70 | 1.18 |
| combined_ft | -0.0176 | -0.0128 | -0.0296 | -0.172 | -1.35 | 1.25 |

## Hypothesis verdicts
- H1 fundamental positive: REJECTED both markets (negative, small).
- H2 technical non-positive: REJECTED in India (+0.029, NWt 2.15),
  supported in US (-0.022, both halves negative). Prior negative-IC
  finding was core-20/sample dependent; full liquid India technical
  pillar is positive but decaying (H1 0.058 -> H2 0.010).
- H3 momentum 60 > 20: supported IN (0.027 vs 0.012, 120d best),
  US all momentum negative.
- H4 reversal >= momentum20 IN: REJECTED.
- H5 low-vol / dist52 non-positive: REJECTED in India (dist52 is the
  strongest IN signal, +0.058 both halves); supported in US
  (neg-vol -0.056 both halves, dist52 negative pooled).
- H6 combined <= fundamental: IN combined > fundamental, US combined
  < fundamental. Confidence 75-85 underperformed 65-74 pooled in
  BOTH markets: IN avg net +0.95% vs +1.37% (both halves worse),
  US +0.15% vs +0.41% (half2 worse, half1 better). Below-65 US
  actually best (+1.29%) — confidence ordering is broken in US.

DSR (~40 trials): combined IN 0.178, US 0.060; fundamental IN 0.196,
US 0.064. Nowhere near proven. Split-half decay everywhere in IN.

## Changes implemented (evidence-backed only)
1. Confidence cap 85 -> 74 (config.RISK.confidence_cap; live engine +
   backtest hist_confidence parity). Flattening the demonstrably
   worse top bucket; no reweighting, no new parameter search.
2. News/sentiment: already logged per-signal (n_score/s_score in
   paper.db) for forward RankIC; 35% combined weight NOT assumed
   alpha. No change until forward sample exists.

## Candidates logged, NOT implemented (market-conflicting evidence)
- India distance_52w_high re-add (strong IN, negative US): market-
  specific factor would be a new tweak on survivorship-biased data.
- US technical downweight / low-vol penalty removal (US negative,
  IN positive): same objection, plus arbitrary new weight.
- Fundamental pillar: negative both markets but |IC| < 0.02
  pre-registered threshold; IN approx-PIT quality is a confound.
  Pruning it would also remove the red-flag veto safety function.

## Bottom line
No pillar passes RankIC > 0.03 + ICIR > 0.35 in both markets.
System is NOT proven, NOT ready for Phase 4 promotion gates.
Phase 4 not started.
