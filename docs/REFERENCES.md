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

## #11 jakeschincariol/day-trader-skill (added 25 Dec 2026, user request)
MIT licence; 11 Claude skills for day trading, paper-default, nothing
places orders alone. Adapted to swing + India/US + paper-only;
our own implementation, no code copied.
- trader-scanner daily setups → `core/setups.py` (20d breakout, bull
  flag, reclaimed EMA20, oversold/bounce tags on every signal)
- trader-timemachine Monte Carlo → `core/timemachine.py` +
  `run.py odds TICKER` (bootstrap daily returns, target/stop/neither %)
- trader-risk + trader-budget limits → `core/risk.py:daily_risk_budget`
  (max 3 new positions/day, 2% new risk/day) wired into paper book;
  exit-never-blocked principle kept in check_exits
- trader-exit plan-before-entry → already core (ATR stop/target/trail)
- trader-news/analyst/alerts → already covered (RSS classifier, EDGAR,
  price alerts); premarket routine → custom skill
  `~/workspace/custom-skills/swing_trader_digest/SKILL.md`
- Rejected: intraday ORB/entry timing, flat-by-close, PDT, broker
  executor (Alpaca), Pelosi tracker, options/crypto.

## Self-improvement loop (Hermes example, adapted 25 Dec 2026)
User supplied a "Hermes self-improving trading agent" lesson as an
example. NOT adopted: Railway deploy, referral links, curl|bash
installers, crypto/ccxt, live-mode flags. Adapted mechanism only:
`state/goal.yaml` (explicit success/failure criteria, defaults are
labelled assumptions), `core/score.py` (composite [-1,+1] vs goal),
`core/reflection.py` (every 10 closed paper trades + Saturday review:
one-variable hypothesis, prior config archived in `state/history/`,
reasoning in `state/hypotheses.jsonl`, applied ONLY if backtest
evidence gate passes in both markets — otherwise pending).
Saturday self-improvement cron runs `run.py reflect` + `run.py score`
and reports score/verdict/hypothesis outcome. Heartbeat:
`state/heartbeat.json` updated per scan for digest health checks.
