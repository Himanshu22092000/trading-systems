# Agent swarm architecture

Added 25 Dec 2026. The 12 deterministic agents used to run as a
sequential pipeline per stock. They now run as a fan-out / fan-in
swarm with structured votes, quorum rules and a dissent penalty.
Signals + paper only; no LLM swarm, no paid APIs, no broker orders.

```
                 1000-stock universe (Nifty 1000 / S&P 500)
                              |
                    stage 1: parallel bars + technicals
                    liquidity prefilter -> top-100 shortlist
                              |
              sector pods (parallel, bounded ThreadPool)
        +----------+----------+----------+----------+
        | pod:     | pod:     | pod:     | pod:     |   per name:
        | Financial| Tech     | Pharma   | Energy   |   agent swarm
        +----------+----------+----------+----------+
                              |
        per-name swarm (core/swarm.py + agents/pipeline.py)

   analyst pod (parallel standalone)   persona pod
   fundamentals  technical             Buffett  Graham
   news          sentiment             Lynch    Taleb
            \              /
             adversarial: bull vs bear debate
                          |
             trader proposal (entry/target/stop)
                          |
             GATEKEEPERS (sequential, supreme)
             risk veto -> portfolio manager
                          |
             swarm consensus (quorum + dissent)
             BUY only if quorum met AND veto clear
```

## Votes

Every agent emits one structured vote, recorded in the signal record
and the paper ledger (`swarm_consensus` column) for audit:

```json
{"agent": "Graham (margin of safety)", "pod": "persona",
 "ticker": "BEL.NS", "action": "SELL", "score": 25.0,
 "confidence": 50, "evidence": ["PE=..."],
 "dissent_reason": "PE=..."}
```

Analyst vote: BUY at score >= 60, SELL below 45, else HOLD
(news/sentiment are damped to 25-75, so 60 is a real bullish read).
Persona votes keep their existing BUY/HOLD/SELL thresholds.

## Quorum rules (all must hold for BUY)

| Pod | Rule |
|---|---|
| Analysts | >= 2 BUY and BUY > SELL (non-abstaining) |
| Personas | >= 1 BUY, <= 1 SELL, mean persona score >= 55 |
| Debate | verdict not bear |
| Gatekeeper | no hard-veto reasons (fundamentals, red flags, liquidity, RR, extension, stale...) |

Quorum failure downgrades BUY -> HOLD with reason
`swarm_quorum_failed:<pods>`. The swarm can **only downgrade** — a
vetoed HOLD can never be upgraded by consensus. On 25 Dec closed-market
data this blocked 4 of 52 India shortlist BUYs (CMPDI, CYIENT,
ASTERDM, BBOX) and 9 of 61 US shortlist BUYs.

## Consensus confidence

`mean vote score - dissent penalty`, capped at 85.
Dissent penalty = dispersion beyond sd 15 ( /5 ) + 3 per SELL vote.
This is a *separate* number from engine confidence (35F/30T/20N/15S);
both are printed (`conf` and `cons`). Neither is a probability.

## Determinism

Results are collected by input index, never completion order; votes
are sorted by (pod, agent) before aggregation; aggregation is counts,
means and dispersion only. Same inputs -> byte-identical consensus,
verified by shuffled-order tests (`tests/test_swarm.py`).

## Failure handling

- Agent raises or times out -> **ABSTAIN** vote with the error as
  dissent reason; quorum denominator shrinks; scan never crashes.
- A whole ticker failing in the sector-pod fan-out -> error row,
  other names unaffected.
- Pod timeouts: analyst pod 30s standalone, per-name 120s in scan.
  (Threads cannot be killed; a timed-out result is discarded.)

## Parallelism and timing

Scan path parallelises across names (sector pods, 10 workers);
standalone `analyse()` parallelises across analyst agents. Nested
parallelism was measured and removed (thread overhead, GIL-bound
indicators). Warm full scan, closed market, 25 Dec 2026:
IN ~5.7-6.0s (was ~5.4s sequential), US ~5.7-6.0s — roughly neutral,
slightly slower; the win is structure/auditability, not speed.
Cold scans remain dominated by data fetch + cache.

## CLI

```
python run.py swarm IN|US [--core] [--top N]   # consensus + dissent table, read-only
python run.py IN|US                            # digest scan, now prints swarm agreement/dissent
```

## Honest limits

- Agents are deterministic rules, not independent minds: analyst and
  persona votes share inputs (fundamentals feed both), so agreement
  is weaker evidence than the vote count suggests.
- Quorum thresholds are judgement calls, not backtest-proven; the
  2-week paper test + shadow ledger will show whether quorum-blocked
  names would have done better or worse.
- No LLM debate swarm: narrative debate remains the digest agent's
  job, outside the deterministic core.
