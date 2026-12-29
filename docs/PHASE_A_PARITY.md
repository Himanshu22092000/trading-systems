# Gemini Phase A parity fixes (30 Dec 2026) — zero strategy tuning

Gate still **FAIL**, not proven, not ready. Freeze lifted by user
30 Dec for loop/auto-approval; no profit claim until gate passes.

## Implemented
- **P0 shared execution contract** `core/execution.py`: signal close
  T -> fill open T+1 + ADTV slippage both engines. Paper queues
  signals (`pending_entries`, idempotent) and fills on first later
  daily bar's open, levels recomputed at fill
  (`trader_levels`, also used by trader + backtest). Exits once per
  daily bar on OHLC both engines (`evaluate_exit_bar`): stop-first,
  gap-through-stop = min(open, stop), trail from bar close.
  `run.py` supplies latest daily bars to paper exits/pending fills;
  snapshot fallback is a labelled degenerate bar.
- **P0 sector + turbulence clamps shared** `core/clamps.py`:
  `sector_cap_reason` used by paper `exposure_check` and backtest
  sim; sim now gets sector map (current cached .info, 20/20 both
  markets, **not PIT**) + historical turbulence blocked-date series
  (exact series form of live gate; sim universe = frames vs live
  top-30 liquid). IN 30 blocked days, US 27 in OOS window.
- **P1 Book A/B split** `core/books.py`: Book A = F/T 54/46 core
  quant + hard gates (backtest-reproducible); Book B = full live
  overlay (news/sentiment/debate/persona/swarm). Logged per signal
  (`book_a_*`, `overlay_delta`, `overlay_changed`, `fund_source`
  columns in paper.db) to measure overlay value forward.
- **P1 fundamentals**: US live EDGAR PIT adapter
  (`core/fundamentals_parity.py`) overrides Yahoo where EDGAR has
  values; Yahoo keeps sector/PE/earnings timestamp. India live vs
  lagged-annual schema/score diff logged to
  `data/fundamentals_schema_diff.jsonl` (gitignored).
- **P2 earnings counterfactual**: US backtest trades flagged
  `earnings_near_filing_cf` from cached EDGAR 10-Q/10-K filing
  dates (proxy for announcement, cache-only, no network).
  OOS: 32 near-filing trades PF 0.64 exp -1.35% vs 608 clear
  PF 1.81 exp +2.35% — veto direction supported, proxy-labelled.
  India: no source, all unknown.
- **Parity Replay** `core/parity_replay.py`,
  `docs/parity_replay_results.json`: last 30 daily bars, core-20
  both markets, hypothetical positions through backtest path vs
  paper `check_exits` (temp DB): **0 diffs / 40 tickers**.
  Entry-fill parity: pending fill == entry_fill(next_open, slip).

## Honest baseline rerun (frozen rules, purged WF, net costs)
Sector/turbulence clamps now in sim (plus prior live clamps):
- IN: taken 334/679, PF 1.59, exp +1.50%, equity +61.8%,
  Sharpe 0.76, vol 8.22%, MaxDD 15.21%, DSR40 0.491,
  exposure/time-in-market 51.6%, beta 0.241, Calmar 0.40.
  Index BH +133.4% Sharpe 0.72. DD/yr 4.95–10.0%.
- US: taken 134/640, PF 1.63, exp +1.82%, equity +26.0%,
  Sharpe 0.44, vol 6.99%, MaxDD 16.15%, DSR40 0.180,
  exposure 25.9%, beta 0.144, Calmar 0.177.
  Index BH +174.4% Sharpe 0.75. DD/yr 0–13.95%.
- Forward paper: 0 closed real/market. Gate FAIL (benchmark, DD,
  paper, parity gaps). PF criterion passes only.

## Blocked / findings (not tuned away)
- **DD-halt permanent lockout**: with live clamps in sim, US taken
  trades stop after 2022 (144 taken even without sector/turbulence;
  sector clamp 144->134, turbulence 0 effect on taken). Once DD
  halt triggers and positions close, equity is flat, DD never
  recovers to <=5% reset, so no entry ever again — same logic in
  paper. Fixing reset is a strategy change, not done here.
- Paper fill = next **scan's** bar: missed scan day fills later
  than T+1. Pre-30Dec paper positions filled at signal quote.
- Sector map current, not PIT; turbulence universe differs;
  earnings filing-date proxy; India fundamentals not PIT;
  news/swarm/red-flag thesis live/paper only (Book B, now logged).
- Survivorship bias core-20, full-universe PIT backtest not run.

Tests: all 21 test files pass incl. `tests/test_phase_a_parity.py`.
