"""Visible paper-order mirrors. Dummy money only, fail closed.

Engine DBs are source of truth. Alpaca mirror talks ONLY to the paper
endpoint; any live endpoint / live flag / non-paper account aborts before
an order. FrontPage, INDmoney Practice and TradingView have no order API
here, so they are tracked as manual/browser confirmation tasks and are
never reported filled until a human/browser read-back confirms them.
Credentials: read from process environment injected by Muse secure
connector/vault only. Never accept keys in chat, files, or this repo.
Browser sessions (TradingView/INDmoney/Alpaca web) are reused by the
browser profile; this module stores no passwords/cookies.
"""
import datetime, hashlib, json, math, os, sqlite3, urllib.error, urllib.parse, urllib.request

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
PAPER_BASE = "https://paper-api.alpaca.markets"
LIVE_BASE = "https://api.alpaca.markets"
PLATFORMS = ("alpaca", "tradingview", "frontpage", "indmoney")

class PaperOnlyError(RuntimeError): pass

def _now(): return datetime.datetime.now().isoformat(timespec="seconds")

def _num(x):
    """Finite real number (numeric strings ok, bool/NaN/inf never)."""
    if isinstance(x, bool): return None
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, str):
        try: v = float(x.strip())
        except ValueError: return None
        return v if math.isfinite(v) else None
    return None

def _symbol(x):
    return x.strip().upper() if isinstance(x, str) and x.strip() else None

