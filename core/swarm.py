"""Agent-swarm coordination layer (25 Dec 2026).

The 12 deterministic agents used to run as a sequential pipeline. The
swarm layer makes them a real fan-out/fan-in system:

  pods (parallel, bounded ThreadPool)
    analyst pod    fundamentals / technical / news / sentiment
    persona pod    Buffett / Graham / Lynch / Taleb
    adversarial    bull vs bear debate
  gatekeepers (sequential, supreme)
    trader proposal -> risk veto -> portfolio manager

Every agent emits a structured vote {agent, pod, ticker, action,
confidence, score, evidence, dissent_reason}. The coordinator aggregates
votes into a consensus with quorum rules and a dissent/dispersion
penalty. A BUY needs ALL of: analyst quorum, persona quorum, debate not
bear, and no risk veto. The hard veto stays supreme — the swarm can
only downgrade a BUY to HOLD, never upgrade past a veto.

Determinism: results are collected by index, never by completion
order; aggregation sorts votes by (pod, agent) and uses only sums /
counts / dispersion, so shuffled completion order gives byte-identical
consensus. No randomness, no LLM, no paid APIs.

Failure handling: an agent that raises (or times out) ABSTAINS — its
vote is recorded with action ABSTAIN and the error as dissent_reason.
Abstentions shrink the quorum denominator; they never crash a scan.
"""
import statistics
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

BUY, HOLD, SELL, ABSTAIN = "BUY", "HOLD", "SELL", "ABSTAIN"
# Analyst score -> vote. News/sentiment are damped to 25-75 by design,
# so 60 is a genuinely bullish analyst read; below 45 is bearish.
ANALYST_BUY_AT, ANALYST_SELL_BELOW = 60, 45


def vote(agent, pod, ticker, action, score, evidence, dissent_reason=None):
    """One structured swarm vote. Confidence = distance from neutral."""
    score = float(score)
    # Fail closed: min(100, NaN) returns 100, a fake max-bullish vote.
    if not math.isfinite(score):
        score = 50.0
    score = max(0.0, min(100.0, score))
    return {"agent": agent, "pod": pod, "ticker": ticker, "action": action,
            "score": round(score, 1),
            "confidence": int(round(abs(score - 50) * 2)),
            "evidence": list(evidence or []),
            "dissent_reason": dissent_reason}


def abstain(agent, pod, ticker, error):
    return {"agent": agent, "pod": pod, "ticker": ticker, "action": ABSTAIN,
            "score": 50.0, "confidence": 0, "evidence": [],
            "dissent_reason": f"abstain: {str(error)[:120]}"}


def _analyst_action(score):
    return BUY if score >= ANALYST_BUY_AT else \
        (SELL if score < ANALYST_SELL_BELOW else HOLD)


def analyst_votes(reports: dict, ticker: str) -> list:
    out = []
    for name in ("fundamentals", "technical", "news", "sentiment"):
        r = reports.get(name)
        if not r:
            out.append(abstain(name, "analyst", ticker, "no report"))
            continue
        action = _analyst_action(r["score"])
        dissent = None
        if action == SELL:
            dissent = f"{name} score {r['score']:.0f} bearish"
        if r.get("red_flags"):
            dissent = "red flags: " + ",".join(r["red_flags"])
        out.append(vote(name, "analyst", ticker, action, r["score"],
                        r.get("evidence", [])[:2], dissent))
    return out


def persona_votes(committee: dict, ticker: str) -> list:
    out = []
    for v in committee.get("votes", []):
        dissent = v["reasoning"] if v["signal"] == SELL else None
        out.append(vote(v["agent"], "persona", ticker, v["signal"],
                        v["score"], [v["reasoning"]], dissent))
    return out


def debate_vote(debate: dict, ticker: str) -> dict:
    verdict = debate.get("verdict", "split")
    action = BUY if verdict == "bull" else (SELL if verdict == "bear" else HOLD)
    score = 50 + debate.get("debate_modifier", 0) * 3  # modifier in [-10,10]
    dissent = "bear case won the debate" if verdict == "bear" else None
    return vote("bull_bear_debate", "adversarial", ticker, action, score,
                [f"verdict {verdict}, modifier {debate.get('debate_modifier')}"],
                dissent)


def gatekeeper_vote(risk: dict, ticker: str, veto_reasons: list) -> dict:
    approved = bool(risk.get("approved")) and not veto_reasons
    return vote("risk_gatekeeper", "gatekeeper", ticker,
                BUY if approved else HOLD, 80 if approved else 30,
                [f"risk approved={risk.get('approved')}"],
                None if approved else "veto: " + ",".join(veto_reasons or ["risk_not_approved"]))


