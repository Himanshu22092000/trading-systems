"""Tests for all deep audit fixes and wired reference-repo enhancements."""
import sys, os, tempfile, warnings, datetime
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import core.portfolio as portfolio
import core.paper as paper
from core.indicators import is_circuit_hit, is_earnings_within_48h, fundamental_score
from core.data import validate_ohlcv, _pit_value, _pit_growth, fundamentals_as_of
from core.personas import buffett, graham
from core.news import matches_keyword
from core.risk import cooldown_check, stoploss_guard, sort_actions
from core.reflection import _split_half_pf
from agents.trader import trader_proposal
from agents.risk_team import risk_review
from core.engine import Candidate, Scores

# 1. Circuit hit detection
idx = pd.bdate_range("2025-01-01", periods=5)
df_norm = pd.DataFrame({
    "Open": [100.0]*5, "High": [102.0]*5, "Low": [98.0]*5,
    "Close": [100.0, 101.0, 102.0, 101.0, 102.0], "Volume": [1e5]*5,
}, index=idx)
assert not is_circuit_hit(df_norm)

df_20 = df_norm.copy()
df_20.iloc[-1, df_20.columns.get_loc("Close")] = 123.0
assert is_circuit_hit(df_20)

df_locked = df_norm.copy()
df_locked.iloc[-1, df_locked.columns.get_loc("High")] = 106.5
df_locked.iloc[-1, df_locked.columns.get_loc("Low")] = 106.5
df_locked.iloc[-1, df_locked.columns.get_loc("Close")] = 106.5
assert is_circuit_hit(df_locked)

# 2. Earnings within 48h detection
now = 1_700_000_000.0
assert is_earnings_within_48h({"earningsTimestamp": now + 24 * 3600}, now_ts=now)
assert not is_earnings_within_48h({"earningsTimestamp": now + 72 * 3600}, now_ts=now)
assert not is_earnings_within_48h({}, now_ts=now)

# 3. validate_ohlcv emits no FutureWarning
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    validate_ohlcv(df_norm, min_bars=2)
    assert not any(issubclass(x.category, FutureWarning) for x in w), w

# 4. Persona bugs: debt-free (D/E=0) rewarded, negative PE penalized
b_zero = buffett({"returnOnEquity": 0.20, "debtToEquity": 0.0}, 70)
b_high = buffett({"returnOnEquity": 0.20, "debtToEquity": 150.0}, 70)
assert b_zero["score"] > b_high["score"], (b_zero, b_high)

g_neg = graham({"trailingPE": -10.0, "debtToEquity": 0.0}, 50)
g_low = graham({"trailingPE": 12.0, "debtToEquity": 0.0}, 50)
assert g_neg["score"] < 50 and g_low["score"] >= 80, (g_neg, g_low)

# 5. Negative equity flagged instead of rewarded as low debt
fs_neg_eq, flags_neg_eq = fundamental_score({"debtToEquity": -10.0})
assert "negative_equity" in flags_neg_eq and fs_neg_eq < 50, (fs_neg_eq, flags_neg_eq)

# 6. EDGAR PIT: full-year duration preferred over 90d stub; restatement wins;
#    debtToEquity uses debt tags rather than total liabilities
facts = {"entityName": "TestCo", "facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [
        {"filed": "2024-02-01", "form": "10-K", "fp": "FY",
         "start": "2023-01-01", "end": "2023-12-31", "val": 100},
        {"filed": "2024-02-01", "form": "10-K", "fp": "FY",
         "start": "2023-10-01", "end": "2023-12-31", "val": 28},
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "start": "2024-01-01", "end": "2024-12-31", "val": 120},
        {"filed": "2025-06-01", "form": "10-K", "fp": "FY",
         "start": "2024-01-01", "end": "2024-12-31", "val": 125},
    ]}},
    "StockholdersEquity": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "end": "2024-12-31", "val": 100}]}},
    "Liabilities": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "end": "2024-12-31", "val": 400}]}},
    "LongTermDebtNoncurrent": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "end": "2024-12-31", "val": 30}]}},
}}}
assert _pit_value(facts, "Revenues", "2024-06-01") == 100
assert abs(_pit_growth(facts, "2025-07-01") - 0.25) < 1e-9
f_pit = fundamentals_as_of("TEST", "US", "2025-07-01", facts=facts)
assert abs(f_pit["debtToEquity"] - 30.0) < 1e-9, f_pit  # NOT 400.0 from Liabilities
assert abs(f_pit["totalLiabilitiesToEquity"] - 400.0) < 1e-9, f_pit

