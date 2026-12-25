# Architecture (Gemini Neon/High, 25 Dec 2026 — summarised by Rocket)

Shared deterministic Python core + isolated india/ and us/ packages, separate SQLite DBs.
LLMs debate qualitative theses; Python computes indicators, scores, gates, vetoes.

## Scoring
Confidence = clip(0.35F + 0.30T + 0.20N + 0.15S + divergence penalty + debate modifier −10/stale feed, 0, 100)
Divergence: if |T−F|>35, penalty −0.30×(|T−F|−35). Debate modifier −10..+10.

## Hard gates (BUY → HOLD if any fails)
- Fundamental score < 55
- Red flags: negative OCF 2 yrs, D/E > 2 (non-financials), India promoter pledge > 20%,
  declining revenue + negative margin
- Confidence < 50
- Liquidity: India ADTV < ₹5cr or price < ₹20; US ADTV < $5M or price < $5
- Risk/reward < 1.8
- Earnings within 48h, or circuit hit prior session (India)

## Levels
Entry next open; stop = max(10d swing low, entry − 1.5×ATR), clamped 0.5–3×ATR;
target nearest resistance, RR verified.

## Data (free)
India: yfinance .NS/.BO, NSE bhavcopy/delivery %, BSE announcements, RSS (Moneycontrol/ET/LiveMint)
US: yfinance, SEC EDGAR XBRL + 8-K, RSS. Cache parquet/SQLite, token-bucket limits,
circuit breaker after 5× 403/429 → serve cache + stale penalty.
Two-phase: warm-up (IN 8:45 IST / US 9:00 ET) screens 500→10-15; signal run at open.

## Agents (5 stages)
4 analysts parallel (F/T/N/S scores, JSON only, temporal fence, cite context only) →
bull/bear 2-round debate → trader (entry/target/stop) → risk reviewer + Python veto →
portfolio manager (max positions, 25% sector cap) → immutable SignalRecord.

## Backtest / paper
Point-in-time only (as_of everywhere); fundamentals by filing date (India +45d lag if unknown);
news archive from day 1, historical news disabled/reweighted; T+1 open fills; slippage 0.15%/side;
India charges ~0.12% RT, US ~0.05%; same-bar SL+target → SL first.
Paper: India ₹10L, US $10k virtual; 1% risk/trade, 15% per ticker, 25% sector;
EOD MTM; veto shadow P&L tracked.

## Dashboard
Local Streamlit, read-only SQLite: today's signals, explainability (analyst cards + debate),
paper portfolio vs benchmark, backtest/veto audit, ops telemetry. Never public.

## Phases
1 Core schemas/storage/calendars → 2 Data layer → 3 Deterministic engine (no LLM) →
4 Multi-agent graph → 5 Backtest+paper → 6 Scheduling/dashboard/soak 15 trading days.
Each phase has tests (veto edge cases, look-ahead canary, cache replay).
