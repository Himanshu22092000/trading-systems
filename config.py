"""Central configuration. No secrets, no API keys anywhere in this repo."""
from dataclasses import dataclass, field

@dataclass
class MarketConfig:
    code: str; currency: str; timezone: str; index_ticker: str
    virtual_capital: float; fee_round_trip: float; slippage: float = 0.0015
    min_adtv: float = 0; min_price: float = 0
    max_positions: int = 10; max_position_pct: float = 15.0
    max_sector_pct: float = 25.0; max_gross_exposure_pct: float = 90.0

MARKETS = {
    "IN": MarketConfig("IN", "INR", "Asia/Kolkata", "^NSEI", 1_000_000, 0.0012,
                       min_adtv=5e7, min_price=20),
    "US": MarketConfig("US", "USD", "America/New_York", "^GSPC", 10_000, 0.0005,
                       min_adtv=5e6, min_price=5),
}

@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 1.0        # of virtual capital, to stop-loss
    max_daily_loss_pct: float = 3.0        # halt new paper entries beyond this
    max_drawdown_halt_pct: float = 15.0    # halt + review
    min_confidence_buy: int = 50
    min_risk_reward: float = 1.8
    min_fundamental: float = 55
    confidence_cap: int = 85
    correlation_cap: float = 0.85           # reject adds above this avg corr

@dataclass
class ScoringWeights:
    fundamental: float = 0.35; technical: float = 0.30
    news: float = 0.20; sentiment: float = 0.15

RISK = RiskConfig()
WEIGHTS = ScoringWeights()
CACHE_TTL_H = {"ohlcv": 12, "fundamentals": 24, "news_min": 30, "edgar": 24 * 7}
