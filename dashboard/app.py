"""Local dashboard (stdlib only, read-only): python run.py dashboard
-> http://127.0.0.1:8501  Signals, paper portfolios, shadow-veto audit,
equity curves. Never exposed publicly; binds localhost only."""
import sqlite3, os, sys, html
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from http.server import BaseHTTPRequestHandler, HTTPServer

DATA = os.path.join(os.path.dirname(__file__), "..", "data")

def _rows(db, query):
    path = os.path.join(DATA, db)
    if not os.path.exists(path):
        return []
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return c.execute(query).fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()

def _table(headers, rows):
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(str(x))}</td>"
                                   for x in r) + "</tr>" for r in rows)
    ths = "".join(f"<th>{h}</th>" for h in headers)
    return f"<table><tr>{ths}</tr>{trs}</table>" if rows else "<p>none yet</p>"

def render():
    signals = _rows("paper.db",
        "SELECT ts,market,ticker,action,entry,target,stop_loss,confidence,"
        "risk_reward,veto,status FROM signals ORDER BY id DESC LIMIT 100")
    sections = ["<h2>Latest signals</h2>" + _table(
        ["Time", "Mkt", "Ticker", "Action", "Entry", "Target", "Stop",
         "Conf", "RR", "Veto", "Status"], signals)]
    for market, label in (("in", "India paper (Rs10L)"), ("us", "US paper ($10k)")):
        pos = _rows(f"paper_{market}.db",
            "SELECT ticker,sector,qty,entry,target,stop_loss,opened,shadow "
            "FROM positions WHERE status='open' ORDER BY id DESC")
        eq = _rows(f"paper_{market}.db",
            "SELECT ts,equity,cash,note FROM equity ORDER BY id DESC LIMIT 30")
        closed = _rows(f"paper_{market}.db",
            "SELECT ticker,qty,entry,exit,reason,shadow FROM positions "
            "WHERE status='closed' ORDER BY id DESC LIMIT 30")
        sections.append(f"<h2>{label} — open positions (shadow=vetoed)</h2>" +
                        _table(["Ticker", "Sector", "Qty", "Entry", "Target",
                                "Stop", "Opened", "Shadow"], pos))
        sections.append(f"<h3>{label} — closed</h3>" + _table(
            ["Ticker", "Qty", "Entry", "Exit", "Reason", "Shadow"], closed))
        sections.append(f"<h3>{label} — equity snapshots</h3>" + _table(
            ["Time", "Equity", "Cash", "Note"], eq))
    return ("<html><head><title>Trading Systems</title><style>"
            "body{font-family:sans-serif;background:#111;color:#eee;margin:24px}"
            "table{border-collapse:collapse;margin-bottom:20px}"
            "td,th{border:1px solid #444;padding:5px 8px;font-size:13px}"
            "</style></head><body><h1>India &amp; US Signals (paper only)</h1>"
            + "".join(sections) +
            "<p>Educational only. No trades placed. Backtest edge unproven.</p>"
            "</body></html>")

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = render().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a):
        pass

def serve(port=8501):
    print(f"http://127.0.0.1:{port}")
    HTTPServer(("127.0.0.1", port), H).serve_forever()

if __name__ == "__main__":
    serve()
