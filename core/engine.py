"""Deterministic scoring, gates and risk veto. No LLM, no network."""
from dataclasses import dataclass, field
import math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import MARKETS, RISK, WEIGHTS

@dataclass
class Scores:
    fundamental: float; technical: float; news: float; sentiment: float
    debate_modifier: float = 0.0; stale_feeds: int = 0

def _finite(*values) -> bool:
    # Real numbers only: a numeric string passed float() here, then
    # crashed the arithmetic/comparisons below (scan down). Corrupt
    # types are invalid data, fail closed.
    return all(isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(v) for v in values)

def confidence(s: Scores) -> int:
    # Non-finite scores are corrupt data, not a signal: NaN used to crash
    # round(), inf pinned confidence at the cap, and a NaN debate_modifier
    # clamped to +cap (min(cap, NaN) keeps cap). Fail closed at 0.
    if not _finite(s.fundamental, s.technical, s.news, s.sentiment,
                   s.debate_modifier, s.stale_feeds):
        return 0
    raw = (WEIGHTS.fundamental*s.fundamental + WEIGHTS.technical*s.technical
           + WEIGHTS.news*s.news + WEIGHTS.sentiment*s.sentiment)
    div = abs(s.technical - s.fundamental)
    if div > WEIGHTS.divergence_threshold:
        raw -= WEIGHTS.divergence_penalty_per_point * (div - WEIGHTS.divergence_threshold)
    raw += (max(-WEIGHTS.debate_modifier_cap,
                min(WEIGHTS.debate_modifier_cap, s.debate_modifier))
            - WEIGHTS.stale_feed_penalty*s.stale_feeds)
    return max(0, min(RISK.confidence_cap, round(raw)))

@dataclass
class Candidate:
    ticker: str; market: str  # 'IN' or 'US'
    entry: float; target: float; stop_loss: float
    adtv: float  # INR for IN, USD for US
    red_flags: list = field(default_factory=list)
    earnings_within_48h: bool = False
    circuit_last_session: bool = False
    extended: bool = False  # price > EMA20 x1.08: chasing, vetoed

    @property
    def risk_reward(self) -> float:
        if not _finite(self.entry, self.target, self.stop_loss):
            return 0.0  # inf target used to give RR=inf and pass the veto
        risk = self.entry - self.stop_loss
        return (self.target - self.entry)/risk if risk > 0 else 0.0

def veto_reasons(c: Candidate, s: Scores) -> list:
    r = []
    # NaN comparisons are False, so NaN adtv/entry/fundamental used to slip
    # past every threshold below. Name corrupt inputs explicitly.
    if not _finite(s.fundamental, s.technical, s.news, s.sentiment,
                   s.debate_modifier):
        r.append("invalid_scores")
    if not _finite(c.entry, c.target, c.stop_loss, c.adtv):
        r.append("invalid_market_data")
    if _finite(s.fundamental) and s.fundamental < RISK.min_fundamental:
        r.append("fundamentals_below_55")
    # Corrupt red_flags (bare string, non-string items) crashed the join
    # or exploded into per-character flags; normalise, never drop a flag.
    flags = ([c.red_flags] if isinstance(c.red_flags, str)
             else [str(f) for f in c.red_flags]
             if isinstance(c.red_flags, (list, tuple))
             else [str(c.red_flags)] if c.red_flags else [])
    if flags: r.append("red_flags:" + ",".join(flags))
    if confidence(s) < RISK.min_confidence_buy: r.append("confidence_below_65")
    mkt = MARKETS.get(c.market)
    if mkt is None:
        r.append("invalid_market")  # unknown market crashed with KeyError
    elif _finite(c.adtv, c.entry) and (c.adtv < mkt.min_adtv
                                       or c.entry < mkt.min_price):
        r.append(f"illiquid_{str(c.market).lower()}")
    if c.risk_reward < RISK.min_risk_reward: r.append("risk_reward_below_1.8")
    if c.earnings_within_48h: r.append("earnings_within_48h")
    if c.circuit_last_session: r.append("circuit_last_session")
    if c.extended: r.append("extended_above_ema20_8pct")
    return r

def signal(c: Candidate, s: Scores, proposed: str = "BUY") -> dict:
    conf = confidence(s)
    reasons = veto_reasons(c, s) if proposed == "BUY" else []
    action = "HOLD" if reasons else proposed
    return {"ticker": c.ticker, "market": c.market, "action": action,
            "entry": c.entry, "target": c.target, "stop_loss": c.stop_loss,
            "confidence": conf, "risk_reward": round(c.risk_reward, 2),
            "veto_reasons": reasons}