# 6b. Cross-tag freshness (MA/UNH/PG style tag migration) + financial sector exemption
facts_mig = {"entityName": "MigCo", "facts": {"us-gaap": {
    "NetIncomeLoss": {"units": {"USD": [
        {"filed": "2014-02-01", "form": "10-K", "fp": "FY",
         "start": "2013-01-01", "end": "2013-12-31", "val": 3}]}},
    "ProfitLoss": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "start": "2024-01-01", "end": "2024-12-31", "val": 20}]}},
    "StockholdersEquity": {"units": {"USD": [
        {"filed": "2015-02-01", "form": "10-K", "fp": "FY",
         "end": "2014-12-31", "val": 10}]}},
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "end": "2024-12-31", "val": 100}]}},
    "LongTermDebtNoncurrent": {"units": {"USD": [
        {"filed": "2025-02-01", "form": "10-K", "fp": "FY",
         "end": "2024-12-31", "val": 50}]}},
    "LongTermDebtCurrent": {"units": {"USD": [
        {"filed": "2015-02-01", "form": "10-K", "fp": "FY",
         "end": "2014-12-31", "val": 99}]}},  # stale 2014 row must NOT be added
}}}
fm = fundamentals_as_of("MIG", "US", "2025-07-01", facts=facts_mig)
assert abs(fm["returnOnEquity"] - 0.20) < 1e-9, fm
assert abs(fm["debtToEquity"] - 50.0) < 1e-9, fm
fs_bank, flags_bank = fundamental_score({
    "sector": "Financial Services", "returnOnEquity": 0.16,
    "debtToEquity": 300.0, "freeCashflow": -1e9, "profitMargins": 0.25})
assert "negative_fcf" not in flags_bank and "debt_equity_above_2" not in flags_bank, flags_bank

# 7. News word-boundary keyword matching (no false positives on 'on'/'it'/'V')
assert not matches_keyword("Position raised on profit surge", ["ON", "IT", "The"])
assert not matches_keyword("Very strong revenue beat", ["V"])
assert matches_keyword("Shares of V jump 4% on beat", ["V"])
assert matches_keyword("TCS wins mega cloud order", ["TCS"])

# 8. Trader zero-ATR guard + risk_team alignment at 65
p_zero = trader_proposal({"price": 100.0, "atr": 0.0, "support": 95.0, "resistance": 110.0},
                         {"verdict": "bull"})
assert p_zero["risk_reward"] == 0.0, p_zero
rr = risk_review(Candidate("X", "US", 100, 120, 90, adtv=1e8),
                 Scores(70, 70, 60, 60), {"proposed_action": "BUY"})
assert next(r for r in rr["reviewers"] if r["stance"] == "neutral")["view"] == "take it"

# 9. Freqtrade protections (cooldown + stoploss_guard) + NOFX sort_actions
stops = [
    {"ticker": "AAA.NS", "closed_date": "2026-12-23"},
    {"ticker": "BBB.NS", "closed_date": "2026-12-22"},
    {"ticker": "CCC.NS", "closed_date": "2026-12-20"},
]
assert cooldown_check(stops, "AAA.NS", "2026-12-25", cooldown_days=5)
assert not cooldown_check(stops, "AAA.NS", "2026-12-29", cooldown_days=5)
assert stoploss_guard(stops, "2026-12-25", max_stops=3, lookback_days=10)
assert not stoploss_guard(stops[:2], "2026-12-25", max_stops=3, lookback_days=10)
ordered = sort_actions([{"action": "HOLD"}, {"action": "BUY"}, {"action": "EXIT"}])
assert [a["action"] for a in ordered] == ["EXIT", "BUY", "HOLD"]

# 10. Reflection split-half H2 PF helper
assert _split_half_pf([
    {"entry_day": "2023-01-01", "return_pct": 10},
    {"entry_day": "2025-01-01", "return_pct": 4},
    {"entry_day": "2025-02-01", "return_pct": -2},
], "2024-06-01") == 2.0

