# Trading Systems — India & US

Two independent signal systems (NSE/BSE + NYSE/NASDAQ), foundation:
TauricResearch/TradingAgents multi-agent design, expanded with methods
from 9 more repos (see `docs/REFERENCES.md` for the full take/reject map).
Architecture guidance: Gemini Neon+High (25 Dec 2026), implemented and
verified by Rocket. **Signals + paper trading only. No real-money broker orders; Alpaca mirror is paper-endpoint only,
no API keys, free data only. Educational, not financial advice.**

## Quick start
```bash
python3 -m venv .venv && .venv/bin/pip install pandas numpy yfinance
.venv/bin/python run.py IN            # digest scan: full Nifty 1000, records paper
.venv/bin/python run.py scan US --core  # original core 20 only
.venv/bin/python run.py backtest US   # portfolio backtest + metrics
.venv/bin/python run.py backtest IN --walk-forward
.venv/bin/python run.py paper IN      # paper book + shadow-veto audit
.venv/bin/python run.py autotrade IN  # autonomous paper cycle + report
.venv/bin/python run.py paper-report  # yesterday paper P&L (digest)
.venv/bin/python run.py mirror-status # Alpaca/TradingView/FrontPage/INDmoney mirrors
.venv/bin/python run.py mirror-sync   # Alpaca PAPER mirror dry-run (docs/PAPER_MIRRORS.md)
.venv/bin/python run.py calendar US   # trading-day / holiday check
.venv/bin/python run.py quote RELIANCE.NS NVDA   # near-real-time quote + age
.venv/bin/python run.py swarm IN      # agent-swarm consensus + dissent (read-only)
.venv/bin/python run.py dashboard     # http://127.0.0.1:8501 (local only)
for t in tests/test_*.py; do .venv/bin/python $t; done
```

## How a signal is made
4 analysts (fundamentals / technical / news / sentiment, structured
scores + evidence) → persona committee (Buffett/Graham/Lynch/Taleb,
dispersion-penalised) → bull/bear debate (bounded modifier) → trader
(ATR levels, never LLM prices) → risk team → **deterministic veto**
(fundamentals <55, red flags, confidence <65, illiquidity, RR <1.8,
earnings <48h, circuit) → portfolio manager (1% risk sizing, 15%
position / 25% sector / 90% gross caps, drawdown halt) → immutable
signal record (git sha + config hash + F/T/N/S) → paper ledger with
idempotency keys + capped shadow book for vetoed signals. Phase 1:
paper/backtest cost parity (IN 0.42% RT, US 0.85% RT incl. FX),
rejection log, daily equity snapshots, signal outcome statuses,
regime/daily-loss/drawdown-reset gates wired live. Gemini gaps +
Phase 2 (29 Dec): ADTV-bucketed slippage, fill-timing parity/metadata,
validation freeze on self-improvement crons, paper window extended to
20 closed/market or 6 weeks (review 13 Feb 2027), exit variants
trail/full-target/partial + structural time-stop + thesis exits A/B
tested — default trail_only/ts30, EMA50 thesis off by evidence.
See docs/PHASE2_EXITS.md. Still NOT proven vs buy-hold.

Confidence = 0.35F + 0.30T + 0.20N + 0.15S, divergence penalty,
debate ±10, −10/stale feed, **capped at 74** (Phase 3 calibration). Massive buying alone
never qualifies: the fundamentals gate is absolute.

**Agent swarm** (`core/swarm.py`, `docs/SWARM.md`): sector pods fan
the shortlist out in parallel; per name, analyst + persona pods and
the bull/bear pair emit structured votes; consensus requires analyst
quorum + persona quorum + debate not bear + veto clear, with a
dissent/dispersion penalty. Swarm can only downgrade BUY→HOLD.
Deterministic regardless of completion order; failed agents abstain.

## Layout
- `agents/` — analysts, debate, trader, risk team, PM, pipeline
- `core/` — engine (scoring/veto), risk clamps, portfolio (paper+shadow),
  factors (cross-sectional + RankIC), indicators, personas, news +
  event classifier, turbulence/regime gates, calendar, data (Yahoo +
  SEC EDGAR point-in-time), backtest (walk-forward), evaluation
  (purged WF, DSR, bootstrap, calibration), metrics, models
- `india/`, `us/` — universes (Nifty 1000 / S&P 500 full, core 20 quick), cost models
- `config.py` — single source of truth (markets/costs/risk/weights); former `config/*.yaml` removed Phase 1 (never loaded)
- `dashboard/` — local read-only dashboard (stdlib)
- `docs/REFERENCES.md` — per-repo method map; `ARCHITECTURE.md` — design
- `upstream/` — reference clones of the 10 repos (gitignored, not run)

