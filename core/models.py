"""Typed schemas shared by live scan, backtest and paper ledger.
A SignalRecord is immutable once written: it stores the inputs (scores,
levels, veto) plus provenance (git sha, config hash, data date) so any
historical call can be replayed and audited exactly (AI-Trader lesson)."""
import hashlib, json, math, subprocess, os
from dataclasses import dataclass, field, asdict

VERSION = "2.0.0"

def _git_sha():
    try:
        root = os.path.join(os.path.dirname(__file__), "..")
        return subprocess.check_output(
            ["git", "-C", root, "rev-parse", "--short", "HEAD"],
            text=True, timeout=5).strip()
    except Exception:
        return "unknown"

def config_hash():
    try:
        from config import MARKETS, RISK, WEIGHTS
        blob = json.dumps({"markets": {k: asdict(v) for k, v in MARKETS.items()},
                           "risk": asdict(RISK), "weights": asdict(WEIGHTS)},
                          sort_keys=True)
    except Exception:
        blob = VERSION
    return hashlib.sha256(blob.encode()).hexdigest()[:12]

def idempotency_key(market, date_str, symbol, version=VERSION):
    """One paper entry per market+date+symbol+version, ever. Cron retries
    and double-runs reconcile to the same key instead of double-entering
    (NOFX reconciliation lesson)."""
    return hashlib.sha256(
        f"{market}|{date_str}|{symbol}|{version}".encode()).hexdigest()[:24]

@dataclass
class Snapshot:
    """Point-in-time inputs for one ticker. Backtest and live both build
    this; core.engine is a pure Snapshot -> Signal function."""
    ticker: str; market: str; as_of: str
    fundamental: float; technical: float; news: float; sentiment: float
    entry: float; target: float; stop_loss: float; adtv: float
    red_flags: list = field(default_factory=list)
    debate_modifier: float = 0.0; stale_feeds: int = 0
    earnings_within_48h: bool = False; circuit_last_session: bool = False

@dataclass
class SignalRecord:
    ticker: str; market: str; action: str
    entry: float; target: float; stop_loss: float
    confidence: int; risk_reward: float
    scores: dict; veto_reasons: list
    as_of: str; version: str = VERSION
    git_sha: str = field(default_factory=_git_sha)
    config_hash: str = field(default_factory=config_hash)
    idempotency_key: str = ""

    def __post_init__(self):
        if not self.idempotency_key:
            # Corrupt as_of (None/non-string) must not crash the audit
            # record; unknown date keys as empty, never a guessed date.
            day = self.as_of[:10] if isinstance(self.as_of, str) else ""
            self.idempotency_key = idempotency_key(
                self.market, day, self.ticker, self.version)

    def to_json(self):
        # Non-finite floats would emit bare NaN/Infinity tokens (invalid
        # JSON, unparseable by strict readers) into the audit record.
        # Unknown values serialise as null instead.
        def clean(v):
            if isinstance(v, float) and not math.isfinite(v):
                return None
            if isinstance(v, dict):
                return {k: clean(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [clean(x) for x in v]
            return v
        return json.dumps(clean(asdict(self)), sort_keys=True, allow_nan=False)

def snapshot_to_signal(snap: Snapshot, proposed="BUY") -> SignalRecord:
    from .engine import Scores, Candidate, signal
    c = Candidate(snap.ticker, snap.market, snap.entry, snap.target,
                  snap.stop_loss, adtv=snap.adtv, red_flags=snap.red_flags,
                  earnings_within_48h=snap.earnings_within_48h,
                  circuit_last_session=snap.circuit_last_session)
    s = Scores(snap.fundamental, snap.technical, snap.news, snap.sentiment,
               debate_modifier=snap.debate_modifier,
               stale_feeds=snap.stale_feeds)
    out = signal(c, s, proposed=proposed)
    return SignalRecord(
        ticker=snap.ticker, market=snap.market, action=out["action"],
        entry=snap.entry, target=snap.target, stop_loss=snap.stop_loss,
        confidence=out["confidence"], risk_reward=out["risk_reward"],
        scores={"F": snap.fundamental, "T": snap.technical,
                "N": snap.news, "S": snap.sentiment,
                "debate": snap.debate_modifier},
        veto_reasons=out["veto_reasons"], as_of=snap.as_of)
