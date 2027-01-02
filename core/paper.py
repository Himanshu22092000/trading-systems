"""Paper trading signal ledger (SQLite). India Rs10L, US $10k virtual.

Phase 1 (29 Dec 2026):
- One signal row per idempotency key (market+date+ticker+version):
  same-day re-scans no longer duplicate rows.
- Signal statuses move open -> closed_win / closed_loss / expired via
  sync_signal_outcomes() (closed positions decide win/loss on net P&L;
  signals from before today with no position are expired).
- cleanup_legacy() repairs pre-Phase-1 rows: duplicate idem keys
  (keep earliest), confidence capped at 85, NULL pillar scores imputed
  to neutral 50 and flagged data_quality='legacy_imputed_neutral_50'
  so calibration can exclude them instead of treating them as real.
"""
import sqlite3, os, json, datetime, math
DB = os.path.join(os.path.dirname(__file__), "..", "data", "paper.db")

_NEW_COLS = [("price_source", "TEXT"), ("quote_time", "TEXT"),
             ("swarm_consensus", "TEXT"), ("git_sha", "TEXT"),
             ("config_hash", "TEXT"), ("idem_key", "TEXT"),
             ("f_score", "REAL"), ("t_score", "REAL"),
             ("n_score", "REAL"), ("s_score", "REAL"),
             ("debate_modifier", "REAL"), ("data_quality", "TEXT"),
             ("book_a_action", "TEXT"), ("book_a_confidence", "INT"),
             ("book_b_action", "TEXT"), ("overlay_delta", "INT"),
             ("overlay_changed", "INT"), ("fund_source", "TEXT")]

