"""Paper portfolio (Freqtrade dry-run discipline): virtual money, real rules.

India Rs10,00,000 / US $10,000. Positions open only from BUY signals that
passed the veto; vetoed BUYs are tracked as a shadow book so we can measure
whether the veto helps or hurts.

Phase 1 (29 Dec 2026) measurement/parity:
- Execution costs match backtest/config.py: entry fill slipped up,
  exit fill slipped down, round-trip fees (+US FX) deducted in net P&L.
  No zero-cost paper fills.
- Shadow book is capped exactly like the real book: same virtual
  capital, exposure/sector/max-positions/daily-budget/cooldown/
  correlation/daily-loss/drawdown/regime/turbulence gates, computed on
  the shadow book's own equity/positions. (Pre-Phase-1 shadow positions
  already open are left to close naturally; no new shadow entry can
  breach the caps.)
- Every BUY/shadow-candidate that does not open is logged with its exact
  rejection reason in the `rejections` table.
- Equity snapshots are idempotent per calendar day (re-running a scan
  updates today's row instead of duplicating it), for real and shadow.
SQLite, separate file per market. No broker orders anywhere.
"""
import os, sys, sqlite3, datetime, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS, RISK, EXIT
from .risk import (position_size, exposure_check, drawdown_state,
                   daily_risk_budget, correlation_check,
                   cooldown_check, stoploss_guard, daily_loss_halt)

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
CAPITAL = {k: v.virtual_capital for k, v in MARKETS.items()}
TRAIL_ATR = RISK.trail_atr  # keep in sync with backtest default

_POSITION_COLS = (("idem_key", "TEXT"), ("price_source", "TEXT"),
                  ("quote_time", "TEXT"), ("atr", "REAL"),
                  ("trail_only", "INT"), ("signal_entry", "REAL"),
                  ("cost_amount", "REAL"), ("net_pnl", "REAL"),
                  ("adtv", "REAL"), ("slippage", "REAL"),
                  ("fill_time", "TEXT"), ("fill_source", "TEXT"),
                  ("delayed_flag", "INT"), ("initial_stop", "REAL"),
                  ("initial_qty", "INT"), ("partial_done", "INT"),
                  ("partial_pnl", "REAL"), ("exit_variant", "TEXT"))

