"""Deterministic scoring, gates and risk veto. No LLM, no network."""
from dataclasses import dataclass, field

@dataclass
class Scores:
    fundamental: float; technical: float; news: float; sentiment: float
    debate_modifier: float = 0.0; stale_feeds: int = 0

def confidence(s: Scores) -> int:
    raw = 0.35*s.fundamental + 0.30*s.technical + 0.20*s.news + 0.15*s.sentiment
    div = abs(s.technical - s.fundamental)
    if div > 35: raw -= 0.30 * (div - 35)
    raw += max(-10, min(10, s.debate_modifier)) - 10*s.stale_feeds
    return max(0, min(85, round(raw)))  # cap: no signal is >85 without live debate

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
        risk = self.entry - self.stop_loss
        return (self.target - self.entry)/risk if risk > 0 else 0.0

def veto_reasons(c: Candidate, s: Scores) -> list:
    r = []
    if s.fundamental < 55: r.append("fundamentals_below_55")
    if c.red_flags: r.append("red_flags:" + ",".join(c.red_flags))
    if confidence(s) < 65: r.append("confidence_below_65")  # BUY bar = High band; backtest parity
    if c.market == "IN" and (c.adtv < 5e7 or c.entry < 20): r.append("illiquid_in")
    if c.market == "US" and (c.adtv < 5e6 or c.entry < 5): r.append("illiquid_us")
    if c.risk_reward < 1.8: r.append("risk_reward_below_1.8")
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