def _db(path=None):
    path = path or os.path.join(DATA, "mirrors.db")
    d = os.path.dirname(os.path.abspath(path)); os.makedirs(d, exist_ok=True)
    c = sqlite3.connect(path); c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS mirror_orders(
      id INTEGER PRIMARY KEY, platform TEXT, symbol TEXT, side TEXT, qty REAL,
      desired_qty REAL, client_order_id TEXT UNIQUE, external_id TEXT,
      status TEXT, detail TEXT, created TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS manual_tasks(
      id INTEGER PRIMARY KEY, platform TEXT, market TEXT, symbol TEXT,
      action TEXT, qty REAL, entry REAL, stop_loss REAL, target REAL,
      status TEXT DEFAULT 'pending_confirmation', external_ref TEXT,
      created TEXT, updated TEXT,
      UNIQUE(platform, market, symbol, action, qty, entry));
    """); c.commit(); return c

def normalize_us(symbol):
    s = _symbol(symbol)
    if not s: raise ValueError("invalid symbol")
    return s.replace("-", ".")  # BRK-B -> BRK.B on Alpaca

def _desired(path, normalize):
    if not os.path.exists(path): return []
    c = sqlite3.connect(path); c.row_factory = sqlite3.Row
    try:
        rows = c.execute("SELECT ticker,qty,entry,stop_loss,target FROM positions "
                         "WHERE shadow=0 AND status='open'").fetchall()
    finally: c.close()
    out = []
    for r in rows:
        sym, qty = _symbol(r["ticker"]), _num(r["qty"])
        if not sym or qty is None or qty <= 0: continue
        out.append({"symbol": normalize(sym), "qty": qty,
                    "entry": _num(r["entry"]), "stop_loss": _num(r["stop_loss"]),
                    "target": _num(r["target"])})
    return out

def desired_us_positions(db_path=None):
    return _desired(db_path or os.path.join(DATA, "paper_us.db"),
                    lambda s: s.replace("-", "."))  # BRK-B -> BRK.B on Alpaca

def desired_in_positions(db_path=None):
    return _desired(db_path or os.path.join(DATA, "paper_in.db"),
                    lambda s: s[:-3] if s.endswith(".NS") else s)

def validate_paper_env(env=None):
    env = os.environ if env is None else env
    if not hasattr(env, "get"): raise PaperOnlyError("invalid env")
    base = str(env.get("APCA_API_BASE_URL") or PAPER_BASE).strip().rstrip("/")
    if base != PAPER_BASE:
        raise PaperOnlyError(f"refusing non-paper Alpaca endpoint: {base}")
    if str(env.get("ALPACA_PAPER_TRADE", "true")).strip().lower() in \
            ("false", "0", "no", "off", "live"):
        raise PaperOnlyError("refusing ALPACA_PAPER_TRADE=false/live")
    if str(env.get("ALPACA_LIVE", "")).strip().lower() in \
            ("1", "true", "yes", "on", "live"):
        raise PaperOnlyError("refusing ALPACA_LIVE")
    return PAPER_BASE

class AlpacaPaperClient:
    """Paper-only REST client. transport(method,url,headers,body)->(status,json)."""
    def __init__(self, key_id=None, secret=None, env=None, transport=None):
        env = os.environ if env is None else env
        self.base = validate_paper_env(env)
        self.key_id = key_id or env.get("APCA_API_KEY_ID") or env.get("ALPACA_API_KEY")
        self.secret = secret or env.get("APCA_API_SECRET_KEY") or env.get("ALPACA_SECRET_KEY")
        self.transport = transport or self._urllib
    @property
    def configured(self): return bool(self.key_id and self.secret)
    def _urllib(self, method, url, headers, body):
        req = urllib.request.Request(url, method=method, headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {"message": str(e)}
    def call(self, method, path, body=None):
        if not self.configured:
            raise PaperOnlyError("Alpaca paper keys not configured via secure entry")
        url = self.base + path
        if not url.startswith(PAPER_BASE + "/"):
            raise PaperOnlyError("refusing non-paper URL")
        status, data = self.transport(method, url, {
            "APCA-API-KEY-ID": self.key_id, "APCA-API-SECRET-KEY": self.secret,
            "Content-Type": "application/json", "Accept": "application/json"}, body)
        if status >= 400:
            msg = data.get("message", data) if isinstance(data, dict) else data
            raise RuntimeError(f"Alpaca paper {method} {path} -> {status}: {msg}")
        return data
    def account(self):
        acct = self.call("GET", "/v2/account")
        num = acct.get("account_number") if isinstance(acct, dict) else None
        # Paper account numbers are PA-prefixed; missing/other fails closed.
        if not isinstance(num, str) or not num.strip().upper().startswith("PA"):
            raise PaperOnlyError("refusing non-paper/unknown Alpaca account")
        return acct
    def positions(self):
        data = self.call("GET", "/v2/positions")
        if not isinstance(data, list):
            raise PaperOnlyError("corrupt Alpaca positions payload; aborting mirror")
        out = {}
        for p in data:
            sym = _symbol(p.get("symbol")) if isinstance(p, dict) else None
            qty = _num(p.get("qty")) if isinstance(p, dict) else None
            if not sym or qty is None:
                raise PaperOnlyError("corrupt Alpaca position row; aborting mirror")
            out[normalize_us(sym)] = qty
        return out
    def order_by_client_id(self, cid):
        q = urllib.parse.urlencode({"client_order_id": cid})
        try: return self.call("GET", f"/v2/orders:by_client_order_id?{q}")
        except RuntimeError as e:
            if "-> 404" in str(e): return None
            raise
    def submit(self, payload):
        if not isinstance(payload, dict) or payload.get("side") not in ("buy", "sell") \
           or not _symbol(payload.get("symbol")) \
           or (_num(payload.get("qty")) or 0) <= 0:
            raise PaperOnlyError("invalid order payload")
        return self.call("POST", "/v2/orders", payload)

def reconcile_plan(desired, actual, managed=None):
    """Delta orders to make Alpaca paper == engine US book.
    Extraneous symbols are only closed if previously managed by us."""
    if not isinstance(desired, (list, tuple)) or not isinstance(actual, dict):
        raise ValueError("corrupt desired/actual positions; aborting mirror")
    want = {}
    for d in desired:
        sym = _symbol(d.get("symbol")) if isinstance(d, dict) else None
        qty = _num(d.get("qty")) if isinstance(d, dict) else None
        if not sym or qty is None or qty < 0:
            raise ValueError("corrupt desired position; aborting mirror")
        want[normalize_us(sym)] = {**d, "symbol": normalize_us(sym), "qty": qty}
    clean_actual = {}
    for sym, qty in actual.items():
        s2, q2 = _symbol(sym), _num(qty)
        if not s2 or q2 is None:
            raise ValueError("corrupt actual position; aborting mirror")
        clean_actual[normalize_us(s2)] = q2
    actual = clean_actual
    if isinstance(managed, str): managed = [managed]
    managed = {normalize_us(m) for m in (managed or []) if _symbol(m)}
    plan = []
    for sym, d in sorted(want.items()):
        delta = d["qty"] - actual.get(sym, 0.0)
        if abs(delta) < 1e-9: continue
        plan.append({"symbol": sym, "side": "buy" if delta > 0 else "sell",
                     "qty": abs(delta), "desired_qty": d["qty"],
                     "entry": d.get("entry"), "stop_loss": d.get("stop_loss"),
                     "target": d.get("target")})
    for sym, qty in sorted(actual.items()):
        if sym not in want and sym in managed and qty:
            plan.append({"symbol": sym, "side": "sell" if qty > 0 else "buy",
                         "qty": abs(qty), "desired_qty": 0.0,
                         "entry": None, "stop_loss": None, "target": None})
    return plan

def _fmt(x): return str(int(x)) if float(x).is_integer() else str(x)

def _client_order_id(item, day=None):
    day = day or datetime.date.today().isoformat()
    raw = (f"eywa-paper|{day}|{item['symbol']}|{item['side']}|"
           f"{_fmt(item['qty'])}|{_fmt(item['desired_qty'])}")
    return "eywa-paper-" + hashlib.sha256(raw.encode()).hexdigest()[:24]

def order_payload(item):
    if not isinstance(item, dict): raise PaperOnlyError("invalid order item")
    sym, qty, dq = _symbol(item.get("symbol")), _num(item.get("qty")), _num(item.get("desired_qty"))
    if not sym or item.get("side") not in ("buy", "sell") or qty is None \
       or qty <= 0 or dq is None or dq < 0:
        raise PaperOnlyError("invalid order item")
    item = {**item, "symbol": sym, "qty": qty, "desired_qty": dq}
    payload = {"symbol": sym, "qty": _fmt(qty),
               "side": item["side"], "type": "market", "time_in_force": "day",
               "client_order_id": _client_order_id(item)}
    e, s, t = (_num(item.get(k)) for k in ("entry", "stop_loss", "target"))
    if item["side"] == "buy" and None not in (e, s, t) and 0 < s < e < t:
        payload.update({"order_class": "bracket",
                        "take_profit": {"limit_price": str(round(t, 2))},
                        "stop_loss": {"stop_price": str(round(s, 2))}})
    return payload

def sync_alpaca(execute=False, client=None, desired=None, ledger_path=None, env=None):
    """Dry-run by default. Execute only with explicit flag + secure keys."""
    env = os.environ if env is None else env
    validate_paper_env(env)
    execute = execute is True  # "false"/1/truthy strings never execute
    desired = desired_us_positions() if desired is None else desired
    client = client or AlpacaPaperClient(env=env)
    if not client.configured:
        return {"platform": "alpaca", "status": "not_configured",
                "execute": False, "desired": desired,
                "next": "Alpaca paper signup + secure API-key entry (docs/PAPER_MIRRORS.md)"}
    acct = client.account()  # paper-account guard before any order
    actual = client.positions()
    c = _db(ledger_path)
    managed = [r[0] for r in c.execute(
        "SELECT DISTINCT symbol FROM mirror_orders WHERE platform='alpaca'")]
    plan = reconcile_plan(desired, actual, managed)
    results = []
    for item in plan:
        payload = order_payload(item); cid = payload["client_order_id"]
        existing = client.order_by_client_id(cid)
        if existing:
            status, ext = "already_submitted", existing.get("id")
        elif execute:
            if env.get("ALPACA_PAPER_MIRROR_ENABLED") != "1":
                raise PaperOnlyError("set ALPACA_PAPER_MIRROR_ENABLED=1 to execute paper mirror")
            order = client.submit(payload)
            status, ext = str(order.get("status") or "submitted"), order.get("id")
        else:
            status, ext = "dry_run", None
        c.execute("INSERT OR IGNORE INTO mirror_orders(platform,symbol,side,qty,"
                  "desired_qty,client_order_id,external_id,status,detail,created,updated) "
                  "VALUES('alpaca',?,?,?,?,?,?,?,?,?,?)",
                  (item["symbol"], item["side"], item["qty"], item["desired_qty"],
                   cid, ext, status, json.dumps(payload), _now(), _now()))
        c.execute("UPDATE mirror_orders SET status=?,external_id=?,updated=? "
                  "WHERE client_order_id=?", (status, ext, _now(), cid))
        results.append({**item, "client_order_id": cid, "status": status,
                        "external_id": ext})
    c.commit(); c.close()
    return {"platform": "alpaca", "status": "ok", "execute": bool(execute),
            "account_number": acct.get("account_number"),
            "equity": acct.get("equity"), "desired": desired,
            "actual": actual, "orders": results}

def refresh_manual_tasks(ledger_path=None):
    """Create visible-order tasks; status stays pending until confirmed."""
    c = _db(ledger_path); made = 0
    specs = [("frontpage", "IN", desired_in_positions()),
             ("indmoney", "IN", desired_in_positions()),
             ("tradingview", "US", desired_us_positions())]
    for platform, market, positions in specs:
        for p in positions:
            cur = c.execute(
                "INSERT OR IGNORE INTO manual_tasks(platform,market,symbol,action,"
                "qty,entry,stop_loss,target,created,updated) VALUES(?,?,?,'hold/buy',?,?,?,?,?,?)",
                (platform, market, p["symbol"], p["qty"], p.get("entry"),
                 p.get("stop_loss"), p.get("target"), _now(), _now()))
            made += cur.rowcount
    c.commit(); c.close(); return made

def confirm_manual(platform, symbol, external_ref, ledger_path=None):
    platform = platform.strip().lower() if isinstance(platform, str) else None
    if platform not in PLATFORMS or not _symbol(symbol) \
       or not isinstance(external_ref, (str, int)) or not str(external_ref).strip():
        raise ValueError("platform + symbol + external_ref required; never confirm without read-back ref")
    c = _db(ledger_path)
    cur = c.execute("UPDATE manual_tasks SET status='confirmed',external_ref=?,updated=? "
                    "WHERE platform=? AND symbol=? AND status!='confirmed'",
                    (str(external_ref), _now(), platform, _symbol(symbol)))
    c.commit(); n = cur.rowcount; c.close(); return n

def mirror_status(ledger_path=None, env=None):
    env = os.environ if env is None else env
    refresh_manual_tasks(ledger_path)
    c = _db(ledger_path)
    tasks = [dict(r) for r in c.execute(
        "SELECT platform,market,symbol,action,qty,entry,stop_loss,target,status,"
        "external_ref FROM manual_tasks ORDER BY platform,symbol")]
    orders = [dict(r) for r in c.execute(
        "SELECT platform,symbol,side,qty,desired_qty,status,external_id,updated "
        "FROM mirror_orders ORDER BY id DESC LIMIT 20")]
    c.close()
    try:
        validate_paper_env(env); alpaca_cfg = AlpacaPaperClient(env=env).configured
        alpaca = "configured_paper" if alpaca_cfg else "not_configured"
    except PaperOnlyError as e:
        alpaca = f"blocked: {e}"
    return {"paper_only": True, "alpaca": alpaca,
            "tradingview": "browser session hjadoun9, $100k paper, US only; orders pending browser confirmation",
            "frontpage": "app-only, manual confirmation", "indmoney": "app Practice F&O, manual confirmation; MCP read-only",
            "manual_tasks": tasks, "recent_mirror_orders": orders}

def status_lines(ledger_path=None):
    s = mirror_status(ledger_path)
    pending = [t for t in s["manual_tasks"] if t["status"] != "confirmed"]
    lines = [f"Mirrors: Alpaca {s['alpaca']} | TradingView browser US paper | "
             f"FrontPage/INDmoney manual-confirmation ({len(pending)} pending)"]
    lines += [f"  pending {t['platform']} {t['symbol']} qty {t['qty']} "
              f"entry {t['entry']} stop {t['stop_loss']} target {t['target']}"
              for t in pending[:12]]
    return lines
