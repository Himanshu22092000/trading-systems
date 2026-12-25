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
    from .models import _git_sha, config_hash, idempotency_key
    c = _db()
    cols = [r[1] for r in c.execute("PRAGMA table_info(signals)")]
    new_cols = [
        ("price_source", "TEXT"), ("quote_time", "TEXT"),
        ("swarm_consensus", "TEXT"), ("git_sha", "TEXT"),
        ("config_hash", "TEXT"), ("idem_key", "TEXT"),
        ("f_score", "REAL"), ("t_score", "REAL"),
        ("n_score", "REAL"), ("s_score", "REAL"),
        ("debate_modifier", "REAL"),
    ]
    for col, ctype in new_cols:
        if col not in cols:  # migrate older ledgers in place
            c.execute(f"ALTER TABLE signals ADD COLUMN {col} {ctype}")
    swarm = sig.get("swarm") or {}
    agents = sig.get("agents") or {}
    today = datetime.date.today().isoformat()
    idem = idempotency_key(sig["market"], today, sig["ticker"])
    c.execute("INSERT INTO signals(ts,market,ticker,action,entry,target,stop_loss,"
              "confidence,risk_reward,veto,price_source,quote_time,swarm_consensus,"
              "git_sha,config_hash,idem_key,f_score,t_score,n_score,s_score,"
              "debate_modifier) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (datetime.datetime.now().isoformat(), sig["market"], sig["ticker"],
               sig["action"], sig["entry"], sig["target"], sig["stop_loss"],
               sig["confidence"], sig["risk_reward"], json.dumps(sig["veto_reasons"]),
               sig.get("price_source"), sig.get("quote_time"),
               json.dumps({k: swarm.get(k) for k in
                           ("action", "quorum", "quorum_met",
                            "consensus_confidence", "agreement",
                            "dissent", "votes")}, default=str)
               if swarm else None,
               _git_sha(), config_hash(), idem,
               sig.get("fundamental_score"), sig.get("technical_score"),
               (agents.get("news") or {}).get("score"),
               (agents.get("sentiment") or {}).get("score"),
               (sig.get("debate") or {}).get("debate_modifier")))
    c.commit(); c.close()
def open_signals():
    c = _db(); rows = c.execute("SELECT * FROM signals WHERE status='open'").fetchall()
    c.close(); return rows
