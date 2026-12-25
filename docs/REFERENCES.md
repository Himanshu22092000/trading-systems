# References — what we took from each repo, and what we refused

Architecture guidance: Gemini (Neon + High thinking) via the Gemini app,
25 Dec 2026, reviewed and implemented by Rocket. All code here is our own
implementation of the *methods* below — no upstream code was copied
(licenses and bloat). Upstream clones live in `upstream/` (gitignored,
reference only, never executed).

| # | Repo | Method taken | Implemented in | Deliberately not adopted |
|---|------|--------------|----------------|--------------------------|
| 1 | TauricResearch/TradingAgents | 4 analysts → bull/bear debate → trader → risk team (aggressive/neutral/conservative) → portfolio manager, structured reports | `agents/` (analysts, debate, trader, risk_team, portfolio_manager, pipeline) | Paid LLM loops; LLM-invented prices/levels — levels are ATR arithmetic |
| 2 | virattt/ai-hedge-fund | Persona committee (Buffett/Graham/Lynch/Taleb) structured votes + disagreement/dispersion penalty | `core/personas.py`, `agents/debate.py` | 12 celebrity LLM personas |
| 3 | freqtrade/freqtrade | Dry-run/paper-first, warmup bars, dissimilarity index (regime OOD gate), backtest=live execution semantics | `core/portfolio.py`, `core/data.py:validate_ohlcv`, `core/turbulence.py`, `core/backtest.py` | Crypto exchanges, hyperopt, live bot |
| 4 | microsoft/qlib | Cross-sectional factors, winsorised z-scores, composite alpha ranking, RankIC/ICIR | `core/factors.py`, `core/evaluation.py` | Alpha158 (158 factors), heavy data runtime |
| 5 | HKUDS/Vibe-Trading | Paper + shadow-veto book, cost stress (1x/2x), thesis revisit via calibration | `core/portfolio.py:shadow_report`, `core/evaluation.py:cost_sensitivity, calibration` | Chat server, options |
| 6 | HKUDS/AI-Trader | Immutable signal records with provenance, freshness guards, timezone clocks, opposite-side (veto shadow) tracking | `core/models.py`, `core/data.py:freshness`, `core/calendar.py` | Agent swarm, Polymarket |
| 7 | stefan-jansen/machine-learning-for-trading | Purged walk-forward + embargo, quantile decay, deflated Sharpe, leakage discipline | `core/evaluation.py`, `core/backtest.py:walk_forward`, `tests/test_lookahead.py` | Zipline, LSTM |
| 8 | AI4Finance-Foundation/FinGPT | News event classification (earnings/orders/fraud…) with polarity weights, sentiment as one damped input | `core/news_classifier.py`, `core/news.py` | Fine-tuning LLMs, price forecaster |
| 9 | AI4Finance-Foundation/FinRL | Turbulence index (Mahalanobis) stress gate, drawdown-based sizing/halt | `core/turbulence.py`, `core/risk.py` | Deep RL agents with trade authority |
| 10 | NoFxAiOS/nofx | "Model proposes, runtime disposes": hard clamps outside LLM reach, reviewable trade plan, idempotent reconciliation | `core/risk.py`, `core/engine.py` veto, `core/models.py:idempotency_key`, `core/portfolio.py` | Crypto autopilot, USDC fee wallet, live order routing |

## Validation standards (Gemini guidance)
- Look-ahead canary byte-identical (`tests/test_lookahead.py`) — passing.
- RankIC > 0.03 / ICIR > 0.35 target for any factor kept.
- Purged walk-forward: 24m train / 20d embargo / 6m test.
- Costs at 1x and 2x (IN ~0.42% RT baseline, US ~0.25% excl. FX).
- Must beat buy-hold / equal-weight / random-entry Monte Carlo; DSR reported.
- Confidence-bucket calibration + shadow-veto audit, reviewed post-close.

## Known failure modes we guard against
Survivorship bias (universe is today's large-caps), Yahoo `.info`
look-ahead (never used in backtests; US fundamentals via SEC EDGAR filed
dates, India lagged 45d), RSS mirage (headlines archived daily from now;
pre-archive news disabled/reweighted 54F/46T), double-counting correlated
signals, DST/holiday drift (zoneinfo + explicit calendars), cron
double-entries (idempotency keys).
