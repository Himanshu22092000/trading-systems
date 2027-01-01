"""Parity Replay Test (Gemini Phase A): last N daily bars fed through
BOTH engines — backtest exit loop (evaluate_exit_bar directly, as
core.backtest does) and paper (portfolio.check_exits on a temp DB
with daily bars) — asserting zero diff in action/exit/stop. Entry
parity: pending-queue fill vs entry_fill(next_open, slip).
Hypothetical positions only; real paper DBs untouched.
"""
import os, tempfile, math
from .execution import evaluate_exit_bar, entry_fill, trader_levels


def _valid_frame(df):
    """Corrupt bars must never yield a zero-diff parity pass."""
    try:
        import pandas as pd
        if not isinstance(df, pd.DataFrame):
            return False
        if not {"Open","High","Low","Close"} <= set(df.columns):
            return False
        if not isinstance(df.index, pd.DatetimeIndex):
            return False
        if df.index.hasnans or not df.index.is_monotonic_increasing \
                or df.index.has_duplicates:
            return False
        for col in ("Open","High","Low","Close"):
            vals = df[col]
            if vals.dtype == bool:
                return False
            num = pd.to_numeric(vals, errors="coerce")
            if num.isna().any() or not num.map(math.isfinite).all() \
                    or (num <= 0).any():
                return False
        return bool((df["High"] >= df["Low"]).all())
    except Exception:
        return False

def _num_differs(a, b, tol):
    if a is None or b is None:
        return (a is None) != (b is None)
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return True
    return not (math.isfinite(fa) and math.isfinite(fb)) or abs(fa-fb) > tol

def _backtest_path(df, entry, stop, target, atr, variant="trail_only"):
    trail, out = stop, []
    for j in range(len(df)):
        row = df.iloc[j]
        dec = evaluate_exit_bar(
            {"entry": entry, "stop_loss": trail, "initial_stop": stop,
             "target": target, "atr": atr, "variant": variant,
             "partial_done": False},
            {"open": float(row.Open), "high": float(row.High),
             "low": float(row.Low), "close": float(row.Close)},
            {"bars_held": j + 1})
        out.append((str(df.index[j].date()), dec["action"],
                    dec.get("raw_price"), dec.get("new_stop", trail)))
        if dec["action"] not in ("none", "partial_target"):
            break
        trail = dec.get("new_stop", trail)
    return out

def _paper_path(df, entry, stop, target, atr, market="IN"):
    from . import portfolio as pf
    old = pf.DATA
    pf.DATA = tempfile.mkdtemp()
    try:
        sig = {"market": market, "ticker": "REPLAY", "action": "BUY",
               "entry": entry, "target": target, "stop_loss": stop,
               "confidence": 70, "veto_reasons": [], "atr": atr,
               "adtv": 2e9 if market == "IN" else 2e8}
        # Insert directly at exact entry (no slippage) to isolate
        # exit-contract parity; entry-fill parity tested separately.
        c = pf._db(market)
        c.execute("INSERT INTO positions(ticker,sector,qty,entry,target,"
                  "stop_loss,opened,shadow,atr,initial_stop,initial_qty,"
                  "partial_done,exit_variant,slippage) VALUES"
                  "('REPLAY','Tech',10,?,?,?,?,0,?,?,10,0,'trail_only',0)",
                  (entry, target, stop, str(df.index[0].date()), atr, stop))
        c.commit(); c.close()
        out = []
        for j in range(len(df)):
            row = df.iloc[j]
            bar = {"open": float(row.Open), "high": float(row.High),
                   "low": float(row.Low), "close": float(row.Close)}
            before = pf.open_positions(market)
            if not before:
                break
            stop_before = before[0]["stop_loss"]
            closed = pf.check_exits(
                market, {"REPLAY": bar["close"]},
                contexts={"REPLAY": {"bar": bar, "bars_held": j + 1}})
            after = pf.open_positions(market)
            if closed:
                c = pf._db(market)
                exit_px = c.execute("SELECT exit FROM positions WHERE "
                                    "ticker='REPLAY'").fetchone()[0]
                c.close()
                out.append((str(df.index[j].date()), closed[0][1],
                            exit_px, stop_before))
                break
            out.append((str(df.index[j].date()), "none", None,
                        after[0]["stop_loss"] if after else stop_before))
        return out
    finally:
        pf.DATA = old

