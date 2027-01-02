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
    slippage: float = 0.0015  # base per-side, mid-liquidity bucket
    # ADTV-scaled slippage (Gemini gap fix, 29 Dec 2026): tuple of
    # (min_adtv_in_market_currency, per_side_slippage), descending.
    # Unknown/missing ADTV fails conservative = highest bucket.
    slippage_buckets: tuple = ()
    min_adtv: float = 0; min_price: float = 0
    max_positions: int = 10; max_position_pct: float = 15.0
    max_sector_pct: float = 25.0; max_gross_exposure_pct: float = 90.0

    @property
    def total_round_trip_cost(self) -> float:
        """Base all-in RT cost fraction (mid bucket, both-side slip)."""
        return self.fee_round_trip + self.fx_round_trip + 2 * self.slippage

    def slippage_for(self, adtv=None) -> float:
        """Per-side slippage by 20d ADTV bucket. Corrupt/unknown ADTV
        gets the most conservative (highest) bucket, never the cheapest."""
        import math
        if not self.slippage_buckets:
            return self.slippage
        # Real numbers only: a string ADTV ("1e10") parsed by float()
        # faked top liquidity and got the cheapest bucket, understating
        # costs; bool is not a volume either.
        if isinstance(adtv, bool) or not isinstance(adtv, (int, float)):
            a = float("nan")
        else:
            a = float(adtv)
        if not math.isfinite(a) or a <= 0:
            return max(v for _, v in self.slippage_buckets)
        for min_adtv, slip in self.slippage_buckets:
            if a >= min_adtv:
                return slip
        return max(v for _, v in self.slippage_buckets)

    def total_cost_for(self, adtv=None) -> float:
        return (self.fee_round_trip + self.fx_round_trip
                + 2 * self.slippage_for(adtv))

MARKETS = {
    # IN buckets (ADTV Rs): >=100cr 0.10%/side, >=25cr 0.15%,
    # >=10cr 0.20%, >=5cr (gate floor) 0.30% -> RT 0.32/0.42/0.52/0.72%.
    "IN": MarketConfig("IN", "INR", "Asia/Kolkata", "^NSEI", 1_000_000,
                       fee_round_trip=0.0012, fx_round_trip=0.0,
                       slippage=0.0015, min_adtv=5e7, min_price=20,
                       slippage_buckets=((1e9, 0.0010), (2.5e8, 0.0015),
                                         (1e8, 0.0020), (5e7, 0.0030))),
    # US buckets (ADTV $): >=100M 0.05%/side, >=25M 0.10%, >=5M 0.15%
    # -> RT incl FX 0.75/0.85/0.95%.
    "US": MarketConfig("US", "USD", "America/New_York", "^GSPC", 10_000,
                       fee_round_trip=0.0005, fx_round_trip=0.0060,
                       slippage=0.0010, min_adtv=5e6, min_price=5,
                       slippage_buckets=((1e8, 0.0005), (2.5e7, 0.0010),
                                         (5e6, 0.0015))),
}

@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 1.0        # of virtual capital, to stop-loss
    max_daily_loss_pct: float = 3.0        # halt new paper entries beyond this
    max_drawdown_halt_pct: float = 15.0    # halt new entries at/above this DD
    # Drawdown halt reset rule (hysteresis): once halted, entries stay
    # blocked until equity recovers to within this % of the prior peak.
    # Prevents flip-flopping at the 15% line.
    drawdown_reset_pct: float = 5.0
    # Cooling-off rebase: if a halt lasts this many calendar days
    # without recovering to drawdown_reset_pct (flat equity after
    # positions close can NEVER recover -> permanent lockout, found
    # 30 Dec 2026), rebase the active peak to current equity and
    # resume entries; next halt is a fresh 15% from the rebased peak.
    drawdown_rebase_days: int = 30
    max_new_positions_per_day: int = 3
    max_daily_risk_pct: float = 2.0
    min_confidence_buy: int = 65
    min_risk_reward: float = 1.8
    min_fundamental: float = 55
    confidence_cap: int = 74  # Phase3: 75-85 bucket underperformed 65-74 both mkts (docs/PHASE3_RESULTS.md); flattened, not reweighted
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
@dataclass
class ExitConfig:
    """Phase 2 exit variants. Default chosen by A/B evidence in
    docs/PHASE2_EXITS.md, not by assumption. Variants:
    trail_only | full_target | partial (50% at partial_r, stop->breakeven,
    remainder trail partial_trail_atr). Structural time-stop: exit if
    unrealised < time_stop_min_r after time_stop_bars bars.
    Thesis exits: close<EMA50 / fundamental red flag / severe news."""
    variant: str = "trail_only"  # A/B 29Dec: partial/full worse both mkts
    partial_r: float = 1.75
    partial_frac: float = 0.5
    partial_trail_atr: float = 2.5
    full_target_r: float = 2.5
    time_stop_bars: int = 30  # sensitivity 15/20/30: 30 least-bad both mkts
    time_stop_min_r: float = 0.5
    thesis_ema50_exit: bool = False  # A/B: single-close EMA50 exit destroyed expectancy; red-flag/news thesis stays on

EXIT = ExitConfig()

# Fill-timing parity rule (Gemini gap fix): backtest signal at close T
# fills at open T+1 + ADTV slippage. Paper cannot time-travel to T+1
# open, so paper fills at the signal quote (fresh Yahoo 1m, NSE may lag
# ~15m, or labelled daily close) + same ADTV slippage, and records
# fill_time/fill_source/quote_time/quote_age/delayed_flag per position
# so divergence is measured, not hidden. Exit fills: stop/target level
# (gap-through = actual price) - slippage, stop before target same bar.
FILL_RULE = ("shared contract core/execution.py: signal_close_T -> "
             "fill open_T+1+adtv_slip (paper pending queue, next daily "
             "bar); daily-bar OHLC exits stop-first gap-through")
# Freeze lifted by user 30 Dec 2026 for self-improvement loop /
# auto-approval. Phase 4 gate still FAIL; no profit claim until it
# passes. This Phase A work is parity only, zero strategy tuning.
VALIDATION_FREEZE = False
# Extended forward paper window (Gemini: 11 days cannot yield 20 closed
# swing trades): until 20 closed per market or 6 weeks, whichever later,
# hard review date below. Exits are NOT warped to hit the count.
PAPER_WINDOW = {"start": "2026-12-28", "min_closed_per_market": 20,
                "min_weeks": 6, "review_date": "2027-02-13"}
CACHE_TTL_H = {"ohlcv": 12, "fundamentals": 24, "news_min": 5, "edgar": 24 * 7}
