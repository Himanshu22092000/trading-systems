# Trading Systems — India & US

Two independent signal systems (NSE/BSE + NYSE/NASDAQ), foundation:
TauricResearch/TradingAgents multi-agent design, expanded with methods
from 9 more repos (see `docs/REFERENCES.md` for the full take/reject map).
Architecture guidance: Gemini Neon+High (25 Dec 2026), implemented and
verified by Rocket. **Signals + paper trading only. No broker orders,
no API keys, free data only. Educational, not financial advice.**

## Quick start
```bash
python3 -m venv .venv && .venv/bin/pip install pandas numpy yfinance
.venv/bin/python run.py IN            # digest scan (core 20), records paper
.venv/bin/python run.py US --full     # expanded 50-name universe
.venv/bin/python run.py backtest US   # portfolio backtest + metrics
.venv/bin/python run.py backtest IN --walk-forward
.venv/bin/python run.py paper IN      # paper book + shadow-veto audit
.venv/bin/python run.py calendar US   # trading-day / holiday check
.venv/bin/python run.py dashboard     # http://127.0.0.1:8501 (local only)
for t in tests/test_*.py; do .venv/bin/python $t; done
```

## How a signal is made
4 analysts (fundamentals / technical / news / sentiment, structured
scores + evidence) → persona committee (Buffett/Graham/Lynch/Taleb,
dispersion-penalised) → bull/bear debate (bounded modifier) → trader
(ATR levels, never LLM prices) → risk team → **deterministic veto**
(fundamentals <55, red flags, confidence <50, illiquidity, RR <1.8,
earnings <48h, circuit) → portfolio manager (1% risk sizing, 15%
position / 25% sector / 90% gross caps, drawdown halt) → immutable
signal record (git sha + config hash + F/T/N/S) → paper ledger with
idempotency keys + shadow book for vetoed signals.

Confidence = 0.35F + 0.30T + 0.20N + 0.15S, divergence penalty,
debate ±10, −10/stale feed, **capped at 85**. Massive buying alone
never qualifies: the fundamentals gate is absolute.

## Layout
- `agents/` — analysts, debate, trader, risk team, PM, pipeline
- `core/` — engine (scoring/veto), risk clamps, portfolio (paper+shadow),
  factors (cross-sectional + RankIC), indicators, personas, news +
  event classifier, turbulence/regime gates, calendar, data (Yahoo +
  SEC EDGAR point-in-time), backtest (walk-forward), evaluation
  (purged WF, DSR, bootstrap, calibration), metrics, models
- `india/`, `us/` — universes (core 20 / expanded 50), cost models
- `config/` — scoring.yaml, india.yaml, us.yaml (+ `config.py`)
- `dashboard/` — local read-only dashboard (stdlib)
- `docs/REFERENCES.md` — per-repo method map; `ARCHITECTURE.md` — design
- `upstream/` — reference clones of the 10 repos (gitignored, not run)

## Honest backtest tearsheet (25 Dec 2026) — edge NOT proven
2y window, falling market for test names (NVDA −21%, Reliance −11%
buy-hold). Mechanical v1 lost heavily; regime filter + confidence ≥72 +
breakout-zone entries + trailing stop cut losses from −69% to ≈−22%
sum across 8 names — **still negative**. US portfolio backtest after
expansion: 6 trades, win rate 16.7%, total −21.5% trade-sum (−2.1% at
10% notional/trade), profit factor 0.07. Known limitations: backtest
fundamental score fixed at 70 (EDGAR PIT now available for US, not yet
wired into the backtest loop; India has no free PIT source, 45d lag
rule), survivorship bias in today's large-cap universe, no historical
news archive yet (archiving starts now). **Paper only until forward
results + RankIC/WF/DSR standards in docs/REFERENCES.md are met.**

## Data (free)
Yahoo chart API + yfinance fundamentals (live only, never backtest),
SEC EDGAR XBRL companyfacts (US PIT, filed-date fenced), RSS news
(Moneycontrol/ET, Yahoo/MarketWatch) archived daily. Disk-cached,
rate-limit polite.