def _db(market):
    os.makedirs(DATA, exist_ok=True)
    c = sqlite3.connect(os.path.join(DATA, f"paper_{market.lower()}.db"))
    c.executescript("""
    CREATE TABLE IF NOT EXISTS positions(
      id INTEGER PRIMARY KEY, ticker TEXT, sector TEXT, qty INT,
      entry REAL, target REAL, stop_loss REAL, opened TEXT,
      status TEXT DEFAULT 'open', exit REAL, closed TEXT, reason TEXT,
      shadow INT DEFAULT 0);
    CREATE TABLE IF NOT EXISTS equity(
      id INTEGER PRIMARY KEY, ts TEXT, equity REAL, cash REAL, note TEXT);
    CREATE TABLE IF NOT EXISTS shadow_equity(
      id INTEGER PRIMARY KEY, ts TEXT, equity REAL, cash REAL, note TEXT);
    CREATE TABLE IF NOT EXISTS pending_entries(
      id INTEGER PRIMARY KEY, idem_key TEXT UNIQUE, market TEXT,
      ticker TEXT, signal_date TEXT, sector TEXT, sig_json TEXT,
      status TEXT DEFAULT 'pending', created TEXT, filled_date TEXT,
      result TEXT);
    CREATE TABLE IF NOT EXISTS rejections(
      id INTEGER PRIMARY KEY, ts TEXT, market TEXT, ticker TEXT,
      action TEXT, shadow INT, reason TEXT, confidence INT,
      entry REAL, veto TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    for col, ctype in _POSITION_COLS:
        if col not in cols:
            c.execute(f"ALTER TABLE positions ADD COLUMN {col} {ctype}")
    c.commit()
    return c

def _finite(value):
    """Real finite number only: bool/str/None/NaN/inf are corrupt."""
    import math
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))

def _costs(market, adtv=None, stored_slippage=None):
    """ADTV-bucketed slippage (config.py); stored per-position slippage
    wins on exit so entry/exit use the same bucket as backtest."""
    m = MARKETS[market]
    # Fail closed on corrupt stored slippage: inf gave a -inf exit fill
    # (net P&L -inf written to the book), negative slipped the exit UP
    # into fake profit, >=1 zeroed/negated the fill. Corrupt stored
    # value falls back to the ADTV bucket (unknown ADTV = highest).
    import math
    try:
        slip = float(stored_slippage)
    except (TypeError, ValueError):
        slip = float("nan")
    if not math.isfinite(slip) or not 0 <= slip < 1:
        slip = m.slippage_for(adtv)
    return slip, m.fee_round_trip + m.fx_round_trip

def open_positions(market, shadow=False):
    c = _db(market)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    extra = [col for col in ("atr", "trail_only", "signal_entry",
                             "cost_amount", "idem_key", "adtv", "slippage",
                             "fill_time", "fill_source", "delayed_flag",
                             "initial_stop", "initial_qty", "partial_done",
                             "partial_pnl", "exit_variant", "price_source",
                             "quote_time") if col in cols]
    extra_sql = ("," + ",".join(extra)) if extra else ""
    rows = c.execute(f"SELECT id,ticker,sector,qty,entry,target,stop_loss,opened{extra_sql} "
                     "FROM positions WHERE status='open' AND shadow=?",
                     (1 if shadow else 0,)).fetchall(); c.close()
    keys = ["id", "ticker", "sector", "qty", "entry", "target",
            "stop_loss", "opened"] + extra
    return [dict(zip(keys, r)) for r in rows]

def _realised(market, shadow=False):
    c = _db(market)
    rows = c.execute("SELECT qty,entry,exit,cost_amount,net_pnl FROM positions "
                     "WHERE status='closed' AND shadow=?",
                     (1 if shadow else 0,)).fetchall(); c.close()
    total = 0.0
    for q, e, x, cost, net in rows:
        if net is not None:
            total += net
        elif x is not None:  # legacy closed row: apply RT fees now
            _, fee_rt = _costs(market)
            total += q * (x - e) - (cost if cost is not None
                                    else q * e * fee_rt)
    return total

def cash(market, shadow=False):
    pos = open_positions(market, shadow=shadow)
    spent = sum(p["qty"] * p["entry"] for p in pos)
    partial = sum(p.get("partial_pnl") or 0 for p in pos)
    return round(CAPITAL[market] - spent + _realised(market, shadow)
                 + partial, 2)

def _log_rejection(market, sig, shadow, reason):
    try:
        c = _db(market)
        c.execute("INSERT INTO rejections(ts,market,ticker,action,shadow,"
                  "reason,confidence,entry,veto) VALUES(?,?,?,?,?,?,?,?,?)",
                  (datetime.datetime.now().isoformat(), market,
                   sig.get("ticker"), sig.get("action"),
                   1 if shadow else 0, reason, sig.get("confidence"),
                   sig.get("entry"),
                   json.dumps(sig.get("veto_reasons") or [])))
        c.commit(); c.close()
    except Exception:
        pass  # logging must never crash a scan; reason still returned

def rejections(market, limit=100):
    c = _db(market)
    rows = c.execute("SELECT ts,ticker,action,shadow,reason,confidence "
                     "FROM rejections ORDER BY id DESC LIMIT ?",
                     (limit,)).fetchall(); c.close()
    return [dict(zip(("ts", "ticker", "action", "shadow", "reason",
                      "confidence"), r)) for r in rows]

def _day_start_equity(market, shadow=False):
    """Last equity snapshot before today; None if none exists yet."""
    table = "shadow_equity" if shadow else "equity"
    today = datetime.date.today().isoformat()
    c = _db(market)
    row = c.execute(f"SELECT equity FROM {table} WHERE substr(ts,1,10) < ? "
                    "ORDER BY id DESC LIMIT 1", (today,)).fetchone()
    c.close()
    return row[0] if row else None

def consider_signal(sig, sector=None, prices=None, returns_map=None):
    """Apply runtime clamps to a signal; open a paper (or shadow) position.
    Returns dict describing what happened. Never places a real order.
    Every non-opening BUY/shadow candidate is rejection-logged."""
    # Fail closed on corrupt signals: non-dict/unknown-market/string
    # confidence crashed the scan, and a NaN target opened a position
    # that could never target-exit. Unknown market must never reach
    # _db (its name becomes a file path).
    if not isinstance(sig, dict):
        return {"opened": False, "reason": "invalid_signal"}
    market = sig.get("market")
    if market not in MARKETS:
        return {"opened": False, "reason": "invalid_market"}
    if not isinstance(sig.get("ticker"), str) or not sig["ticker"]:
        return {"opened": False, "reason": "invalid_ticker"}
    conf = sig.get("confidence", 100)
    shadow = (sig.get("action") != "BUY" and bool(sig.get("veto_reasons"))
              and _finite(conf) and conf >= 50)
    def reject(reason):
        if sig.get("action") == "BUY" or shadow:
            _log_rejection(market, sig, shadow, reason)
        return {"opened": False, "reason": reason, "shadow": shadow}
    if sig.get("action") != "BUY" and not shadow:
        return {"opened": False, "reason": "not_a_buy"}
    if not (_finite(sig.get("entry")) and sig["entry"] > 0
            and _finite(sig.get("target")) and sig["target"] > sig["entry"]
            and _finite(sig.get("stop_loss")) and 0 < sig["stop_loss"] < sig["entry"]):
        return reject("invalid_levels")
    if sig.get("turbulence_blocked"):
        return reject("turbulence_stress_gate")
    if sig.get("regime_blocked"):
        return reject(f"regime_gate:{sig.get('regime') or 'unknown'}")
    if sig.get("fill_timing") == "next_open":
        # Shared contract: signal close T -> fill open T+1. Queue;
        # process_pending_entries fills on first later daily bar.
        from .models import idempotency_key
        sdate = sig.get("signal_date") or datetime.date.today().isoformat()
        key = idempotency_key(market, sdate, sig["ticker"]) + \
            (":shadow" if shadow else "")
        c = _db(market)
        cur = c.execute(
            "INSERT OR IGNORE INTO pending_entries(idem_key,market,"
            "ticker,signal_date,sector,sig_json,created) "
            "VALUES(?,?,?,?,?,?,?)",
            (key, market, sig["ticker"], sdate, sector,
             json.dumps(sig, default=str),
             datetime.datetime.now().isoformat()))
        c.commit(); c.close()
        return {"opened": False, "pending": True, "shadow": shadow,
                "reason": "pending_next_open" if cur.rowcount
                else "duplicate_pending"}
    slip, fee_rt = _costs(market, adtv=sig.get("adtv"))
    fill_entry = round(sig["entry"] * (1 + slip), 4)
    equity = mark_to_market(market, prices or {}, shadow=shadow)["equity"]
    # Sizing equity is capped at virtual capital so a legacy over-cap
    # shadow book (or a lucky real book) cannot size beyond the mandate.
    sizing_equity = min(equity, CAPITAL[market])
    sizing = position_size(sizing_equity, fill_entry, sig["stop_loss"],
                           risk_pct=RISK.risk_per_trade_pct,
                           max_position_pct=MARKETS[market].max_position_pct)
    if not sizing.allowed:
        return reject(";".join(sizing.reasons))
    held = [{"ticker": p["ticker"], "sector": p["sector"],
             "value": p["qty"] * p["entry"]}
            for p in open_positions(market, shadow=shadow)]
    if any(p["ticker"] == sig["ticker"] for p in held):
        return reject("already_held")
    reasons = exposure_check(
        held, sizing_equity, sizing.position_value, sector,
        max_gross_pct=MARKETS[market].max_gross_exposure_pct,
        max_sector_pct=MARKETS[market].max_sector_pct,
        max_positions=MARKETS[market].max_positions)
    if not reasons:
        today = datetime.date.today().isoformat()
        c = _db(market)
        rows = c.execute("SELECT qty,entry,stop_loss FROM positions "
                         "WHERE shadow=? AND opened LIKE ?",
                         (1 if shadow else 0, today + "%")).fetchall()
        stop_rows = c.execute("SELECT ticker,closed FROM positions "
                              "WHERE shadow=? AND status='closed' "
                              "AND reason='stop'",
                              (1 if shadow else 0,)).fetchall()
        c.close()
        opened_today = [q * (e - sl) for q, e, sl in rows]
        reasons = daily_risk_budget(
            opened_today, sizing_equity, sizing.risk_amount,
            max_daily_risk_pct=RISK.max_daily_risk_pct,
            max_new_positions=RISK.max_new_positions_per_day)
        if not reasons and stop_rows:
            stops = [{"ticker": tk, "closed_date": cd}
                     for tk, cd in stop_rows]
            reasons = (cooldown_check(stops, sig["ticker"], today)
                       or stoploss_guard(stops, today))
    if not reasons and returns_map and sig["ticker"] in returns_map:
        held_rets = {p["ticker"]: returns_map[p["ticker"]]
                     for p in held if p["ticker"] in returns_map}
        if held_rets:
            reasons, _ = correlation_check(returns_map[sig["ticker"]],
                                           held_rets,
                                           cap=RISK.correlation_cap)
    if reasons:
        return reject(";".join(reasons))
    # Daily-loss halt: vs last pre-today equity snapshot for this book.
    day_start = _day_start_equity(market, shadow=shadow)
    if day_start is not None and daily_loss_halt(
            day_start, equity, max_daily_loss_pct=RISK.max_daily_loss_pct):
        return reject("daily_loss_halt")
    curve = equity_curve(market, shadow=shadow)
    dd = drawdown_state([e for _, e in curve],
                        halt_pct=RISK.max_drawdown_halt_pct,
                        reset_pct=RISK.drawdown_reset_pct,
                        dates=[ts for ts, _ in curve],
                        rebase_after_days=RISK.drawdown_rebase_days)
    if dd["halted"]:
        return reject("drawdown_halt")
    from .models import idempotency_key
    key = idempotency_key(market, sig.get("signal_date")
                          or datetime.date.today().isoformat(),
                          sig["ticker"])
    # Shadow and real are separate books: same ticker/day may exist in
    # both, never twice in the same book.
    book_key = key + (":shadow" if shadow else "")
    c = _db(market)
    if c.execute("SELECT 1 FROM positions WHERE idem_key=?",
                 (book_key,)).fetchone():
        c.close()
        return reject("duplicate_idempotency_key")
    cost_amount = round(sizing.position_value * fee_rt, 2)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    delayed = 1 if (sig.get("price_source") == "yahoo_1m" and
                    (market == "IN" or (sig.get("quote_age_seconds") if _finite(sig.get("quote_age_seconds")) else 0) > 120)) else 0
    variant = sig.get("exit_variant") or EXIT.variant
    c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,stop_loss,"
              "opened,shadow,idem_key,price_source,quote_time,atr,trail_only,"
              "signal_entry,cost_amount,adtv,slippage,fill_time,fill_source,"
              "delayed_flag,initial_stop,initial_qty,partial_done,partial_pnl,"
              "exit_variant) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sig["ticker"], sector, sizing.quantity, fill_entry,
               sig["target"], sig["stop_loss"],
               datetime.datetime.now().isoformat(), 1 if shadow else 0,
               book_key, sig.get("price_source"), sig.get("quote_time"),
               sig.get("atr") if _finite(sig.get("atr")) and sig["atr"] > 0 else None, 1 if variant == "trail_only" else 0,
               sig["entry"], cost_amount, sig.get("adtv"), slip, now,
               sig.get("fill_source") or sig.get("price_source")
               or "signal_quote", delayed,
               sig["stop_loss"], sizing.quantity, 0, 0.0, variant))
    c.commit(); c.close()
    return {"opened": True, "shadow": shadow, "qty": sizing.quantity,
            "value": sizing.position_value, "risk": sizing.risk_amount,
            "fill_entry": fill_entry, "cost_amount": cost_amount,
            "slippage": slip, "exit_variant": variant,
            "fill_time": now, "delayed_flag": bool(delayed)}

def pending_entries(market, status="pending"):
    c = _db(market)
    rows = c.execute("SELECT idem_key,ticker,signal_date,sector,status,"
                     "filled_date,result FROM pending_entries "
                     "WHERE market=? AND status=? ORDER BY id",
                     (market, status)).fetchall()
    c.close()
    return [{"idem_key": r[0], "ticker": r[1], "signal_date": r[2],
             "sector": r[3], "status": r[4], "filled_date": r[5],
             "result": r[6]} for r in rows]

def process_pending_entries(market, bars, prices=None, returns_map=None):
    """Fill queued signals at first daily bar AFTER signal_date:
    entry = bar open + ADTV slippage (in consider_signal), levels
    recomputed at fill from signal ATR/support/resistance, clamps
    applied at fill (backtest equity-sim parity). bars:
    {ticker: {date, open, high, low, close}}. Returns outcomes."""
    from .execution import trader_levels
    c = _db(market)
    rows = c.execute("SELECT id,signal_date,sector,sig_json FROM "
                     "pending_entries WHERE market=? AND "
                     "status='pending' ORDER BY id", (market,)).fetchall()
    c.close()
    out = []
    for pid, sdate, sector, sig_json in rows:
        sig = json.loads(sig_json)
        bar = (bars or {}).get(sig["ticker"])
        if not bar or str(bar.get("date", ""))[:10] <= str(sdate)[:10]:
            continue  # no later bar yet: stays pending, never same-day
        fill_sig = {**sig, "fill_timing": "immediate",
                    "signal_entry": sig["entry"], "entry": float(bar["open"]),
                    "price_source": "next_open",
                    "fill_source": "next_open",
                    "quote_time": str(bar["date"])[:10],
                    "quote_age_seconds": 0}
        if sig.get("atr") and sig.get("support") and sig.get("resistance"):
            stop, target, _ = trader_levels(fill_sig["entry"], sig["atr"],
                                            sig["support"],
                                            sig["resistance"])
            fill_sig["stop_loss"], fill_sig["target"] = stop, target
        res = consider_signal(fill_sig, sector=sector, prices=prices,
                              returns_map=returns_map)
        status = "filled" if res.get("opened") else "rejected"
        c = _db(market)
        c.execute("UPDATE pending_entries SET status=?,filled_date=?,"
                  "result=? WHERE id=?",
                  (status, str(bar["date"])[:10],
                   json.dumps(res, default=str), pid))
        c.commit(); c.close()
        out.append({"ticker": sig["ticker"], "status": status,
                    "fill_date": str(bar["date"])[:10], **res})
    return out

def close_position(market, pos_id, raw_exit_price, reason, qty_to_close=None):
    """Close (or partially close) at slipped fill; net P&L deducts
    round-trip fees/FX allocated pro-rata. Stored ADTV slippage bucket
    is reused. Returns net P&L for the closed quantity."""
    # Fail closed: a NaN exit price previously CLOSED the position
    # with net_pnl=NaN, poisoning realised/cash/equity forever; inf/
    # negative/bool/string prices faked P&L. Corrupt price/qty leaves
    # the position open and returns None.
    if market not in MARKETS or not _finite(raw_exit_price) \
            or raw_exit_price <= 0:
        return None
    if qty_to_close is not None and not _finite(qty_to_close):
        return None
    c = _db(market)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    sel = "qty,entry,cost_amount,ticker,shadow,idem_key"
    if "slippage" in cols: sel += ",slippage,partial_pnl"
    row = c.execute(f"SELECT {sel} FROM positions WHERE id=? AND status='open'",
                    (pos_id,)).fetchone()
    if not row:
        c.close(); return None
    qty, entry, cost, ticker, shadow, idem = row[:6]
    if not _finite(qty) or qty <= 0 or not _finite(entry) or entry <= 0:
        c.close(); return None  # corrupt stored row: never book P&L
    if cost is not None and not _finite(cost):
        cost = None  # recompute from entry below
    stored_slip = row[6] if len(row) > 6 else None
    partial_pnl = row[7] if len(row) > 7 and _finite(row[7]) else 0
    slip, fee_rt = _costs(market, stored_slippage=stored_slip)
    close_qty = qty if qty_to_close is None else max(1, min(qty, int(qty_to_close)))
    exit_fill = round(raw_exit_price * (1 - slip), 4)
    if cost is None:
        cost = round(qty * entry * fee_rt, 2)
    alloc_cost = round(cost * close_qty / qty, 2) if qty else cost
    net = round(close_qty * (exit_fill - entry) - alloc_cost, 2)
    if close_qty < qty:
        # Partial booking: realise alloc P&L, shrink position, keep the
        # remainder's share of fees for its eventual exit.
        c.execute("UPDATE positions SET qty=?,cost_amount=?,partial_done=1,"
                  "partial_pnl=? WHERE id=?",
                  (qty - close_qty, round(cost - alloc_cost, 2),
                   round(partial_pnl + net, 2), pos_id))
        c.commit(); c.close()
        return net
    net_total = round(net + partial_pnl, 2)
    c.execute("UPDATE positions SET status='closed',exit=?,closed=?,"
              "reason=?,cost_amount=?,net_pnl=? WHERE id=?",
              (exit_fill, datetime.datetime.now().isoformat(), reason,
               cost, net_total, pos_id))
    c.commit(); c.close()
    try:
        from .paper import sync_signal_outcomes
        sync_signal_outcomes()
    except Exception:
        pass
    return net_total

def _bars_held(opened, today=None):
    try:
        start = datetime.date.fromisoformat(str(opened)[:10])
    except Exception:
        return 0
    end = today or datetime.date.today()
    days, d = 0, start
    while d < end:
        d += datetime.timedelta(days=1)
        if d.weekday() < 5:
            days += 1
    return days

def check_exits(market, prices, contexts=None):
    """Shared execution contract (core/execution.py): daily-bar OHLC
    exits, stop-first, gap-through=min(open,stop), same cadence as
    backtest. contexts[ticker] may carry bar={open,high,low,close}
    (run.py supplies latest daily bar); without it the snapshot price
    becomes a labelled degenerate bar. Thesis red-flag/news remains
    paper-only (Book B overlay, no PIT archive)."""
    from .execution import evaluate_exit_bar, snapshot_bar
    contexts = contexts or {}
    closed = []
    for shadow in (False, True):
        for p in open_positions(market, shadow=shadow):
            ctx = contexts.get(p["ticker"]) or {}
            bar = ctx.get("bar")
            if bar is None:
                price = prices.get(p["ticker"], ctx.get("close"))
                if price is None:
                    continue
                bar = snapshot_bar(price)
            variant = p.get("exit_variant") or ("trail_only" if p.get("trail_only") else EXIT.variant)
            bars = ctx.get("bars_held", _bars_held(p["opened"]))
            dec = evaluate_exit_bar(
                {"entry": p["entry"], "stop_loss": p["stop_loss"],
                 "initial_stop": p.get("initial_stop") or p["stop_loss"],
                 "target": p["target"], "atr": p.get("atr"),
                 "variant": variant, "partial_done": p.get("partial_done")},
                bar,
                {"bars_held": bars, "ema50": ctx.get("ema50"),
                 "red_flags": ctx.get("red_flags"),
                 "news_impact": ctx.get("news_impact")})
            act = dec["action"]
            if act == "partial_target" and p["qty"] >= 2:
                part_qty = max(1, int(p["qty"] * EXIT.partial_frac))
                close_position(market, p["id"], dec["raw_price"],
                               "partial_target", qty_to_close=part_qty)
                new_stop = dec["new_stop"]
                if p.get("atr"):
                    new_stop = max(new_stop, bar["close"]
                                   - EXIT.partial_trail_atr * p["atr"])
                c = _db(market)
                c.execute("UPDATE positions SET stop_loss=? WHERE id=?",
                          (new_stop, p["id"])); c.commit(); c.close()
                closed.append((p["ticker"], "partial_target", shadow))
                continue
            if act not in ("none", "partial_target"):
                close_position(market, p["id"], dec["raw_price"], act)
                closed.append((p["ticker"], act, shadow)); continue
            new_stop = dec.get("new_stop", p["stop_loss"])
            if act == "partial_target" and p.get("atr"):
                # qty<2 cannot partial-book whole shares; trail only.
                new_stop = max(p["stop_loss"], bar["close"]
                               - TRAIL_ATR * p["atr"])
            if new_stop > p["stop_loss"]:
                c = _db(market)
                c.execute("UPDATE positions SET stop_loss=? WHERE id=?",
                          (new_stop, p["id"])); c.commit(); c.close()
    return closed

def mark_to_market(market, prices, note="", shadow=False):
    """Equity at net liquidation value: holdings marked at slipped
    exit price minus accrued round-trip fees/FX."""
    _, fee_rt = _costs(market)
    positions = open_positions(market, shadow=shadow)
    holdings_value = 0.0
    for p in positions:
        price = prices.get(p["ticker"], p["entry"])
        cost = p.get("cost_amount")
        if cost is None:
            cost = p["qty"] * p["entry"] * fee_rt
        slip, _ = _costs(market, adtv=p.get("adtv"),
                         stored_slippage=p.get("slippage"))
        holdings_value += p["qty"] * price * (1 - slip) - cost
    c_now = cash(market, shadow=shadow)
    equity = round(c_now + holdings_value, 2)
    return {"market": market, "shadow": shadow, "equity": equity,
            "cash": c_now, "holdings_value": round(holdings_value, 2),
            "open_positions": len(positions),
            "pnl_pct": round((equity / CAPITAL[market] - 1) * 100, 2)}

def snapshot_equity(market, prices, note="eod", shadow=False):
    """Idempotent per calendar day per book: re-runs update today's row."""
    mtm = mark_to_market(market, prices, shadow=shadow)
    table = "shadow_equity" if shadow else "equity"
    today = datetime.date.today().isoformat()
    now = datetime.datetime.now().isoformat()
    c = _db(market)
    row = c.execute(f"SELECT id FROM {table} WHERE substr(ts,1,10)=? "
                    "ORDER BY id DESC LIMIT 1", (today,)).fetchone()
    if row:
        c.execute(f"UPDATE {table} SET ts=?,equity=?,cash=?,note=? WHERE id=?",
                  (now, mtm["equity"], mtm["cash"], note, row[0]))
    else:
        c.execute(f"INSERT INTO {table}(ts,equity,cash,note) VALUES(?,?,?,?)",
                  (now, mtm["equity"], mtm["cash"], note))
    c.commit(); c.close()
    return mtm

def equity_curve(market, shadow=False):
    table = "shadow_equity" if shadow else "equity"
    c = _db(market)
    rows = c.execute(f"SELECT ts,equity FROM {table} ORDER BY id").fetchall()
    c.close(); return rows

def shadow_report(market, prices):
    """Net-of-cost P&L of vetoed signals, to audit veto value."""
    _, fee_rt = _costs(market)
    out = []
    for p in open_positions(market, shadow=True):
        price = prices.get(p["ticker"], p["entry"])
        cost = p.get("cost_amount")
        if cost is None:
            cost = p["qty"] * p["entry"] * fee_rt
        slip, _ = _costs(market, adtv=p.get("adtv"),
                         stored_slippage=p.get("slippage"))
        net = p["qty"] * (price * (1 - slip) - p["entry"]) - cost
        out.append({"ticker": p["ticker"], "entry": p["entry"],
                    "price": price,
                    "pnl_pct": round(net / (p["qty"] * p["entry"]) * 100, 2)
                    if p["qty"] * p["entry"] else 0.0})
    c = _db(market)
    closed = c.execute("SELECT ticker,qty,entry,exit,reason,net_pnl,cost_amount "
                       "FROM positions WHERE status='closed' AND shadow=1").fetchall()
    c.close()
    closed_out = []
    for t, q, e, x, r, net, cost in closed:
        if net is None and x is not None:
            net = q * (x - e) - (cost if cost is not None else q * e * fee_rt)
        closed_out.append({"ticker": t,
                           "pnl_pct": round(net / (q * e) * 100, 2)
                           if q and e and net is not None else None,
                           "reason": r})
    return {"open_shadow": out, "closed_shadow": closed_out}
