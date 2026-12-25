"""Paper portfolio (Freqtrade dry-run discipline): virtual money, real rules.

India Rs10,00,000 / US $10,000. Positions open only from BUY signals that
passed the veto; vetoed BUYs are tracked as a shadow book so we can measure
whether the veto helps or hurts. EOD mark-to-market snapshots build the
equity curve used by the drawdown halt. SQLite, separate file per market.
"""
import os, sqlite3, datetime, json
from .risk import (position_size, exposure_check, drawdown_state,
                   daily_risk_budget, correlation_check,
                   cooldown_check, stoploss_guard)

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
CAPITAL = {"IN": 1_000_000.0, "US": 10_000.0}
TRAIL_ATR = 4.0  # merged v3; keep in sync with backtest default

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
    extra = [col for col in ("atr", "trail_only") if col in cols]
    extra_sql = ("," + ",".join(extra)) if extra else ""
    rows = c.execute(f"SELECT id,ticker,sector,qty,entry,target,stop_loss,opened{extra_sql} "
                     "FROM positions WHERE status='open' AND shadow=?",
                     (1 if shadow else 0,)).fetchall(); c.close()
    keys = ["id", "ticker", "sector", "qty", "entry", "target", "stop_loss", "opened"] + extra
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

def consider_signal(sig, sector=None, prices=None, returns_map=None):
    """Apply runtime clamps to a signal; open a paper (or shadow) position.
    Returns dict describing what happened. Never places a real order."""
    market = sig["market"]
    shadow = (sig["action"] != "BUY" and bool(sig.get("veto_reasons"))
              and sig.get("confidence", 100) >= 50)
    if sig["action"] != "BUY" and not shadow:
        return {"opened": False, "reason": "not_a_buy"}
    if not shadow and sig.get("turbulence_blocked"):
        return {"opened": False, "reason": "turbulence_stress_gate"}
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
                         (today + "%",)).fetchall()
        stop_rows = c.execute("SELECT ticker,closed FROM positions "
                              "WHERE shadow=0 AND status='closed' AND reason='stop'").fetchall()
        c.close()
        opened_today = [q * (e - sl) for q, e, sl in rows]
        reasons = daily_risk_budget(opened_today, equity,
                                    sizing.risk_amount)
        if not reasons and stop_rows:
            stops = [{"ticker": tk, "closed_date": cd} for tk, cd in stop_rows]
            reasons = (cooldown_check(stops, sig["ticker"], today)
                       or stoploss_guard(stops, today))
    if not shadow and not reasons and returns_map and sig["ticker"] in returns_map:
        held_rets = {p["ticker"]: returns_map[p["ticker"]]
                     for p in held if p["ticker"] in returns_map}
        if held_rets:
            reasons, _ = correlation_check(returns_map[sig["ticker"]], held_rets)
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
    for col, ctype in (("idem_key", "TEXT"), ("price_source", "TEXT"),
                       ("quote_time", "TEXT"), ("atr", "REAL"),
                       ("trail_only", "INT")):
        if col not in cols:
            c.execute(f"ALTER TABLE positions ADD COLUMN {col} {ctype}")
    if c.execute("SELECT 1 FROM positions WHERE idem_key=?",
                 (key,)).fetchone():
        c.close()
        return {"opened": False, "reason": "duplicate_idempotency_key"}
    # Paper fill price = the signal's entry, whether live quote or
    # labelled daily close; provenance stored, idempotency unchanged.
    c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,stop_loss,"
              "opened,shadow,idem_key,price_source,quote_time,atr,trail_only) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sig["ticker"], sector, sizing.quantity, sig["entry"],
               sig["target"], sig["stop_loss"],
               datetime.datetime.now().isoformat(), 1 if shadow else 0, key,
               sig.get("price_source"), sig.get("quote_time"),
               sig.get("atr"), 1 if sig.get("trail_only") else 0))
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
                # Gap-down fill realism: fill at actual lower price, never above market
                close_position(market, p["id"], min(price, p["stop_loss"]), "stop")
                closed.append((p["ticker"], "stop", shadow))
            elif (not p.get("trail_only")) and price >= p["target"]:
                close_position(market, p["id"], p["target"], "target")
                closed.append((p["ticker"], "target", shadow))
            elif p.get("atr"):
                # Trailing stop width = merged v3 (PR#1 3.5ATR uncapped
                # vs local 4ATR; width chosen by merged 5y backtest,
                # docs/BACKTEST.md). Paper must match backtest default.
                new_stop = max(p["stop_loss"], price - TRAIL_ATR * p["atr"])
                if new_stop > p["stop_loss"]:
                    c = _db(market)
                    c.execute("UPDATE positions SET stop_loss=? WHERE id=?",
                              (new_stop, p["id"])); c.commit(); c.close()
    return closed

def mark_to_market(market, prices, note=""):
    positions = open_positions(market)
    holdings_value = sum(p["qty"] * prices.get(p["ticker"], p["entry"])
                         for p in positions)
    c_now = cash(market)
    equity = round(c_now + holdings_value, 2)
    return {"market": market, "equity": equity, "cash": c_now,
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
