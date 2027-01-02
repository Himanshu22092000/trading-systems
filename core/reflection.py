"""Self-improvement reflection cycle (Hermes mechanism, adapted safely).

Rules that cannot be bypassed:
- Exactly ONE variable changes per hypothesis.
- A change is applied to the live paper config ONLY if walk-forward /
  backtest evidence supports it (variant PF >= current in both
  markets on 5y core-20, split-half H2 not worse). Otherwise it is
  logged as a pending hypothesis. Tiny paper samples never auto-apply.
- Prior config archived in state/history/, reasoning appended to
  state/hypotheses.jsonl. Paper only; no live-mode flag exists.
"""
import os, json, datetime, shutil, sqlite3, math
from .score import composite_score, load_goal

def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)

ROOT = os.path.join(os.path.dirname(__file__), "..")
STATE = os.path.join(ROOT, "state")

def _config():
    return json.load(open(os.path.join(STATE, "strategy_config.json")))

def closed_trades(market):
    # Unknown/corrupt market abstains: non-strings crashed on .lower()
    # and "../" escaped the data dir to read an arbitrary SQLite file.
    if market not in ("IN", "US"):
        return []
    path = os.path.join(ROOT, "data", f"paper_{market.lower()}.db")
    if not os.path.exists(path):
        return []
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = c.execute(
            "SELECT ticker,qty,entry,exit,opened,closed,reason,shadow "
            "FROM positions WHERE status='closed'").fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()
    keys = ["ticker", "qty", "entry", "exit", "opened", "closed",
            "reason", "shadow"]
    out = []
    for r in rows:
        d = dict(zip(keys, r)); d["market"] = market
        # Corrupt stored prices (None/non-numeric/non-finite/<=0) are a
        # missing return, never a crash or an inf return_pct.
        d["return_pct"] = round((d["exit"] / d["entry"] - 1) * 100, 2) \
            if _finite(d["entry"]) and _finite(d["exit"]) \
            and d["entry"] > 0 and d["exit"] > 0 else None
        out.append(d)
    return out

def export_trades_jsonl(path=None):
    path = path or os.path.join(STATE, "trades.jsonl")
    rows = closed_trades("IN") + closed_trades("US")
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return {"path": path, "trades": len(rows)}

def heartbeat(note=""):
    hb = {"ts": datetime.datetime.now().isoformat(), "note": note,
          "config_version": _config()["version"]}
    json.dump(hb, open(os.path.join(STATE, "heartbeat.json"), "w"), indent=1)
    return hb

def deterministic_hypothesis(stats, config):
    """Fallback rules when no agent hypothesis is proposed. One variable."""
    # Corrupt stats/config fail closed: NaN closed compares False
    # against the minimum and would let a tiny/corrupt sample propose
    # a change; inf avg_loss would force a trail hypothesis.
    if not isinstance(stats, dict) or not isinstance(config, dict):
        return None
    min_closed = load_goal().get("min_closed_trades_to_judge")
    if not _finite(min_closed):
        min_closed = float("inf")  # unknown minimum: never judge
    if not _finite(stats.get("closed")) \
            or stats["closed"] < min_closed:
        return None  # insufficient/corrupt data: observe, don't change
    if _finite(stats.get("win_rate")) and stats["win_rate"] < 35 \
            and _finite(config.get("entry_conf")) \
            and config["entry_conf"] < 70:
        return {"variable": "entry_conf", "from": config["entry_conf"],
                "to": config["entry_conf"] + 5,
                "reason": f"win rate {stats['win_rate']}% < 35: raise bar"}
    if _finite(stats.get("avg_loss_pct")) \
            and _finite(stats.get("avg_win_pct")) \
            and stats["avg_loss_pct"] and stats["avg_win_pct"] and \
            abs(stats["avg_loss_pct"]) > stats["avg_win_pct"] \
            and _finite(config.get("trail_atr")) \
            and config["trail_atr"] > 2.0:
        return {"variable": "trail_atr", "from": config["trail_atr"],
                "to": round(config["trail_atr"] - 0.5, 1),
                "reason": "avg loss exceeds avg win: tighten trail"}
    return None

def _split_half_pf(trades, mid_date):
    def pf(rs):
        gw = sum(r for r in rs if r > 0)
        gl = abs(sum(r for r in rs if r <= 0))
        return round(gw / gl, 2) if gl else None
    h2 = [t["return_pct"] for t in trades
          if t.get("entry_day", "") >= mid_date
          and _finite(t.get("return_pct"))]
    return pf(h2)

