# Visible Paper Mirrors — fully autonomous, dummy money only

Engine (`data/paper_in.db`, `data/paper_us.db`) is decision/risk/P&L truth.
Mirrors only make orders visible; a mirror is never reported filled without
API/browser/app read-back. Phase 4 gate still FAIL; not profitable/proven.

## Architecture
| Market | Visible venue | Automation | Status |
|---|---|---|---|
| US | Alpaca Paper API | `core/mirrors.py` reconcile engine US book -> paper orders, bracket stop/target on buys, idempotent `client_order_id` | Code ready; needs user paper signup + secure keys |
| US | TradingView Paper ($100k, hjadoun9 browser session) | Browser order procedure below; confirm read-back in ledger | Connected in browser; NSE not tradable |
| India | FrontPage TradeLab (₹10L virtual) | App-only; manual confirmation tasks | Pending user app account/confirmation |
| India | INDmoney Practice (F&O) + MCP read prices/portfolio | App-only Practice; manual confirmation tasks | MCP connected; no Practice/order API |

## Alpaca paper-only safety (fail closed)
- Base URL hard-coded `https://paper-api.alpaca.markets`. Any
  `APCA_API_BASE_URL` != paper, `ALPACA_PAPER_TRADE=false`, or
  `ALPACA_LIVE=1` aborts before any call. Live endpoint is never used.
- Account guard: `/v2/account` account_number must be `PA…` paper prefix.
- Dry-run default. Execution additionally requires secure keys in process
  environment AND `ALPACA_PAPER_MIRROR_ENABLED=1`.
- Reconcile only engine desired positions + symbols previously managed by
  this mirror; never closes unrelated paper positions.
- Commands: `run.py mirror-status`, `run.py mirror-sync` (dry-run),
  `run.py mirror-sync --execute` (paper only, gated above).

## User signup + secure credential steps (one-time, ~5 min)
Do NOT paste keys/passwords in chat, memory, or files. Browser session is
saved/reused in the Muse browser profile; API keys go only through Muse
Secure Vault / custom-connector secure entry, injected as environment
`APCA_API_KEY_ID` + `APCA_API_SECRET_KEY` (Alpaca needs a key pair, so a
single-key vault card does not fit; use OAuth hosted paper MCP
`https://paper-api.alpaca.markets/mcp` sign-in or a multi-secret secure
connector setup by parent agent).
1. Parent opens Alpaca signup in browser. User signs up himself with
   hjadoun9@gmail.com, sets own password (secure card/browser takeover),
   verifies email. Choose **Paper Only / paper trading**; skip live funding,
   skip SSN/tax/bank steps if offered for live. If signup demands personal
   data beyond email/password or identity verification, STOP — user decides.
2. In Alpaca dashboard switch to Paper account (PA…), optionally reset
   balance to $10,000 to match engine, generate paper API keys.
3. Enter keys only on Muse secure entry page when parent presents it.
4. Parent verifies: `mirror-status` = configured_paper, dry-run
   `mirror-sync` plan matches engine US book, then set
   `ALPACA_PAPER_MIRROR_ENABLED=1` for autonomous paper execution.
5. User views orders/positions in Alpaca paper dashboard; digest reports
   mirror order ids/status separately from engine P&L.

## TradingView browser order procedure (US backup, visible)
Session already signed in as hjadoun9, Paper $100,000 connected; reuse saved
browser session, do not ask login again unless session expired.
1. Open chart for US symbol (NASDAQ:/NYSE:), Trade panel -> Paper Trading
   connected; verify balance/positions before ordering. NSE symbols are
   non-tradable in paper — never attempt India orders here.
2. Place market/limit paper order matching engine qty; add stop-loss and
   take-profit from engine levels where ticket supports it.
3. Read back Orders/Positions panel (symbol, qty, avg price, status).
4. Record confirmation: `run.py mirror-confirm tradingview SYMBOL <ref>`
   where ref = order id or screenshot timestamp. No read-back = pending.

## FrontPage / INDmoney manual confirmation
`mirror-status` lists pending tasks (symbol/qty/entry/stop/target).
User (or browser/app session) places the virtual order in FrontPage
TradeLab / INDmoney Practice, then confirms with order ref/screenshot:
`run.py mirror-confirm frontpage SYMBOL <ref>` /
`run.py mirror-confirm indmoney SYMBOL <ref>`.
Until then digest must say pending manual confirmation, never filled.

## Cron / digest integration
Existing India 09:15 IST + US open digest crons run `autotrade IN|US`,
which now refreshes manual tasks and (US) Alpaca paper sync, and
`paper-report` includes mirror status lines. Digest section order:
🤖 PAPER TRADER engine P&L -> mirror status (Alpaca ids / TradingView /
FrontPage / INDmoney pending-confirmed) -> portfolio verdict.