# 11. Portfolio turbulence_blocked, correlation_check, gap-down stop fill, cooldown
orig_data = portfolio.DATA
with tempfile.TemporaryDirectory() as tmp:
    portfolio.DATA = tmp
    try:
        sig_a = {"ticker": "AAA.NS", "market": "IN", "action": "BUY",
                 "entry": 100.0, "target": 120.0, "stop_loss": 90.0,
                 "confidence": 75, "veto_reasons": []}
        res_t = portfolio.consider_signal({**sig_a, "turbulence_blocked": True},
                                          sector="Tech")
        assert not res_t["opened"] and res_t["reason"] == "turbulence_stress_gate", res_t

        res_a = portfolio.consider_signal(sig_a, sector="Tech")
        assert res_a["opened"], res_a

        rets = [0.01 * ((i % 5) - 2) for i in range(40)]
        sig_b = {**sig_a, "ticker": "BBB.NS"}
        res_b = portfolio.consider_signal(
            sig_b, sector="Finance",
            returns_map={"AAA.NS": rets, "BBB.NS": rets})
        assert not res_b["opened"] and "correlation_cap:AAA.NS" in res_b["reason"], res_b

        rets_neg = [-x for x in rets]
        sig_c = {**sig_a, "ticker": "CCC.NS"}
        res_c = portfolio.consider_signal(
            sig_c, sector="Finance",
            returns_map={"AAA.NS": rets, "CCC.NS": rets_neg})
        assert res_c["opened"], res_c

        # Gap-down stop fills at market price (85), not stop (90),
        # then Phase 1 exit slippage: 85 * (1 - 0.0030)  # unknown ADTV conservative bucket
        closed = portfolio.check_exits("IN", {"AAA.NS": 85.0})
        assert ("AAA.NS", "stop", False) in closed
        c = portfolio._db("IN")
        ex_price = c.execute("SELECT exit FROM positions WHERE ticker='AAA.NS'").fetchone()[0]
        c.close()
        assert abs(ex_price - 85.0 * (1 - 0.0030)) < 1e-9, ex_price
    finally:
        portfolio.DATA = orig_data

# 11b. v3 trail_only: skips fixed target (120), trails stop with TRAIL_ATR*atr
with tempfile.TemporaryDirectory() as tmp:
    portfolio.DATA = tmp
    try:
        sig_tr = {"ticker": "TRL.NS", "market": "IN", "action": "BUY",
                  "entry": 100.0, "target": 120.0, "stop_loss": 90.0,
                  "atr": 4.0, "trail_only": True, "confidence": 75, "veto_reasons": []}
        res_tr = portfolio.consider_signal(sig_tr, sector="Energy")
        assert res_tr["opened"], res_tr
        assert portfolio.check_exits("IN", {"TRL.NS": 130.0}) == []  # target skipped
        trl_pos = [p for p in portfolio.open_positions("IN") if p["ticker"] == "TRL.NS"][0]
        from core.portfolio import TRAIL_ATR  # merged v3 width
        assert abs(trl_pos["stop_loss"] - (130.0 - TRAIL_ATR * 4.0)) < 1e-9, trl_pos
    finally:
        portfolio.DATA = orig_data

# 12. Paper ledger SignalRecord provenance columns migrated & written
orig_pdb = paper.DB
with tempfile.TemporaryDirectory() as tmp:
    paper.DB = os.path.join(tmp, "paper.db")
    try:
        paper.record({
            "market": "US", "ticker": "AAPL", "action": "BUY",
            "entry": 200.0, "target": 230.0, "stop_loss": 185.0,
            "confidence": 75, "risk_reward": 2.0, "veto_reasons": [],
            "price_source": "daily_close", "quote_time": "2026-12-24",
            "fundamental_score": 80.0, "technical_score": 70.0,
            "agents": {"news": {"score": 55.0}, "sentiment": {"score": 52.0}},
            "debate": {"debate_modifier": 2.5},
        })
        rows = paper.open_signals()
        assert len(rows) == 1
        c = paper._db()
        cols = {r[1] for r in c.execute("PRAGMA table_info(signals)")}
        c.close()
        assert {"git_sha", "config_hash", "idem_key", "f_score", "t_score",
                "n_score", "s_score", "debate_modifier"} <= cols, cols
    finally:
        paper.DB = orig_pdb

print("test_enhancements OK")
