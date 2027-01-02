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


def _finite_score(value):
    """Finite float score, else None (corrupt, never bullish).

    Real numbers only: a string "90" is corrupt data, not a score."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _vetoes(veto_reasons):
    """Normalised veto list. A bare string is one veto; any other
    corrupt truthy value is a veto too (fail closed, never clear)."""
    if veto_reasons is None:
        return []
    if isinstance(veto_reasons, str):
        return [veto_reasons] if veto_reasons else []
    if isinstance(veto_reasons, (list, tuple)):
        return [str(v) for v in veto_reasons if v]
    return ["corrupt_veto_reasons"] if veto_reasons else []


def _workers(workers, default):
    return workers if isinstance(workers, int) \
        and not isinstance(workers, bool) and workers > 0 else default


def _timeout(timeout):
    return timeout if isinstance(timeout, (int, float)) \
        and not isinstance(timeout, bool) and math.isfinite(timeout) \
        and timeout > 0 else None


def vote(agent, pod, ticker, action, score, evidence, dissent_reason=None):
    """One structured swarm vote. Confidence = distance from neutral."""
    # Fail closed: min(100, NaN) returns 100, a fake max-bullish vote,
    # and a non-numeric score crashed the scan instead of abstaining.
    score = _finite_score(score)
    if score is None:
        score = 50.0
    score = max(0.0, min(100.0, score))
    # A bare string is one note, not per-character evidence.
    evidence = list(evidence) if isinstance(evidence, (list, tuple)) else []
    return {"agent": agent, "pod": pod, "ticker": ticker, "action": action,
            "score": round(score, 1),
            "confidence": int(round(abs(score - 50) * 2)),
            "evidence": evidence,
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
        r = reports.get(name) if isinstance(reports, dict) else None
        score = _finite_score(r.get("score")) if isinstance(r, dict) else None
        if score is None:
            out.append(abstain(name, "analyst", ticker, "no/corrupt report"))
            continue
        action = _analyst_action(score)
        dissent = None
        if action == SELL:
            dissent = f"{name} score {score:.0f} bearish"
        flags = r.get("red_flags")
        if isinstance(flags, (list, tuple)) and flags:
            dissent = "red flags: " + ",".join(str(f) for f in flags)
        evidence = r.get("evidence", [])
        out.append(vote(name, "analyst", ticker, action, score,
                        evidence[:2] if isinstance(evidence, (list, tuple))
                        else [], dissent))
    return out


def persona_votes(committee: dict, ticker: str) -> list:
    out = []
    votes_in = committee.get("votes", []) if isinstance(committee, dict) else []
    for v in votes_in if isinstance(votes_in, (list, tuple)) else []:
        if not isinstance(v, dict) or v.get("signal") not in (BUY, HOLD, SELL) \
                or _finite_score(v.get("score")) is None:
            agent = v.get("agent", "persona") if isinstance(v, dict) else "persona"
            out.append(abstain(str(agent), "persona", ticker, "corrupt vote"))
            continue
        reasoning = str(v.get("reasoning", ""))
        dissent = reasoning if v["signal"] == SELL else None
        out.append(vote(v.get("agent", "persona"), "persona", ticker,
                        v["signal"], v["score"], [reasoning], dissent))
    return out


def debate_vote(debate: dict, ticker: str) -> dict:
    debate = debate if isinstance(debate, dict) else {}
    verdict = debate.get("verdict", "split")
    action = BUY if verdict == "bull" else (SELL if verdict == "bear" else HOLD)
    modifier = _finite_score(debate.get("debate_modifier", 0))
    modifier = max(-10.0, min(10.0, modifier)) if modifier is not None else 0.0
    score = 50 + modifier * 3  # modifier in [-10,10]
    dissent = "bear case won the debate" if verdict == "bear" else None
    return vote("bull_bear_debate", "adversarial", ticker, action, score,
                [f"verdict {verdict}, modifier {debate.get('debate_modifier')}"],
                dissent)


def gatekeeper_vote(risk: dict, ticker: str, veto_reasons: list) -> dict:
    risk = risk if isinstance(risk, dict) else {}
    vetoes = _vetoes(veto_reasons)
    # Supreme veto fails closed: only a real True approves, so a
    # corrupt approved="false"/1 can never read as approval.
    approved = risk.get("approved") is True and not vetoes
    return vote("risk_gatekeeper", "gatekeeper", ticker,
                BUY if approved else HOLD, 80 if approved else 30,
                [f"risk approved={risk.get('approved')}"],
                None if approved else "veto: " + ",".join(vetoes or ["risk_not_approved"]))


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
    veto_reasons = _vetoes(veto_reasons)
    # Malformed votes cannot support a BUY; drop them, never crash.
    votes = [dict(v) for v in (votes if isinstance(votes, (list, tuple))
                               else []) if isinstance(v, dict)
             and v.get("action") in (BUY, HOLD, SELL, ABSTAIN)]
    for v in votes:
        v.setdefault("pod", ""); v.setdefault("agent", "")
        v.setdefault("dissent_reason", None)
    votes = sorted(votes, key=lambda v: (str(v["pod"]), str(v["agent"])))
    by_pod = {}
    for v in votes:
        by_pod.setdefault(v["pod"], []).append(v)

    def pod_quorum(pod, rule):
        vs = [v for v in by_pod.get(pod, []) if v["action"] != ABSTAIN]
        return rule(vs, _counts(vs)) if vs else False

    analyst_q = pod_quorum("analyst", lambda vs, c:
                           c[BUY] >= 2 and c[BUY] > c[SELL])
    def _persona_rule(vs, c):
        # An inf persona score made mean=inf >= 55, a fake quorum.
        scores = [s for s in (_finite_score(v.get("score")) for v in vs)
                  if s is not None]
        return (c[BUY] >= 1 and c[SELL] <= 1 and len(scores) == len(vs)
                and statistics.mean(scores) >= 55)
    persona_q = pod_quorum("persona", _persona_rule)
    debate_q = pod_quorum("adversarial", lambda vs, c: c[SELL] == 0)
    veto_q = not veto_reasons
    quorum = {"analyst": analyst_q, "persona": persona_q,
              "debate": debate_q, "veto_clear": veto_q}
    quorum_met = all(quorum.values())

    active = [v for v in votes if v["action"] != ABSTAIN]
    scores = [s for s in (_finite_score(v.get("score")) for v in active)
              if s is not None] or [50.0]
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
    if not isinstance(tasks, dict) or not tasks:
        return {}
    workers, timeout = _workers(workers, 8), _timeout(timeout)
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
    if not isinstance(items, (list, tuple)) or not items:
        return []
    items = list(items)
    workers, timeout = _workers(workers, 10), _timeout(timeout)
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
