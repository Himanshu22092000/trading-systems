"""Persona agents (ai-hedge-fund style): deterministic metrics, structured votes.
Each returns {signal, confidence, reasoning}. No LLM needed for the vote;
the debate layer (Muse in digest) reads these."""
import math

def _vote(name, score, why):
    # Fail closed: min(100, NaN) returns 100, a fake max-bullish vote.
    if isinstance(score, bool) or not isinstance(score, (int, float)) \
            or not math.isfinite(score):
        score = 50
    score = max(0, min(100, score))
    sig = "BUY" if score >= 65 else ("SELL" if score <= 35 else "HOLD")
    return {"agent": name, "signal": sig, "confidence": int(abs(score-50)*2),
            "score": round(score,1), "reasoning": why}

def _num(value):
    """Finite float or None. Corrupt fundamentals are missing data:
    inf ROE/revenue-growth otherwise earned bullish bonuses, and a
    non-numeric value crashed the committee (and the scan)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None

def buffett(fund: dict, fs: float):
    # Guard before min(100, s): min(100, NaN) returns 100.
    # Bool/out-of-range fs is corrupt, not a real fundamental score:
    # True read as score 1 (SELL, confidence 98), 1000 clamped to a
    # fake max-bullish 100. Neutral base; fund bonuses still apply.
    s = fs if not isinstance(fs, bool) and isinstance(fs, (int, float)) \
        and math.isfinite(fs) and 0 <= fs <= 100 else 50
    fund = fund if isinstance(fund, dict) else {}
    roe = _num(fund.get("returnOnEquity"))
    de = _num(fund.get("debtToEquity"))
    if roe is not None and roe > 0.15: s += 10
    if de is not None and 0 <= de < 50: s += 5
    return _vote("Buffett (moat/quality)", min(100, s), "ROE, low debt, durable margins")

def graham(fund: dict, fs: float):
    fund = fund if isinstance(fund, dict) else {}
    s = 50; pe = _num(fund.get("trailingPE")); de = _num(fund.get("debtToEquity"))
    if pe is not None and 0 < pe < 15: s += 25
    elif pe is not None and (pe > 40 or pe < 0): s -= 25
    if de is not None and 0 <= de < 100: s += 10
    return _vote("Graham (margin of safety)", max(0, min(100, s)), f"PE={pe}")

def lynch(fund: dict, fs: float):
    fund = fund if isinstance(fund, dict) else {}
    s = 50; rg, pe = _num(fund.get("revenueGrowth")), _num(fund.get("trailingPE"))
    if rg and rg > 0.15: s += 20
    if rg and pe and pe > 0 and rg*100/pe > 1: s += 15  # PEG < 1
    return _vote("Lynch (growth at reasonable price)", max(0,min(100,s)), f"rev growth={rg}, PE={pe}")

def taleb(factors: dict):
    s = 60
    factors = factors if isinstance(factors, dict) else {}
    vol = _num(factors.get("volatility_20d"))
    dist = _num(factors.get("distance_52w_high"))
    if vol is None or dist is None:
        return _vote("Taleb (tail risk)", 50, "non-finite factors")
    if vol > 0.45: s -= 30
    if dist < -0.30: s -= 20
    return _vote("Taleb (tail risk)", max(0,s), f"vol={vol:.2f}")

def committee(fund, fs, factors):
    votes = [buffett(fund,fs), graham(fund,fs), lynch(fund,fs), taleb(factors)]
    avg = sum(v["score"] for v in votes)/len(votes)
    # Dispersion penalty (ai-hedge-fund disagreement lesson): when personas
    # strongly disagree, conviction is worth less, whichever way it points.
    dispersion = (sum((v["score"]-avg)**2 for v in votes)/len(votes)) ** 0.5
    penalty = max(0.0, (dispersion - 15) / 10)  # 0 below sd15, grows after
    modifier = (avg-50)/5
    modifier = modifier - penalty if modifier > 0 else modifier + penalty/2
    return {"votes": votes, "committee_score": round(avg,1),
            "dispersion": round(dispersion,1),
            "debate_modifier": round(max(-10, min(10, modifier)),1)}
