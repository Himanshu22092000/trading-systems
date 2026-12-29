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
from config import MARKETS, RISK
from .risk import (position_size, exposure_check, drawdown_state,
                   daily_risk_budget, correlation_check,
                   cooldown_check, stoploss_guard, daily_loss_halt)

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
CAPITAL = {k: v.virtual_capital for k, v in MARKETS.items()}
TRAIL_ATR = RISK.trail_atr  # keep in sync with backtest default

_POSITION_COLS = (("idem_key", "TEXT"), ("price_source", "TEXT"),
                  ("quote_time", "TEXT"), ("atr", "REAL"),
                  ("trail_only", "INT"), ("signal_entry", "REAL"),
                  ("cost_amount", "REAL"), ("net_pnl", "REAL"))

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

def _costs(market):
    m = MARKETS[market]
    return m.slippage, m.fee_round_trip + m.fx_round_trip

def open_positions(market, shadow=False):
    c = _db(market)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    extra = [col for col in ("atr", "trail_only", "signal_entry",
                             "cost_amount", "idem_key") if col in cols]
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
    spent = sum(p["qty"] * p["entry"]
                for p in open_positions(market, shadow=shadow))
    return round(CAPITAL[market] - spent + _realised(market, shadow), 2)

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
    market = sig["market"]
    shadow = (sig["action"] != "BUY" and bool(sig.get("veto_reasons"))
              and sig.get("confidence", 100) >= 50)
    def reject(reason):
        if sig["action"] == "BUY" or shadow:
            _log_rejection(market, sig, shadow, reason)
        return {"opened": False, "reason": reason, "shadow": shadow}
    if sig["action"] != "BUY" and not shadow:
        return {"opened": False, "reason": "not_a_buy"}
    if sig.get("turbulence_blocked"):
        return reject("turbulence_stress_gate")
    if sig.get("regime_blocked"):
        return reject(f"regime_gate:{sig.get('regime') or 'unknown'}")
    slip, fee_rt = _costs(market)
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
    dd = drawdown_state([e for _, e in equity_curve(market, shadow=shadow)],
                        halt_pct=RISK.max_drawdown_halt_pct,
                        reset_pct=RISK.drawdown_reset_pct)
    if dd["halted"]:
        return reject("drawdown_halt")
    from .models import idempotency_key
    key = idempotency_key(market, datetime.date.today().isoformat(),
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
    c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,stop_loss,"
              "opened,shadow,idem_key,price_source,quote_time,atr,trail_only,"
              "signal_entry,cost_amount) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sig["ticker"], sector, sizing.quantity, fill_entry,
               sig["target"], sig["stop_loss"],
               datetime.datetime.now().isoformat(), 1 if shadow else 0,
               book_key, sig.get("price_source"), sig.get("quote_time"),
               sig.get("atr"), 1 if sig.get("trail_only") else 0,
               sig["entry"], cost_amount))
    c.commit(); c.close()
    return {"opened": True, "shadow": shadow, "qty": sizing.quantity,
            "value": sizing.position_value, "risk": sizing.risk_amount,
            "fill_entry": fill_entry, "cost_amount": cost_amount}

def close_position(market, pos_id, raw_exit_price, reason):
    """Close at slipped fill; net P&L deducts round-trip fees/FX.
    Returns net P&L (or None if position not found/open)."""
    slip, fee_rt = _costs(market)
    c = _db(market)
    row = c.execute("SELECT qty,entry,cost_amount,ticker,shadow,idem_key "
                    "FROM positions WHERE id=? AND status='open'",
                    (pos_id,)).fetchone()
    if not row:
        c.close(); return None
    qty, entry, cost, ticker, shadow, idem = row
    exit_fill = round(raw_exit_price * (1 - slip), 4)
    if cost is None:
        cost = round(qty * entry * fee_rt, 2)
    net = round(qty * (exit_fill - entry) - cost, 2)
    c.execute("UPDATE positions SET status='closed',exit=?,closed=?,"
              "reason=?,cost_amount=?,net_pnl=? WHERE id=?",
              (exit_fill, datetime.datetime.now().isoformat(), reason,
               cost, net, pos_id))
    c.commit(); c.close()
    # Signal outcome sync (paper.db): closed_win/loss/expired.
    try:
        from .paper import sync_signal_outcomes
        sync_signal_outcomes()
    except Exception:
        pass
    return net

def check_exits(market, prices):
    """Close paper positions whose stop/target was hit at latest price.
    Stop checked first (conservative, same-bar rule). Fills are slipped
    and net of fees via close_position."""
    closed = []
    for shadow in (False, True):
        for p in open_positions(market, shadow=shadow):
            price = prices.get(p["ticker"])
            if price is None:
                continue
            if price <= p["stop_loss"]:
                # Gap-down: raw fill at actual lower price, then slippage
                close_position(market, p["id"],
                               min(price, p["stop_loss"]), "stop")
                closed.append((p["ticker"], "stop", shadow))
            elif (not p.get("trail_only")) and price >= p["target"]:
                close_position(market, p["id"], p["target"], "target")
                closed.append((p["ticker"], "target", shadow))
            elif p.get("atr"):
                new_stop = max(p["stop_loss"], price - TRAIL_ATR * p["atr"])
                if new_stop > p["stop_loss"]:
                    c = _db(market)
                    c.execute("UPDATE positions SET stop_loss=? WHERE id=?",
                              (new_stop, p["id"])); c.commit(); c.close()
    return closed

def mark_to_market(market, prices, note="", shadow=False):
    """Equity at net liquidation value: holdings marked at slipped
    exit price minus accrued round-trip fees/FX."""
    slip, fee_rt = _costs(market)
    positions = open_positions(market, shadow=shadow)
    holdings_value = 0.0
    for p in positions:
        price = prices.get(p["ticker"], p["entry"])
        cost = p.get("cost_amount")
        if cost is None:
            cost = p["qty"] * p["entry"] * fee_rt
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
    slip, fee_rt = _costs(market)
    out = []
    for p in open_positions(market, shadow=True):
        price = prices.get(p["ticker"], p["entry"])
        cost = p.get("cost_amount")
        if cost is None:
            cost = p["qty"] * p["entry"] * fee_rt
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