def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS signals(
        id INTEGER PRIMARY KEY, ts TEXT, market TEXT, ticker TEXT, action TEXT,
        entry REAL, target REAL, stop_loss REAL, confidence INT,
        risk_reward REAL, veto TEXT, status TEXT DEFAULT 'open')""")
    cols = [r[1] for r in c.execute("PRAGMA table_info(signals)")]
    for col, ctype in _NEW_COLS:
        if col not in cols:
            c.execute(f"ALTER TABLE signals ADD COLUMN {col} {ctype}")
    c.commit()
    return c

def _ensure_unique_index(c):
    try:
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_signals_idem "
                  "ON signals(idem_key) WHERE idem_key IS NOT NULL")
        c.commit()
        return True
    except sqlite3.IntegrityError:
        return False  # duplicates still present: run cleanup_legacy()

def _finite(v):
    """(value, corrupt): None stays legitimately missing; a present
    but non-finite/non-numeric value becomes None and flags corrupt
    (NaN would bind as NULL and inf would store as inf, both under
    data_quality='ok' before this guard)."""
    if v is None:
        return None, False
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None, True
    return (f, False) if math.isfinite(f) else (None, True)

def record(sig: dict):
    """Record a signal once per idempotency key. Returns True if a new
    row was inserted, False if it was a same-day duplicate."""
    from .models import _git_sha, config_hash, idempotency_key
    c = _db()
    _ensure_unique_index(c)
    swarm = sig.get("swarm") or {}
    agents = sig.get("agents") or {}
    today = datetime.date.today().isoformat()
    idem = idempotency_key(sig["market"], today, sig["ticker"])
    if c.execute("SELECT 1 FROM signals WHERE idem_key=?",
                 (idem,)).fetchone():
        c.close(); return False
    nums, corrupt = {}, False
    for name, v in (("entry", sig["entry"]), ("target", sig["target"]),
                    ("stop_loss", sig["stop_loss"]),
                    ("confidence", sig["confidence"]),
                    ("risk_reward", sig["risk_reward"]),
                    ("f_score", sig.get("fundamental_score")),
                    ("t_score", sig.get("technical_score")),
                    ("n_score", (agents.get("news") or {}).get("score")),
                    ("s_score", (agents.get("sentiment") or {}).get("score")),
                    ("debate_modifier",
                     (sig.get("debate") or {}).get("debate_modifier")),
                    ("book_a_confidence",
                     (sig.get("book_a") or {}).get("confidence")),
                    ("overlay_delta", sig.get("overlay_delta_confidence"))):
        nums[name], bad = _finite(v)
        corrupt = corrupt or bad
    confidence = min(85, nums["confidence"]) \
        if nums["confidence"] is not None else 0
    c.execute("INSERT INTO signals(ts,market,ticker,action,entry,target,stop_loss,"
              "confidence,risk_reward,veto,price_source,quote_time,swarm_consensus,"
              "git_sha,config_hash,idem_key,f_score,t_score,n_score,s_score,"
              "debate_modifier,data_quality,book_a_action,"
              "book_a_confidence,book_b_action,overlay_delta,"
              "overlay_changed,fund_source) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (datetime.datetime.now().isoformat(), sig["market"], sig["ticker"],
               sig["action"], nums["entry"], nums["target"],
               nums["stop_loss"], confidence, nums["risk_reward"],
               json.dumps(sig["veto_reasons"]),
               sig.get("price_source"), sig.get("quote_time"),
               json.dumps({k: swarm.get(k) for k in
                           ("action", "quorum", "quorum_met",
                            "consensus_confidence", "agreement",
                            "dissent", "votes")}, default=str)
               if swarm else None,
               _git_sha(), config_hash(), idem,
               nums["f_score"], nums["t_score"],
               nums["n_score"], nums["s_score"],
               nums["debate_modifier"],
               "corrupt_nonfinite" if corrupt else "ok",
               (sig.get("book_a") or {}).get("action"),
               nums["book_a_confidence"],
               (sig.get("book_b") or {}).get("action"),
               nums["overlay_delta"],
               1 if sig.get("overlay_changed_action") else 0,
               sig.get("fund_source")))
    c.commit(); c.close()
    return True

def open_signals():
    c = _db(); rows = c.execute("SELECT * FROM signals WHERE status='open'").fetchall()
    c.close(); return rows

def cleanup_legacy():
    """Repair pre-Phase-1 signal rows. Returns before/after counts.
    Caller is responsible for backing up paper.db first (the Phase 1
    migration in run.py does). Idempotent."""
    c = _db()
    def counts():
        return {
            "rows": c.execute("SELECT COUNT(*) FROM signals").fetchone()[0],
            "duplicate_idem_keys": c.execute(
                "SELECT COUNT(*) FROM (SELECT idem_key FROM signals "
                "WHERE idem_key IS NOT NULL GROUP BY idem_key "
                "HAVING COUNT(*)>1)").fetchone()[0],
            "null_score_rows": c.execute(
                "SELECT COUNT(*) FROM signals WHERE f_score IS NULL "
                "OR t_score IS NULL OR n_score IS NULL "
                "OR s_score IS NULL").fetchone()[0],
            "confidence_over_85": c.execute(
                "SELECT COUNT(*) FROM signals WHERE confidence>85").fetchone()[0],
        }
    c.execute("DROP INDEX IF EXISTS idx_signals_idem")
    before = counts()
    before["null_idem_rows"] = c.execute(
        "SELECT COUNT(*) FROM signals WHERE idem_key IS NULL").fetchone()[0]
    # Legacy rows predate idem keys: backfill deterministically from
    # market+date+ticker (same formula as models.idempotency_key),
    # then dedupe on the completed key set.
    from .models import idempotency_key
    for sid, market, ts, ticker in c.execute(
            "SELECT id,market,ts,ticker FROM signals "
            "WHERE idem_key IS NULL").fetchall():
        c.execute("UPDATE signals SET idem_key=? WHERE id=?",
                  (idempotency_key(market, (ts or "")[:10], ticker), sid))
    c.commit()
    # Duplicates: keep earliest row per idem key.
    c.execute("DELETE FROM signals WHERE idem_key IS NOT NULL AND id NOT IN "
              "(SELECT MIN(id) FROM signals WHERE idem_key IS NOT NULL "
              "GROUP BY idem_key)")
    c.execute("UPDATE signals SET confidence=85 WHERE confidence>85")
    c.execute("""UPDATE signals SET
        f_score=COALESCE(f_score,50), t_score=COALESCE(t_score,50),
        n_score=COALESCE(n_score,50), s_score=COALESCE(s_score,50),
        data_quality='legacy_imputed_neutral_50'
        WHERE f_score IS NULL OR t_score IS NULL
           OR n_score IS NULL OR s_score IS NULL""")
    c.execute("UPDATE signals SET data_quality='ok' "
              "WHERE data_quality IS NULL")
    c.commit()
    _ensure_unique_index(c)
    after = counts()
    after["null_idem_rows"] = c.execute(
        "SELECT COUNT(*) FROM signals WHERE idem_key IS NULL").fetchone()[0]
    c.close()
    return {"before": before, "after": after}

def sync_signal_outcomes(data_dir=None):
    """Update signal statuses from paper positions + expiry rule.

    - Closed position (real or shadow) with matching idem key (shadow
      keys carry a ':shadow' suffix in positions): closed_win if net
      P&L > 0 else closed_loss; reason time/expired -> expired.
    - Signal dated before today with no matching position (real or
      shadow): expired (it never became a position that day; the
      rejection log carries the reason for BUYs).
    - Otherwise stays open.
    Returns counts by status after sync."""
    from . import portfolio as pf
    base = data_dir or pf.DATA
    outcomes = {}  # idem_key -> status
    position_keys = set()
    for market in ("IN", "US"):
        path = os.path.join(base, f"paper_{market.lower()}.db")
        if not os.path.exists(path):
            continue
        pc = sqlite3.connect(path)
        tables = [r[0] for r in pc.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        if "positions" not in tables:
            pc.close(); continue
        cols = [r[1] for r in pc.execute("PRAGMA table_info(positions)")]
        if "idem_key" not in cols:
            pc.close(); continue
        for idem, status, reason, net, qty, entry, exit_ in pc.execute(
                "SELECT idem_key,status,reason,net_pnl,qty,entry,exit "
                "FROM positions WHERE idem_key IS NOT NULL"):
            # Corrupt rows abstain: a non-text idem_key crashed on
            # .endswith, string qty/entry crashed the P&L fallback,
            # and bool net_pnl read as a fake +1 win.
            if not isinstance(idem, str) or not idem:
                continue
            key = idem[:-7] if idem.endswith(":shadow") else idem
            position_keys.add(key)
            if status == "closed":
                if reason in ("time", "expired"):
                    outcomes[key] = "expired"
                else:
                    def _num(v):
                        return (isinstance(v, (int, float))
                                and not isinstance(v, bool)
                                and math.isfinite(v))
                    # Present-but-corrupt net_pnl is unknown P&L,
                    # never masked by the qty fallback.
                    pnl = net if _num(net) else (
                        qty * (exit_ - entry)
                        if net is None
                        and all(_num(v) for v in (qty, entry, exit_))
                        else 0)
                    win = _num(pnl) and pnl > 0
                    outcomes[key] = "closed_win" if win else "closed_loss"
        pc.close()
    today = datetime.date.today().isoformat()
    c = _db()
    for sid, idem, ts, status in c.execute(
            "SELECT id,idem_key,ts,status FROM signals").fetchall():
        # Deterministic recompute: closed position decides win/loss,
        # open position = open (corrects any earlier wrong expiry),
        # old signal with no position = expired, today's = open.
        new = outcomes.get(idem) if isinstance(idem, str) else None
        if new is None:
            new = "open" if (idem in position_keys
                             or (ts[:10] if isinstance(ts, str)
                                 else "") >= today) else "expired"
        if new and new != status:
            c.execute("UPDATE signals SET status=? WHERE id=?", (new, sid))
    c.commit()
    result = dict(c.execute("SELECT status,COUNT(*) FROM signals "
                            "GROUP BY status").fetchall())
    c.close()
    return result
