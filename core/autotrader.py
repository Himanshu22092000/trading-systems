"""Autonomous paper trader: dummy money only, no broker/INDmoney orders.

Cycle = existing scan (signals+news+fundamentals+veto+risk clamps,
exits before entries, pending next-open fills, costs/slippage) then
paper exit check, then daily P&L report. INDmoney MCP has no Practice/
order tool (verified 1 Jan 2027 tool list), so this engine is the
source of truth; never fake INDmoney practice trades.
Self-improvement: grade only. No parameter change until >=20 closed
per market AND repeated evidence (anti-overfit / Phase 4 gate).
"""
import datetime, json, math, os, sqlite3
from config import MARKETS, RISK
DATA = os.path.join(os.path.dirname(__file__), "..", "data")
MAX_TRADE_RISK_PCT = 3.0  # user cap; engine sizes at RISK.risk_per_trade_pct (1%)

def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

def _valid_day(day):
    if day is None:
        return (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    # Strict ISO calendar date only: rejects path traversal ("../../x"),
    # non-strings and impossible dates before day reaches a filename/query.
    if not isinstance(day, str) or len(day) != 10:
        raise ValueError(f"invalid day: {day!r}")
    return datetime.date.fromisoformat(day).isoformat()

def _rows(market, q, args=()):
    path = os.path.join(DATA, f"paper_{market.lower()}.db")
    if not os.path.exists(path):
        return []
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    try: return [dict(r) for r in c.execute(q, args)]
    except sqlite3.Error:
        return []  # corrupt/missing table: report abstains, never crashes
    finally: c.close()

def market_report(market, day=None):
    if market not in ("IN", "US"):
        raise ValueError(market)
    day = _valid_day(day)
    cap = MARKETS[market].virtual_capital
    opened = _rows(market, "SELECT ticker,qty,entry,stop_loss,target,opened,reason FROM positions WHERE shadow=0 AND date(opened)=?", (day,))
    closed = _rows(market, "SELECT ticker,qty,entry,exit,net_pnl,reason,closed FROM positions WHERE shadow=0 AND status='closed' AND date(closed)=?", (day,))
    open_pos = _rows(market, "SELECT ticker,qty,entry,stop_loss,target,opened FROM positions WHERE shadow=0 AND status='open'")
    all_closed = _rows(market, "SELECT net_pnl,reason FROM positions WHERE shadow=0 AND status='closed'")
    eq = _rows(market, "SELECT ts,equity,cash FROM equity ORDER BY ts DESC LIMIT 2")
    # Corrupt DB values (text/NaN/inf/bool in REAL columns) never crash the
    # report, never count as a win/P&L, and unknown open risk fails closed
    # as a breach flag rather than silently passing the 3% cap check.
    valid_closed = [r for r in all_closed if _finite(r.get("net_pnl"))]
    wins = [r for r in valid_closed if r["net_pnl"] > 0]
    def _risk_breach(p):
        qty, entry, stop = p.get("qty"), p.get("entry"), p.get("stop_loss")
        if not (_finite(qty) and _finite(entry)) or (stop is not None and not _finite(stop)):
            return True
        return qty * max(0, entry - (stop if stop is not None else entry)) > cap * MAX_TRADE_RISK_PCT / 100
    risk_breaches = [p.get("ticker") for p in open_pos if _risk_breach(p)]
    equity = eq[0].get("equity") if eq else None
    if not _finite(equity):
        equity = cap
    return {"market": market, "day": day, "currency": MARKETS[market].currency,
            "capital": cap, "equity": equity,
            "pnl_pct": round((equity / cap - 1) * 100, 2),
            "opened_yesterday": opened, "closed_yesterday": closed,
            "realised_yesterday": round(sum(r["net_pnl"] for r in closed if _finite(r.get("net_pnl"))), 2),
            "open_positions": open_pos, "closed_total": len(all_closed),
            "win_rate_pct": round(len(wins) / len(valid_closed) * 100, 1) if valid_closed else None,
            "realised_total": round(sum(r["net_pnl"] for r in valid_closed), 2),
            "risk_breaches_over_3pct": risk_breaches,
            "grade": ("insufficient sample: no parameter change" if len(all_closed) < 20
                      else "review vs buy-hold net costs; change only on repeated evidence")}

def daily_report(day=None, write=True):
    rep = {"generated": datetime.datetime.now().isoformat(timespec="seconds"),
           "paper_only": True, "indmoney_practice_api": False,
           "markets": [market_report(m, day) for m in ("IN", "US")],
           "phase4_gate": "phase4 FAIL until gate + 20 closed/market forward paper pass; not profitable claim"}
    lines = [f"# Paper Trader Daily Report — {rep['markets'][0]['day']} (yesterday)",
             "Dummy money only. No real/INDmoney orders. Costs+slippage included.", ""]
    for m in rep["markets"]:
        lines += [f"## {m['market']} equity {m['currency']}{m['equity']:,.2f} ({m['pnl_pct']:+.2f}%)",
                  f"Opened: {[(p['ticker'],p['qty'],p['entry']) for p in m['opened_yesterday']] or 'none'}",
                  f"Closed: {[(p['ticker'],p['reason'],p['net_pnl']) for p in m['closed_yesterday']] or 'none'} | realised yesterday {m['realised_yesterday']}",
                  f"Open ({len(m['open_positions'])}): {[(p['ticker'],p['qty'],p['entry'],p['stop_loss'],p['target']) for p in m['open_positions']]}",
                  f"Closed total {m['closed_total']} win% {m['win_rate_pct']} realised total {m['realised_total']} | risk>3%: {m['risk_breaches_over_3pct'] or 'none'}",
                  f"Grade: {m['grade']}", ""]
    try:
        from core.mirrors import status_lines
        lines += status_lines() + [""]
    except Exception as e:
        lines += [f"Mirrors: status unavailable ({e})", ""]
    lines.append(rep["phase4_gate"])
    md = "\n".join(lines)
    if write is True:
        d = os.path.join(DATA, "reports"); os.makedirs(d, exist_ok=True)
        base = os.path.join(d, f"paper-{rep['markets'][0]['day']}")
        open(base + ".md", "w").write(md)
        json.dump(rep, open(base + ".json", "w"), indent=1)
        open(os.path.join(d, "latest.md"), "w").write(md)
    return rep, md

def cycle(market):
    """One autonomous cycle: scan+entries/exits, exit check, report."""
    if market not in ("IN", "US"): raise ValueError(market)
    import run as _run  # repo root on sys.path via run.py invocation
    _run.cmd_scan(market)
    _run.cmd_paper(market)
    # Visible mirrors: US -> Alpaca paper sync (dry-run unless secure keys +
    # ALPACA_PAPER_MIRROR_ENABLED=1); IN/US -> manual confirmation tasks for
    # FrontPage/INDmoney/TradingView, never auto-claimed filled.
    try:
        from core.mirrors import sync_alpaca, refresh_manual_tasks
        refresh_manual_tasks()
        if market == "US":
            print("alpaca paper mirror:", sync_alpaca(
                execute=os.environ.get("ALPACA_PAPER_MIRROR_ENABLED") == "1"))
    except Exception as e:
        print("mirror warning (paper engine unaffected):", e)
    return daily_report()
