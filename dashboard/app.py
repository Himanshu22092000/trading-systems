"""Local dashboard: python dashboard/app.py -> http://127.0.0.1:8501 (stdlib only)"""
import sqlite3, os
from http.server import BaseHTTPRequestHandler, HTTPServer
DB = os.path.join(os.path.dirname(__file__), "..", "data", "paper.db")
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        rows = []
        if os.path.exists(DB):
            c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            rows = c.execute("SELECT ts,market,ticker,action,entry,target,stop_loss,"
                             "confidence,risk_reward,veto,status FROM signals "
                             "ORDER BY id DESC LIMIT 100").fetchall()
        trs = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows)
        html = f"""<html><head><title>Trading Signals</title>
        <style>body{{font-family:sans-serif;background:#111;color:#eee}}
        table{{border-collapse:collapse}}td,th{{border:1px solid #444;padding:6px}}</style></head>
        <body><h2>India & US Signals (paper)</h2><table>
        <tr><th>Time</th><th>Market</th><th>Ticker</th><th>Action</th><th>Entry</th>
        <th>Target</th><th>Stop</th><th>Conf</th><th>RR</th><th>Veto</th><th>Status</th></tr>
        {trs}</table><p>Educational only. No trades placed.</p></body></html>"""
        self.send_response(200); self.send_header("Content-Type","text/html"); self.end_headers()
        self.wfile.write(html.encode())
    def log_message(self, *a): pass
if __name__ == "__main__":
    print("http://127.0.0.1:8501"); HTTPServer(("127.0.0.1",8501), H).serve_forever()