## Universes: India 1000 / US 503 (29 Dec 2026)
India = Nifty 1000 (`india/nifty1000.txt`, NSE Indices official
constituents CSV, retrieved 2026-12-29, exactly 1000 symbols);
US = S&P 500 (`us/sp500.txt`, 503 incl. share
classes, Wikipedia list retrieved 2026-12-25). Digest scans the full
universe by default (`--core` = original 20). Two-stage screen: parallel
daily bars + technical/liquidity prefilter for all, fundamentals +
live quotes + full agent pipeline only for the top-100 shortlist.
Measured 25 Dec at 500 names (market closed): cold scan ~55s/market,
warm cache ~5-6s; the 1000-name India scan takes proportionally longer.
Backtest still defaults to core 20 for speed; `--full` runs the full universe
but today's constituents tested backwards = survivorship bias, so
full-universe backtest returns are flattered and not comparable.

## Honest backtest tearsheet (25 Dec 2026) — edge NOT proven
Full matrix + v2 diagnosis in `docs/BACKTEST.md`. v1 backtest was
broken as a test (confidence bar required technical score exactly
100; all trades conf 72). v2: live-parity scoring, EDGAR PIT
fundamentals (US), anti-extension veto, concurrent-position equity.
v3 fix round (same day, ~35 one-variable hypotheses logged):
dividend-adjusted bars, India lagged-annual PIT fundamentals, daily
scan + live-support stop parity, distance-52w factor term dropped
(negative RankIC), swarm wired into backtest (optional), merged with
PR#1 audit fixes + uncapped trailing exit (4ATR trail chosen over
3.5ATR on merged 5y backtest, 120d hold; docs/BACKTEST.md).
5y core-20: IN PF 1.33, equity +28.9%, DD 20.6% vs Nifty +48.7%;
US PF 1.53, equity +51.7%, Sharpe 0.82 vs S&P +55.1%. 10y PF
IN 1.61 / US 1.71, walk-forward PF 1.52/1.51. US profitable every
window at 1x and 2x costs; India recent 2y still losing (PF 0.77,
losses halved). Still trails buy-hold everywhere (beats
exposure-matched index except IN 1-3y); split-half PF still decays.
**Paper only until forward results prove edge.**

## Data (free)
Yahoo chart API + yfinance fundamentals (live only, never backtest),
SEC EDGAR XBRL companyfacts (US PIT, filed-date fenced), RSS news
(Moneycontrol/ET, Yahoo/MarketWatch) archived daily. Disk-cached,
rate-limit polite.

## Near-real-time pricing (25 Dec 2026)
`core/live.py` pulls Yahoo 1-minute chart quotes (`regularMarketPrice`
+ `regularMarketTime`), 60s in-memory cache only, no disk cache.
**Honest delay limits:** this is not a broker tick feed. Yahoo US
quotes are typically real-time; NSE quotes are often ~15 minutes
delayed (delay during live hours not yet measured — added on a market
holiday). So every price is labelled with its timestamp/age, never
bare "real-time": scan lines show `[yahoo_1m @…Z (40s old)]` or
`[price@2026-12-24 close]`. Entry uses the live quote only when the
market is open (session calendar, DST-aware) AND the quote is fresh
(<20 min, accommodating the NSE lag); market open but quote
stale/missing costs one stale-feed confidence penalty; market closed
uses the labelled daily close with no penalty. Signal records and
paper fills store `price_source` + `quote_time`; idempotency unchanged.

Future broker feeds (owner's only brokers: INDmoney + Groww; neither
wired into this repo, no keys, no orders authorised):
- **INDmoney MCP** (`market:read`, already connected agent-side):
  Indian/US market data readable by the digest agent for cross-checking
  quotes; not a repo dependency — the repo must run standalone/free.
  INDstocks API needs daily token handling and is an order API;
  not used.
- **Groww MCP** (`https://mcp.groww.in/mcp`, official, OAuth): live
  NSE/BSE quotes/LTP/depth + candles per public docs (checked
  25 Dec 2026, tools unverified without connecting). Would fix the
  NSE delay, but requires the owner to connect/approve it first;
  token reportedly lasts a day, so scheduled digests would need a
  daily re-auth path. Groww API keys likewise not requested.
Until then Yahoo 1m is the built-in feed, with timestamps shown.

## Licence

MIT — see `LICENSE`. Contributions welcome, see `CONTRIBUTING.md`.
