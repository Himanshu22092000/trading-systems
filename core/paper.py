"""Paper trading ledger (SQLite). India Rs10L, US $10k virtual."""
import sqlite3, os, json, datetime
DB = os.path.join(os.path.dirname(__file__), "..", "data", "paper.db")
def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS signals(
        id INTEGER PRIMARY KEY, ts TEXT, market TEXT, ticker TEXT, action TEXT,
        entry REAL, target REAL, stop_loss REAL, confidence INT,
        risk_reward REAL, veto TEXT, status TEXT DEFAULT 'open')""")
    return c
def record(sig: dict):
    c = _db()
    cols = [r[1] for r in c.execute("PRAGMA table_info(signals)")]
    for col in ("price_source", "quote_time", "swarm_consensus"):
        if col not in cols:  # migrate pre-live-quote ledgers in place
            c.execute(f"ALTER TABLE signals ADD COLUMN {col} TEXT")
    swarm = sig.get("swarm") or {}
    c.execute("INSERT INTO signals(ts,market,ticker,action,entry,target,stop_loss,"
              "confidence,risk_reward,veto,price_source,quote_time,swarm_consensus) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (datetime.datetime.now().isoformat(), sig["market"], sig["ticker"],
               sig["action"], sig["entry"], sig["target"], sig["stop_loss"],
               sig["confidence"], sig["risk_reward"], json.dumps(sig["veto_reasons"]),
               sig.get("price_source"), sig.get("quote_time"),
               json.dumps({k: swarm.get(k) for k in
                           ("action", "quorum", "quorum_met",
                            "consensus_confidence", "agreement",
                            "dissent", "votes")}, default=str)
               if swarm else None))
    c.commit(); c.close()
def open_signals():
    c = _db(); rows = c.execute("SELECT * FROM signals WHERE status='open'").fetchall()
    c.close(); return rows
