"""Paper portfolio (Freqtrade dry-run discipline): virtual money, real rules.

India Rs10,00,000 / US $10,000. Positions open only from BUY signals that
passed the veto; vetoed BUYs are tracked as a shadow book so we can measure
whether the veto helps or hurts. EOD mark-to-market snapshots build the
equity curve used by the drawdown halt. SQLite, separate file per market.
"""
import os, sqlite3, datetime, json
from .risk import (position_size, exposure_check, drawdown_state,
                   daily_risk_budget)

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
CAPITAL = {"IN": 1_000_000.0, "US": 10_000.0}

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
    """)
    return c

def open_positions(market, shadow=False):
    c = _db(market)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    atr_col = ",atr" if "atr" in cols else ""
    rows = c.execute(f"SELECT id,ticker,sector,qty,entry,target,stop_loss,opened{atr_col} "
                     "FROM positions WHERE status='open' AND shadow=?",
                     (1 if shadow else 0,)).fetchall(); c.close()
    keys = ["id", "ticker", "sector", "qty", "entry", "target", "stop_loss", "opened"] + (["atr"] if atr_col else [])
    return [dict(zip(keys, r)) for r in rows]

def cash(market):
    spent = sum(p["qty"] * p["entry"] for p in open_positions(market))
    realised = _realised(market)
    return round(CAPITAL[market] - spent + realised, 2)

def _realised(market):
    c = _db(market)
    rows = c.execute("SELECT qty,entry,exit FROM positions "
                     "WHERE status='closed' AND shadow=0").fetchall(); c.close()
    return sum(q * (x - e) for q, e, x in rows)

def consider_signal(sig, sector=None, prices=None):
    """Apply runtime clamps to a signal; open a paper (or shadow) position.
    Returns dict describing what happened. Never places a real order."""
    market = sig["market"]
    shadow = (sig["action"] != "BUY" and bool(sig.get("veto_reasons"))
              and sig.get("confidence", 100) >= 50)
    if sig["action"] != "BUY" and not shadow:
        return {"opened": False, "reason": "not_a_buy"}
    equity = mark_to_market(market, prices or {})["equity"]
    sizing = position_size(equity, sig["entry"], sig["stop_loss"])
    if not sizing.allowed:
        return {"opened": False, "reason": ";".join(sizing.reasons)}
    held = [{"ticker": p["ticker"], "sector": p["sector"],
             "value": p["qty"] * p["entry"]} for p in open_positions(market)]
    if any(p["ticker"] == sig["ticker"] for p in held) and not shadow:
        return {"opened": False, "reason": "already_held"}
    reasons = [] if shadow else exposure_check(
        held, equity, sizing.position_value, sector)
    if not shadow and not reasons:
        today = datetime.date.today().isoformat()
        c = _db(market)
        rows = c.execute("SELECT qty,entry,stop_loss FROM positions "
                         "WHERE shadow=0 AND opened LIKE ?",
                         (today + "%",)).fetchall(); c.close()
        opened_today = [q * (e - sl) for q, e, sl in rows]
        reasons = daily_risk_budget(opened_today, equity,
                                    sizing.risk_amount)
    if reasons:
        return {"opened": False, "reason": ";".join(reasons)}
    dd = drawdown_state([e for _, e in equity_curve(market)])
    if dd["halted"] and not shadow:
        return {"opened": False, "reason": "drawdown_halt"}
    # Idempotency: same market+date+symbol+version never enters twice,
    # so cron retries/double-runs reconcile instead of double-entering.
    from .models import idempotency_key
    key = idempotency_key(market, datetime.date.today().isoformat(),
                          sig["ticker"])
    c = _db(market)
    cols = [r[1] for r in c.execute("PRAGMA table_info(positions)")]
    for col in ("idem_key", "price_source", "quote_time", "atr"):
        if col not in cols:
            c.execute(f"ALTER TABLE positions ADD COLUMN {col} "
                      f"{'REAL' if col == 'atr' else 'TEXT'}")
    if c.execute("SELECT 1 FROM positions WHERE idem_key=?",
                 (key,)).fetchone():
        c.close()
        return {"opened": False, "reason": "duplicate_idempotency_key"}
    # Paper fill price = the signal's entry, whether live quote or
    # labelled daily close; provenance stored, idempotency unchanged.
    c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,stop_loss,"
              "opened,shadow,idem_key,price_source,quote_time,atr) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (sig["ticker"], sector, sizing.quantity, sig["entry"],
               sig["target"], sig["stop_loss"],
               datetime.datetime.now().isoformat(), 1 if shadow else 0, key,
               sig.get("price_source"), sig.get("quote_time"),
               sig.get("atr")))
    c.commit(); c.close()
    return {"opened": True, "shadow": shadow, "qty": sizing.quantity,
            "value": sizing.position_value, "risk": sizing.risk_amount}

def close_position(market, pos_id, exit_price, reason):
    c = _db(market)
    c.execute("UPDATE positions SET status='closed',exit=?,closed=?,reason=? "
              "WHERE id=?", (exit_price, datetime.datetime.now().isoformat(),
                             reason, pos_id))
    c.commit(); c.close()

def check_exits(market, prices):
    """Close paper positions whose stop/target was hit at latest price.
    Stop checked first (conservative, same-bar rule)."""
    closed = []
    for shadow in (False, True):
        for p in open_positions(market, shadow=shadow):
            price = prices.get(p["ticker"])
            if price is None:
                continue
            if price <= p["stop_loss"]:
                close_position(market, p["id"], p["stop_loss"], "stop")
                closed.append((p["ticker"], "stop", shadow))
            elif price >= p["target"]:
                close_position(market, p["id"], p["target"], "target")
                closed.append((p["ticker"], "target", shadow))
            elif p.get("atr"):
                # 3ATR trailing stop (backtest v2 evidence: wider trail
                # raised PF in both markets; paper must match backtest)
                new_stop = max(p["stop_loss"], price - 3 * p["atr"])
                if new_stop > p["stop_loss"]:
                    c = _db(market)
                    c.execute("UPDATE positions SET stop_loss=? WHERE id=?",
                              (new_stop, p["id"])); c.commit(); c.close()
    return closed

def mark_to_market(market, prices, note=""):
    positions = open_positions(market)
    holdings_value = sum(p["qty"] * prices.get(p["ticker"], p["entry"])
                         for p in positions)
    equity = round(cash(market) + holdings_value, 2)
    return {"market": market, "equity": equity, "cash": cash(market),
            "holdings_value": round(holdings_value, 2),
            "open_positions": len(positions),
            "pnl_pct": round((equity / CAPITAL[market] - 1) * 100, 2)}

def snapshot_equity(market, prices, note="eod"):
    mtm = mark_to_market(market, prices)
    c = _db(market)
    c.execute("INSERT INTO equity(ts,equity,cash,note) VALUES(?,?,?,?)",
              (datetime.datetime.now().isoformat(), mtm["equity"],
               mtm["cash"], note))
    c.commit(); c.close()
    return mtm

def equity_curve(market):
    c = _db(market)
    rows = c.execute("SELECT ts,equity FROM equity ORDER BY id").fetchall()
    c.close(); return rows

def shadow_report(market, prices):
    """P&L of vetoed signals, to audit whether the veto adds value."""
    out = []
    for p in open_positions(market, shadow=True):
        price = prices.get(p["ticker"], p["entry"])
        out.append({"ticker": p["ticker"], "entry": p["entry"], "price": price,
                    "pnl_pct": round((price / p["entry"] - 1) * 100, 2)})
    c = _db(market)
    closed = c.execute("SELECT ticker,qty,entry,exit,reason FROM positions "
                       "WHERE status='closed' AND shadow=1").fetchall(); c.close()
    return {"open_shadow": out,
            "closed_shadow": [{"ticker": t, "pnl_pct": round((x/e-1)*100, 2),
                               "reason": r} for t, q, e, x, r in closed]}