def _counts(votes):
    c = {BUY: 0, HOLD: 0, SELL: 0, ABSTAIN: 0}
    for v in votes:
        c[v["action"]] = c.get(v["action"], 0) + 1
    return c


def consensus(votes: list, veto_reasons: list = None) -> dict:
    """Aggregate votes -> consensus. Order-independent by construction.

    Quorum for BUY:
      analysts: >=2 BUY and BUY > SELL (of non-abstaining analysts)
      personas: >=1 BUY, SELL <= 1, mean persona score >= 55
      debate:   not bear
      gatekeeper/veto: no veto reasons (supreme)
    Consensus confidence = mean vote score, minus dissent penalty
    (dispersion beyond sd 15, and 3 points per SELL vote), capped 85.
    """
    veto_reasons = list(veto_reasons or [])
    votes = sorted(votes, key=lambda v: (v["pod"], v["agent"]))
    by_pod = {}
    for v in votes:
        by_pod.setdefault(v["pod"], []).append(v)

    def pod_quorum(pod, rule):
        vs = [v for v in by_pod.get(pod, []) if v["action"] != ABSTAIN]
        return rule(vs, _counts(vs)) if vs else False

    analyst_q = pod_quorum("analyst", lambda vs, c:
                           c[BUY] >= 2 and c[BUY] > c[SELL])
    persona_q = pod_quorum("persona", lambda vs, c:
                           c[BUY] >= 1 and c[SELL] <= 1
                           and statistics.mean(v["score"] for v in vs) >= 55)
    debate_q = pod_quorum("adversarial", lambda vs, c: c[SELL] == 0)
    veto_q = not veto_reasons
    quorum = {"analyst": analyst_q, "persona": persona_q,
              "debate": debate_q, "veto_clear": veto_q}
    quorum_met = all(quorum.values())

    active = [v for v in votes if v["action"] != ABSTAIN]
    scores = [v["score"] for v in active
              if isinstance(v["score"], (int, float))
              and math.isfinite(v["score"])] or [50.0]
    mean = statistics.mean(scores)
    dispersion = statistics.pstdev(scores) if len(scores) > 1 else 0.0
    sell_votes = _counts(active)[SELL]
    dissent_penalty = max(0.0, (dispersion - 15) / 5) + 3 * sell_votes
    cons_conf = int(round(max(0.0, min(85.0, mean - dissent_penalty))))
    counts = _counts(votes)
    dissent = [{"agent": v["agent"], "action": v["action"],
                "reason": v["dissent_reason"]}
               for v in votes if v["action"] in (SELL, ABSTAIN)
               and v["dissent_reason"]]
    return {
        "action": BUY if quorum_met else HOLD,
        "quorum": quorum, "quorum_met": quorum_met,
        "consensus_confidence": cons_conf,
        "mean_score": round(mean, 1),
        "dispersion": round(dispersion, 1),
        "dissent_penalty": round(dissent_penalty, 1),
        "counts": counts,
        "agreement": f"{counts[BUY]}B/{counts[HOLD]}H/{counts[SELL]}S"
                     + (f"/{counts[ABSTAIN]}A" if counts[ABSTAIN] else ""),
        "dissent": dissent,
        "votes": votes,
    }


def run_pods(tasks: dict, workers: int = 8, timeout: float = None) -> dict:
    """Run {name: callable} pods in parallel; failures become abstentions
    at the call site. Results keyed by name — completion order can never
    leak into the output. A timed-out pod returns an Exception instance
    (the thread itself cannot be killed; it finishes in background and
    its result is discarded)."""
    if not tasks:
        return {}
    out = {}
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as ex:
        futs = {name: ex.submit(fn) for name, fn in tasks.items()}
        for name in tasks:  # collect in declared order, not finish order
            try:
                out[name] = futs[name].result(timeout=timeout)
            except FutTimeout:
                out[name] = TimeoutError(f"pod {name} timed out after {timeout}s")
            except Exception as e:  # agent failure = abstain upstream
                out[name] = e
    return out


def swarm_map(items: list, worker, workers: int = 10,
              timeout: float = None) -> list:
    """Parallel map over items (e.g. shortlist tickers grouped into sector
    pods by the caller). Returns list aligned with `items`; a failed or
    timed-out item yields an Exception instance in its slot instead of
    crashing the scan. Deterministic: slot order = input order."""
    if not items:
        return []
    out = [None] * len(items)
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(items)))) as ex:
        futs = [ex.submit(worker, item) for item in items]
        for i, fut in enumerate(futs):
            try:
                out[i] = fut.result(timeout=timeout)
            except FutTimeout:
                out[i] = TimeoutError(f"item {items[i]!r} timed out after {timeout}s")
            except Exception as e:
                out[i] = e
    return out
