"""Single source of truth for system configuration (Phase 1, 29 Dec 2026).

The former config/*.yaml files were never loaded by code and were removed
to stop config drift. Every live/backtest/paper constant that matters for
measurement parity lives here and is imported by the code paths below.
No secrets, no API keys anywhere in this repo.
"""
from dataclasses import dataclass

@dataclass
class MarketConfig:
    code: str; currency: str; timezone: str; index_ticker: str
    virtual_capital: float
    # Execution-cost parity (fractions, not percent):
    #   fee_round_trip = broker/exchange/tax fees for buy+sell
    #   fx_round_trip  = FX conversion spread for buy+sell (US only:
    #                    ~0.30%/order observed via INDmoney, Dec 2026)
    #   slippage       = per side, applied to entry AND exit fills
    # India total = 0.12 + 2*0.15 = 0.42% RT.
    # US total    = 0.05 + 0.60 FX + 2*0.10 = 0.85% RT
    #               (= 0.25% baseline excl. FX, plus 0.60% FX buffer).
    fee_round_trip: float; fx_round_trip: float = 0.0
    slippage: float = 0.0015
    min_adtv: float = 0; min_price: float = 0
    max_positions: int = 10; max_position_pct: float = 15.0
    max_sector_pct: float = 25.0; max_gross_exposure_pct: float = 90.0

    @property
    def total_round_trip_cost(self) -> float:
        """All-in round-trip cost fraction incl. both-side slippage."""
        return self.fee_round_trip + self.fx_round_trip + 2 * self.slippage

MARKETS = {
    "IN": MarketConfig("IN", "INR", "Asia/Kolkata", "^NSEI", 1_000_000,
                       fee_round_trip=0.0012, fx_round_trip=0.0,
                       slippage=0.0015, min_adtv=5e7, min_price=20),
    "US": MarketConfig("US", "USD", "America/New_York", "^GSPC", 10_000,
                       fee_round_trip=0.0005, fx_round_trip=0.0060,
                       slippage=0.0010, min_adtv=5e6, min_price=5),
}

@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 1.0        # of virtual capital, to stop-loss
    max_daily_loss_pct: float = 3.0        # halt new paper entries beyond this
    max_drawdown_halt_pct: float = 15.0    # halt new entries at/above this DD
    # Drawdown halt reset rule (hysteresis): once halted, entries stay
    # blocked until equity recovers to within this % of the prior peak.
    # Prevents both permanent halt and flip-flopping at the 15% line.
    drawdown_reset_pct: float = 5.0
    max_new_positions_per_day: int = 3
    max_daily_risk_pct: float = 2.0
    min_confidence_buy: int = 65
    min_risk_reward: float = 1.8
    min_fundamental: float = 55
    confidence_cap: int = 85
    correlation_cap: float = 0.85           # reject adds above this avg corr
    trail_atr: float = 4.0                  # paper + backtest trailing stop
    max_hold_days: int = 120                # backtest time exit (bars)

@dataclass
class ScoringWeights:
    fundamental: float = 0.35; technical: float = 0.30
    news: float = 0.20; sentiment: float = 0.15
    divergence_threshold: float = 35.0
    divergence_penalty_per_point: float = 0.30
    debate_modifier_cap: float = 10.0
    stale_feed_penalty: float = 10.0

RISK = RiskConfig()
WEIGHTS = ScoringWeights()
# Actual cache TTLs used in code: core/data.py (ohlcv/fundamentals/edgar),
# core/news.py CACHE_TTL=300s.
CACHE_TTL_H = {"ohlcv": 12, "fundamentals": 24, "news_min": 5, "edgar": 24 * 7}
