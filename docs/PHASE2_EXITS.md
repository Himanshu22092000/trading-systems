# Gemini gaps + Phase 2 exits (29 Dec 2026) — paper only, NOT proven

## Step A: Gemini gaps
- Fill parity: backtest signal close T -> fill open T+1 + ADTV slippage.
  Paper fills at signal quote (fresh Yahoo 1m, NSE ~15m delayed flagged,
  or labelled daily close) + same ADTV slippage; each position records
  fill_time/fill_source/quote_time/delayed_flag/adtv/slippage.
- ADTV slippage buckets (per side, config.py): IN >=Rs100cr 0.10%,
  >=25cr 0.15%, >=10cr 0.20%, >=5cr/unknown 0.30% (RT 0.32-0.72%).
  US >=$100M 0.05%, >=25M 0.10%, >=5M/unknown 0.15% (RT incl FX 0.75-0.95%).
  Unknown/corrupt ADTV = most conservative bucket.
- Validation freeze: hourly + Saturday self-improvement crons are
  read-only for trading strategy/weights/thresholds until Phase 4/user
  unfreezes. Candidates logged only.
- Paper window extended: 28 Dec 2026 until 20 closed/market OR 6 weeks,
  whichever later; hard review 13 Feb 2027 (state/goal.yaml).
- Idempotency: UNIQUE index idx_signals_idem; duplicate idem keys = 0;
  confidence>85/NULL = 0 (588 signals at proof time).
- Shadow notional proof: IN shadow open Rs1,88,88,240 / 173 positions and
  US $122,338 / 107 are PRE-Phase-1 legacy over-cap books closing
  naturally; no new shadow entry can breach caps (Phase 1 clamps +
  rejection log). Real books: IN Rs8,94,881/6, US $8,845/8.
- Risk gates: regime/daily-loss/drawdown-reset blocking tests in
  tests/test_phase1.py; config-load proof in tests/test_phase2.py
  (EXIT variant/ADTV buckets change paper fills).

## Step B: exit A/B (core 20, 5y window to 29 Dec 2026, net ADTV costs)
Stop-before-target same bar in both engines. Same entry rules; trade
counts differ because exit timing frees the per-ticker slot.
Benchmarks: Nifty BH +46.8%, S&P BH +55.0% (equal-weight core +140/+122%,
survivorship-flattered). DSR at 40 trials. Split-half PF = first/second
half of trades by entry date.

| Market | Variant | Trades | PF | Exp% | Equity% | Sharpe | MaxDD% | DSR40 | Split PF |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| IN | trail_only (ts20+EMA50 thesis) | 667 | 1.42 | 0.70 | 28.3 | 0.56 | 17.9 | 0.18 | 2.15/0.74 |
| IN | full_target 2.5R | 777 | 1.31 | 0.53 | 15.7 | 0.35 | 19.8 | 0.08 | 1.79/0.84 |
| IN | partial 50%@1.75R+BE+2.5ATR | 751 | 1.30 | 0.51 | 21.8 | 0.46 | 13.7 | 0.13 | 1.74/0.89 |
| IN | trail ts15 / ts30 | 718/644 | 1.37/1.44 | 0.59/0.73 | 21.6/29.7 | 0.46/0.58 | 19.3/18.7 | 0.13/0.19 | - |
| IN | trail no-EMA50-thesis | 477 | 1.40 | 0.94 | 29.3 | 0.55 | 23.4 | 0.17 | 2.32/0.65 |
| US | trail_only (ts20+EMA50 thesis) | 728 | 1.09 | 0.19 | 4.6 | 0.13 | 21.4 | 0.03 | 1.28/0.90 |
| US | full_target 2.5R | 846 | 0.91 | -0.20 | -17.0 | -0.27 | 22.2 | 0.00 | 0.97/0.86 |
| US | partial 50%@1.75R+BE+2.5ATR | 812 | 0.90 | -0.22 | -24.9 | -0.40 | 29.0 | 0.00 | 0.97/0.83 |
| US | trail ts15 / ts30 | 784/692 | 1.02/1.10 | 0.05/0.23 | -1.2/12.9 | 0.04/0.25 | 22.7/21.8 | 0.02/0.05 | - |
| US | trail no-EMA50-thesis | 470 | 1.45 | 1.26 | 37.7 | 0.55 | 27.0 | 0.17 | 1.37/1.55 |

Chosen default by evidence: trail_only, time-stop 30 bars (<0.5R),
EMA50 single-close thesis OFF (destroyed expectancy both markets;
code retained opt-in), fundamental red-flag + severe-news thesis ON
(paper; no PIT news archive in backtest = known parity gap).
Default-config rerun: IN 416 trades PF1.44 equity+30.5% Sharpe0.57
DD20.1% DSR0.19 split2.28/0.73; US 400 trades PF1.38 equity+37.7%
Sharpe0.55 DD24.6% DSR0.17 split1.31/1.46.
Still trails buy-hold, DD >> 8% gate, DSR low, IN split-half decays.
NOT proven. Full-universe backtest not run: 1000-name PIT fetch/compute
not feasible in session + survivorship bias; core-20 only.
