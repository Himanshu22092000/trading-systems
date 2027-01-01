# Autonomous Paper Trader (1 Jan 2027 user directive)
Dummy money only (IN ₹10L / US $10k). No real orders, no INDmoney orders.
INDmoney MCP tool list verified 1 Jan 2027: read-only market/portfolio,
no Practice/order tool — app Practice feature has no API here, so this
engine is source of truth; never fake INDmoney practice trades.

## Loop (handle everything alone)
- India cycle each trading morning: `.venv/bin/python run.py autotrade IN`
- US cycle at US open: `.venv/bin/python run.py autotrade US`
Cycle = full scan (fundamentals/technical/news/sentiment, persona,
debate, veto, regime/turbulence, risk clamps) -> exits first
(stop/target/trail/time/thesis, gap-through, costs+slippage) ->
pending next-open fills -> new BUY entries sized 1% risk/trade
(user max-loss cap 3%/trade, 3% daily-loss halt, sector/exposure caps)
-> equity snapshot -> daily report.
Prices: repo live Yahoo quotes labelled with age; digest layer must
cross-check reported names with INDmoney live price+timestamp first.

## Digest integration
Every India/US digest MUST include, before portfolio verdict:
`🤖 PAPER TRADER (dummy money)` + output of
`.venv/bin/python run.py paper-report` (yesterday opened/closed,
realised P&L, equity %, open positions) or data/reports/latest.md.
Signal != position: report positions table, not signals.

## Self-improvement without overfitting
Grade daily (win%, realised, veto shadow, rejection reasons).
No parameter/strategy change until >=20 closed/market AND repeated
evidence across windows; walk-forward only; Phase 4 gate must pass
vs buy-hold risk-adjusted net costs before any profitable claim.

## Visible mirrors (docs/PAPER_MIRRORS.md)
US: Alpaca Paper API reconcile (paper endpoint only, fail-closed live,
dry-run unless secure keys + ALPACA_PAPER_MIRROR_ENABLED=1) and
TradingView browser paper (hjadoun9 session, US only). India: FrontPage
+ INDmoney Practice manual-confirmation tasks. Digest reports mirror
status/pending separately; never claim a mirror filled without read-back.
Credentials via saved browser session / Secure Vault only, never chat/files.
