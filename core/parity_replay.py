"""Parity Replay Test (Gemini Phase A): last N daily bars fed through
BOTH engines — backtest exit loop (evaluate_exit_bar directly, as
core.backtest does) and paper (portfolio.check_exits on a temp DB
with daily bars) — asserting zero diff in action/exit/stop. Entry
parity: pending-queue fill vs entry_fill(next_open, slip).
Hypothetical positions only; real paper DBs untouched.
"""
import os, tempfile
from .execution import evaluate_exit_bar, entry_fill, trader_levels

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
    resistance approximations (20d low / 60d high of prior bars)."""
    from .indicators import atr as atr_series
    results, diffs = {}, []
    for tk, df in frames.items():
        if len(df) < days + 65:
            results[tk] = {"skipped": "insufficient bars"}
            continue
        window = df.iloc[-days:]
        prior = df.iloc[:-days]
        entry = float(prior.Close.iloc[-1])
        atr = float(atr_series(prior).iloc[-1])
        stop, target, _ = trader_levels(
            entry, atr, float(prior.Low.tail(20).min()),
            float(prior.High.tail(60).max()))
        bt = _backtest_path(window, entry, stop, target, atr)
        pp = _paper_path(window, entry, stop, target, atr, market)
        tk_diffs = []
        for a, b in zip(bt, pp):
            # paper exit is slipped by stored slippage=0 in replay DB
            if a[0] != b[0] or a[1] != b[1] or \
                    (a[2] is None) != (b[2] is None) or \
                    (a[2] is not None and abs(a[2] - b[2]) > 1e-4) or \
                    abs((a[3] or 0) - (b[3] or 0)) > 1e-6:
                tk_diffs.append({"backtest": a, "paper": b})
        if len(bt) != len(pp):
            tk_diffs.append({"length": [len(bt), len(pp)]})
        results[tk] = {"bars": len(bt), "final_action": bt[-1][1] if bt else None,
                       "diffs": tk_diffs}
        diffs += [{"ticker": tk, **d} for d in tk_diffs]
    return {"days": days, "tickers": len(frames),
            "diff_count": len(diffs), "diffs": diffs[:20],
            "per_ticker": results}

def entry_fill_parity(market="IN"):
    """Pending queue fill == entry_fill(next_open, adtv slip)."""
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
