"""US universe: S&P 500 (full) + CORE 20 quick list.

UNIVERSE = S&P 500 constituents from us/sp500.txt (503 lines incl.
multiple share classes; source: Wikipedia List of S&P 500 companies,
retrieved 2026-12-25; BRK.B -> BRK-B Yahoo style).
CORE = original 20 mega-caps, kept for quick tests / --core scans.
Survivorship warning: today's constituents backtested over history
overstate returns (dead names are missing) — see docs/BACKTEST.md.
"""
import os

CORE = ["MSFT","AAPL","NVDA","AMZN","GOOGL","META","AVGO","BRK-B","JPM","V",
 "UNH","XOM","MA","PG","HD","COST","MRK","PEP","KO","WMT"]

def _load(fname):
    path = os.path.join(os.path.dirname(__file__), fname)
    with open(path) as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]

UNIVERSE = _load("sp500.txt")
INDEX = "^GSPC"  # S&P 500
WATCHLIST_ALERTS = {"NVDA": 125, "AVGO": 350, "GOOGL": 255}  # dip alerts only
