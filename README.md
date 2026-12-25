# Trading Systems — India & US

Two independent AI-powered signal systems, foundation: TauricResearch/TradingAgents
multi-agent design (fundamentals / sentiment / news / technical analysts → bull vs bear
debate → trader → risk team → portfolio manager), adapted with Himanshu's rules.

## Layout
- `core/` — shared: data layer, indicators, scoring, risk veto, backtest, paper trading
- `india/` — NSE/BSE universe, IST schedule, INR
- `us/` — NYSE/NASDAQ universe, ET schedule, USD
- `dashboard/` — local signal & performance dashboard
- `upstream/` — TradingAgents clone (reference only, Apache-2.0)

## Hard rules
- Signals + paper trading only. No broker order placement.
- Fundamentals gate: massive buying alone never qualifies.
- Risk veto: weak fundamentals, illiquidity, confidence < 50 = no BUY.
- Every signal: BUY/SELL/HOLD, entry, target, stop-loss, confidence /100, risk/reward.
- Backtests: no look-ahead bias; signals shifted to next bar; fees + slippage included.
- Educational only, not financial advice. Returns never guaranteed.

## Data (free)
Yahoo Finance (prices/fundamentals), NSE/BSE public data, RSS news.
Cache everything; respect rate limits.

## Backtest findings (25 Dec 2026)
2y window was a falling market for test names (NVDA -21%, Reliance -11% buy-hold).
Mechanical v1 lost heavily. Fixes applied: regime filter (index > EMA50),
confidence >=72, breakout-zone entries only, trailing stop, 60d hold,
damped RSS sentiment. Losses cut from -69% to -22% sum across 8 names, still
negative: system must mostly HOLD in such regimes. Backtest uses fixed
fundamental score 70 (no point-in-time fundamentals yet) — known limitation.
Paper trade only until forward results prove edge.

## Methods adapted from user's repo list (25 Dec 2026)
1 TradingAgents: analyst team + bull/bear debate + risk/PM (foundation)
2 ai-hedge-fund: persona committee (Buffett/Graham/Lynch/Taleb) structured votes -> debate modifier
3 Freqtrade/FreqAI: dry-run/paper first, walk-forward retrain discipline
4 Qlib + 5 Vibe-Trading: factor library blended into technical score; alpha ranking
6 AI-Trader: agent-native signal records (immutable, replayable)
7 ML for Trading (Jansen): walk-forward validation, leakage avoidance
8 FinGPT: news sentiment as one input only, never sole trigger
9 FinRL: research only, no trade authority
10 NOFX: model proposes, runtime disposes — hard risk clamps in code outside LLM reach;
   NOT adopted: crypto autopilot, USDC fee wallet, live order routing
