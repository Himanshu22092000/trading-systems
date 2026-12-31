"""Corrupt clamp inputs fail closed: non-list/non-dict positions and
missing values crashed sector_cap_reason, bool equity/new_value counted
as 1/0 money, a bare-string ticker list returned other tickers' sectors
per character, "../" tickers escaped the cache dir, and corrupt
frames/min_history crashed turbulence_blocked_dates."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.clamps import (sector_cap_reason, cached_sector_map,
                         turbulence_blocked_dates)

HELD = [{"sector": "Tech", "value": 24}]
# Valid behaviour unchanged.
assert sector_cap_reason(HELD, 100, 2, "Tech", 25) == ["sector_cap"]
assert sector_cap_reason(HELD, 100, 0.5, "Tech", 25) == []
assert sector_cap_reason(HELD, 100, 2, None, 25) == []
assert cached_sector_map(["ZZZZNOPE"]) == {"ZZZZNOPE": None}

# Corrupt positions/sector/bools never pass and never crash.
for bad_pos in (None, "Tech", 42, ["x"], [None],
                [{"sector": "Tech"}], [{"sector": "Tech", "value": True}]):
    assert sector_cap_reason(bad_pos, 100, 1, "Tech") == \
        ["invalid_sector_exposure"], bad_pos
assert sector_cap_reason(HELD, True, 1, "Tech")
assert sector_cap_reason(HELD, 100, True, "Tech")
assert sector_cap_reason(HELD, 100, 1, ["Tech"])
# Other-sector rows without a value do not bind this sector's cap.
assert sector_cap_reason([{"sector": "Energy"}], 100, 1, "Tech") == []

# Ticker list corruption: no per-character sectors, no crash, no escape.
assert cached_sector_map("NVDA") == {}
assert cached_sector_map(None) == {}
assert cached_sector_map([None, 42, ["x"], "../../etc/passwd", ""]) == \
    {None: None, 42: None, "../../etc/passwd": None, "": None}

# Turbulence gate: corrupt containers/frames/history abstain, no crash.
assert turbulence_blocked_dates(None) == {}
assert turbulence_blocked_dates({"A": object()}) == {}
for bad in (float("nan"), float("inf"), "120", True, 0, -5, 12.5):
    assert turbulence_blocked_dates({}, min_history=bad) == {}, bad
print("ok")