def replay_frames(frames, days=30, market="IN"):
    """Zero-diff assertion data per ticker. Position opened at close
    of bar[-days-1] with trader_levels from that bar's ATR/support/
    resistance approximations (20d low / 60d high of prior bars).
    Corrupt/empty inputs fail closed: diff_count>0 and ok=False,
    never a fake zero-diff pass."""
    from .indicators import atr as atr_series
    def _fail(reason):
        return {"days": days, "tickers": 0, "diff_count": 1,
                "diffs": [{"error": reason}], "per_ticker": {},
                "ok": False}
    if market not in ("IN", "US"):
        return _fail("invalid_market")
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        return _fail("invalid_days")
    if not isinstance(frames, dict) or not frames:
        return _fail("invalid_frames")
    results, diffs, replayed = {}, [], 0
    for tk, df in frames.items():
        if not isinstance(tk, str) or not tk.strip() or not _valid_frame(df):
            results[tk if isinstance(tk, str) else repr(tk)] = \
                {"skipped": "corrupt_frame", "diffs": [{"error": "corrupt_frame"}]}
            diffs.append({"ticker": tk, "error": "corrupt_frame"})
            continue
        if len(df) < days + 65:
            results[tk] = {"skipped": "insufficient bars", "diffs": []}
            continue
        window = df.iloc[-days:]
        prior = df.iloc[:-days]
        entry = float(prior.Close.iloc[-1])
        atr = float(atr_series(prior).iloc[-1])
        stop, target, _ = trader_levels(
            entry, atr, float(prior.Low.tail(20).min()),
            float(prior.High.tail(60).max()))
        if not all(math.isfinite(v) and v > 0
                   for v in (entry, atr, stop, target)) \
                or not stop < entry < target:
            results[tk] = {"skipped": "corrupt_levels",
                           "diffs": [{"error": "corrupt_levels"}]}
            diffs.append({"ticker": tk, "error": "corrupt_levels"})
            continue
        replayed += 1
        bt = _backtest_path(window, entry, stop, target, atr)
        pp = _paper_path(window, entry, stop, target, atr, market)
        tk_diffs = []
        for a, b in zip(bt, pp):
            if a[0] != b[0] or a[1] != b[1] or \
                    _num_differs(a[2], b[2], 1e-4) or \
                    _num_differs(a[3], b[3], 1e-6):
                tk_diffs.append({"backtest": a, "paper": b})
        if len(bt) != len(pp):
            tk_diffs.append({"length": [len(bt), len(pp)]})
        results[tk] = {"bars": len(bt), "final_action": bt[-1][1] if bt else None,
                       "diffs": tk_diffs}
        diffs += [{"ticker": tk, **d} for d in tk_diffs]
    ok = replayed > 0 and not diffs and all(
        "skipped" not in r for r in results.values())
    return {"days": days, "tickers": len(frames),
            "diff_count": len(diffs), "diffs": diffs[:20],
            "per_ticker": results, "ok": ok}

def entry_fill_parity(market="IN"):
    """Pending queue fill == entry_fill(next_open, adtv slip)."""
    if market not in ("IN", "US"):
        return {"queued": None, "same_day_fills": 0, "filled": [],
                "expected_fill": None, "actual_fill": None,
                "ok": False, "error": "invalid_market"}
    from . import portfolio as pf
    from config import MARKETS
    old = pf.DATA
    pf.DATA = tempfile.mkdtemp()
    try:
        sig = {"market": market, "ticker": "REPLAY", "action": "BUY",
               "entry": 100.0, "target": 120.0, "stop_loss": 90.0,
               "confidence": 70, "veto_reasons": [], "atr": 2.0,
               "support": 92.0, "resistance": 118.0, "adtv": 2e9,
               "fill_timing": "next_open", "signal_date": "2026-12-29"}
        queued = pf.consider_signal(sig, sector="Tech")
        same_day = pf.process_pending_entries(
            market, {"REPLAY": {"date": "2026-12-29", "open": 101.0,
                                "high": 102, "low": 100, "close": 101}})
        filled = pf.process_pending_entries(
            market, {"REPLAY": {"date": "2026-12-30", "open": 101.0,
                                "high": 102, "low": 100, "close": 101}})
        slip = MARKETS[market].slippage_for(2e9)
        expected = round(entry_fill(101.0, slip), 4)
        pos = pf.open_positions(market)
        return {"queued": queued, "same_day_fills": len(same_day),
                "filled": filled, "expected_fill": expected,
                "actual_fill": pos[0]["entry"] if pos else None,
                "ok": bool(pos) and abs(pos[0]["entry"] - expected) < 1e-9
                and len(same_day) == 0}
    finally:
        pf.DATA = old
