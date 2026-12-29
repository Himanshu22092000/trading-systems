"""India universe: Nifty 1000 (full) + CORE 20 quick list.

UNIVERSE = Nifty 1000 constituents from india/nifty1000.txt
(source: NSE Indices official ind_nifty1000_list.csv, retrieved
2026-12-29; exactly 1000 symbols, superset of the old Nifty 500).
CORE = original 20 large-caps, kept for quick tests / --core scans.
Survivorship warning: today's constituents backtested over history
overstate returns (dead names are missing) — see docs/BACKTEST.md.
"""
import os

CORE = ["RELIANCE.NS","TCS.NS","HDFCBANK.NS","INFY.NS","ICICIBANK.NS","SBIN.NS",
 "BHARTIARTL.NS","ITC.NS","LT.NS","HINDUNILVR.NS","BEL.NS","HAL.NS","TITAN.NS",
 "LUPIN.NS","CIPLA.NS","MARUTI.NS","BAJAJFINSV.NS","ADANIENT.NS","NTPC.NS","POWERGRID.NS"]

def _load(fname):
    path = os.path.join(os.path.dirname(__file__), fname)
    with open(path) as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]

UNIVERSE = _load("nifty1000.txt")
INDEX = "^NSEI"  # Nifty 50
