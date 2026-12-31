# Contributing

Thanks for helping improve Trading Systems.

## Ground rules

- Paper trading and research only. Do not add live broker order placement.
- No API keys, credentials, or personal financial data in code, tests, or issues.
- Fail closed on corrupt or missing market data: unknown inputs must block a
  signal, never silently pass a gate.
- Every behaviour change needs a regression test in `tests/`.
- Keep claims honest: do not describe the system as profitable or ready unless
  the Phase 4 gate passes on out-of-sample and forward paper evidence.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install pandas numpy yfinance
for t in tests/test_*.py; do .venv/bin/python $t; done
```

Open an issue describing the problem and evidence before large changes.
Small, tested pull requests are preferred.
