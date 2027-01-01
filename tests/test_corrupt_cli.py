"""Corrupt CLI args fail closed: unknown market must never scan the
wrong universe under a bogus label or create a stray paper DB, and
missing/non-numeric option values must not crash with a traceback."""
import os, sys, io, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import run

def main_quiet(argv):
    with contextlib.redirect_stdout(io.StringIO()):
        return run.main(argv)

# Unknown market rejected for every market command (no scan/paper run).
for cmd in ("scan", "backtest", "evaluate", "swarm", "paper",
            "autotrade", "calendar"):
    assert main_quiet([cmd, "XX"]) == 1, cmd
    assert main_quiet([cmd, "../../evil"]) == 1, cmd

# Missing / non-numeric option values: usage + 1, not IndexError/ValueError.
for argv in (["scan", "IN", "--top"], ["scan", "IN", "--top", "abc"],
             ["swarm", "US", "--top"],
             ["backtest", "IN", "--years"], ["backtest", "IN", "--years", "x"],
             ["backtest", "IN", "--cost-mult", "x"],
             ["evaluate", "US", "--years", "1.5"],
             ["odds"], ["odds", "AAPL", "--entry"],
             ["odds", "AAPL", "--entry", "abc"],
             ["mirror-confirm"], ["mirror-confirm", "alpaca", "AAPL"],
             ["quote"], []):
    assert main_quiet(argv) == 1, argv

# Valid invocation still works (calendar is offline).
assert main_quiet(["calendar", "IN"]) == 0
assert main_quiet(["calendar", "us"]) == 0

print("test_corrupt_cli OK")