def _gate_passed(results):
    """Evidence gate verdict: corrupt (non-finite) PFs fail closed.
    H2 PF may be None (no H2 losses/trades) but never NaN/inf."""
    def ok(r):
        if not (_finite(r.get("alt_pf")) and _finite(r.get("base_pf"))
                and r["alt_pf"] > 0 and r["base_pf"] > 0):
            return False
        if r["alt_pf"] < r["base_pf"]:
            return False
        for k in ("alt_h2_pf", "base_h2_pf"):
            if r.get(k) is not None and not _finite(r[k]):
                return False
        return r.get("alt_h2_pf") is None or r.get("base_h2_pf") is None \
            or r["alt_h2_pf"] >= r["base_h2_pf"]
    return bool(results) and all(ok(r) for r in results.values())

def recent_lessons(ticker, market=None, limit=5):
    """TradingAgents memory pattern: pull recent closed paper-trade outcomes
    for a ticker so analysts/digests can surface past mistakes."""
    markets = (market,) if market else ("IN", "US")
    rows = [t for m in markets for t in closed_trades(m)
            if t["ticker"] == ticker and not t["shadow"]]
    rows.sort(key=lambda t: t.get("closed") or "", reverse=True)
    return [{"closed": t.get("closed"), "reason": t.get("reason"),
             "return_pct": t.get("return_pct")} for t in rows[:limit]]

def evidence_gate(hypothesis):
    """Backtest variant vs current defaults, core-20 5y both markets.
    Pass only if overall PF >= baseline AND split-half H2 PF does not
    worsen in BOTH markets. Slow (~15s); Saturday reflection only."""
    import pandas as pd
    from .data import fetch_many, ohlcv
    from .backtest import portfolio_backtest
    var, to = hypothesis["variable"], hypothesis["to"]
    if var not in ("entry_conf", "max_extension", "trail_atr", "hold_days"):
        return {"passed": False, "reason": f"{var} not backtestable"}
    results = {}
    for market, uni, idx in (("IN", __import__("india.universe",
                             fromlist=["CORE"]).CORE, "^NSEI"),
                             ("US", __import__("us.universe",
                             fromlist=["CORE"]).CORE, "^GSPC")):
        frames = {k: v for k, v in fetch_many(uni, range_="10y",
                  workers=10).items() if not isinstance(v, Exception)}
        index = ohlcv(idx, range_="10y")
        end = max(df.index[-1] for df in frames.values())
        cutoff = (end - pd.DateOffset(years=5)).strftime("%Y-%m-%d")
        mid = (end - pd.DateOffset(months=30)).strftime("%Y-%m-%d")
        base_bt = portfolio_backtest(frames, market, index_df=index,
                                     signal_start=cutoff)
        alt_bt = portfolio_backtest(frames, market, index_df=index,
                                    signal_start=cutoff, **{var: to})
        base_pf = base_bt["aggregate"]["profit_factor"]
        alt_pf = alt_bt["aggregate"]["profit_factor"]
        base_h2 = _split_half_pf(base_bt["detail"], mid)
        alt_h2 = _split_half_pf(alt_bt["detail"], mid)
        results[market] = {"base_pf": base_pf, "alt_pf": alt_pf,
                           "base_h2_pf": base_h2, "alt_h2_pf": alt_h2}
    passed = _gate_passed(results)
    return {"passed": passed, "results": results}

def reflect(agent_hypothesis=None, run_evidence=True):
    """One reflection cycle. Returns a report dict; appends to
    hypotheses.jsonl; applies config change only through the gate."""
    from .metrics import trade_metrics
    trades = [t for t in closed_trades("IN") + closed_trades("US")
              if not t["shadow"]]
    stats = trade_metrics(trades)
    stats["closed"] = len(trades)
    config = _config()
    hyp = agent_hypothesis or deterministic_hypothesis(stats, config)
    report = {"ts": datetime.datetime.now().isoformat(), "stats": stats,
              "config_version": config["version"], "hypothesis": hyp,
              "applied": False}
    if hyp:
        gate = evidence_gate(hyp) if run_evidence else \
            {"passed": False, "reason": "evidence not run"}
        report["evidence"] = gate
        if gate["passed"]:
            os.makedirs(os.path.join(STATE, "history"), exist_ok=True)
            shutil.copy(os.path.join(STATE, "strategy_config.json"),
                        os.path.join(STATE, "history",
                                     f"strategy_config_v{config['version']}.json"))
            config[hyp["variable"]] = hyp["to"]
            config["version"] += 1
            config["note"] = f"v{config['version']}: {hyp['reason']} (evidence-gated)"
            json.dump(config, open(os.path.join(
                STATE, "strategy_config.json"), "w"), indent=1)
            report["applied"] = True
            report["config_version"] = config["version"]
        else:
            report["pending"] = True
    with open(os.path.join(STATE, "hypotheses.jsonl"), "a") as f:
        f.write(json.dumps(report, default=str) + "\n")
    heartbeat("reflection")
    return report
