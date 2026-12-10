"""Follow the selected package's directional edges with reviewer-confirmed evidence."""
from __future__ import annotations

import re
from typing import Any

from .store import RelateMemoryStore


REVIEWER_CONFLICT = "reviewer_conflict"
PENDING = "unverified_check_needed"
CONFIRMED = "reviewer_confirmed"
REFUTED = "reviewer_refuted"
_UNCERTAIN = re.compile(
    r"拟(?:开立|签发|授予|提供|设立)|计划|待审批|未经证实|据传|"
    r"\b(?:plans? to|intends? to|subject to (?:\w+ ){0,3}approval|"
    r"awaiting approval|falsely claimed|alleged(?:ly)?|rumou?red)\b"
    r"|\bif\s+[^,.;\n]{1,85}\b(?:approved|authori[sz]ed|obtained)\b",
    re.IGNORECASE,
)


def match_clues(contract: dict[str, Any], query: str) -> list[str]:
    """Return verbatim clauses that merit an evidence request."""
    patterns = contract.get("clue_patterns", ())
    if not patterns:
        return []
    clauses = re.split(r"[;\n；。！？]+|(?<=[.!?])\s+", query)
    return list(dict.fromkeys(clause for raw in clauses if (clause := raw.strip())
                              and any(re.search(pattern, clause, re.I) for pattern in patterns)))


def _observations(supplied: Any) -> list[Any]:
    if isinstance(supplied, dict):
        if isinstance(supplied.get("observations"), list):
            return supplied["observations"]
        opposing = {"confirmed": "refuted", "refuted": "confirmed"}.get(str(supplied.get("status")))
        if opposing and "counter_quote" in supplied:
            return [supplied, {**supplied, "status": opposing, "quote": supplied["counter_quote"]}]
    return supplied if isinstance(supplied, list) else [supplied]


def _evidence_block(contract: dict[str, Any], quote: str, query: str, decision: str) -> str:
    if not isinstance(quote, str) or not quote.strip() or quote not in query:
        return "rejected_evidence_mismatch"
    if contract:
        if _UNCERTAIN.search(quote):
            return "rejected_evidence_mismatch"
        direction = "confirm" if decision == "confirmed" else "refute"
        if any(re.search(pattern, quote, re.I) for pattern in contract.get(f"polarity_contradict_{direction}", ())):
            return "rejected_evidence_mismatch"
        if any(re.fullmatch(pattern, quote.strip().rstrip(".。"), re.I)
               for pattern in contract.get("weak_clue_patterns", ())):
            return "clue_only_insufficient"
    return ""


def _status(observations: list[dict[str, str]]) -> str:
    decisions = {row["status"] for row in observations}
    if len(decisions) == 2:
        return REVIEWER_CONFLICT
    return "reviewer_" + decisions.pop() if decisions else PENDING


def _assess_observations(
    contract: dict[str, Any], query: str, supplied: Any,
) -> tuple[str, list[dict[str, str]], list[dict[str, Any]], set[str]]:
    criteria = contract.get("criteria", [])
    ids = {row["id"] for row in criteria}
    verified = {}
    blocks = set()
    for observation in _observations(supplied):
        if not isinstance(observation, dict) or observation.get("status") not in ("confirmed", "refuted"):
            continue
        decision, quote = observation["status"], observation.get("quote")
        criterion = observation.get("criterion_id", "")
        block = _evidence_block(contract, quote, query, decision)
        if block:
            blocks.add(block)
            continue
        if criteria and (not isinstance(criterion, str) or criterion not in ids):
            blocks.add("criteria_required")
            continue
        named_criteria = {item["id"] for item in criteria if any(
            re.search(pattern, quote, re.I) for pattern in item.get("indicators", ())
        )}
        if named_criteria and criterion not in named_criteria:
            blocks.add("rejected_evidence_mismatch")
            continue
        row = {"status": decision, "quote": quote}
        if criteria:
            row["criterion_id"] = criterion
        verified[row.get("criterion_id", ""), decision, quote] = row

    accepted = list(verified.values())
    if not criteria:
        return _status(accepted), accepted, [], blocks

    # Each predicate needs its own evidence span. A single source document may
    # cover both predicates when the reviewer cites separate relevant passages.
    quote_targets = {}
    for row in accepted:
        quote_targets.setdefault(row["quote"], set()).add(row["criterion_id"])
    reused = {quote for quote, targets in quote_targets.items() if len(targets) > 1}
    if reused:
        blocks.add("criteria_required")
        accepted = [row for row in accepted if row["quote"] not in reused]

    criterion_checks = []
    for criterion in criteria:
        rows = [row for row in accepted if row["criterion_id"] == criterion["id"]]
        criterion_checks.append({**{key: value for key, value in criterion.items() if key != "indicators"},
                                 "status": _status(rows), "observations": rows})
    states = {criterion["status"] for criterion in criterion_checks}
    if REVIEWER_CONFLICT in states:
        conflict_ids = {row["id"] for row in criterion_checks if row["status"] == REVIEWER_CONFLICT}
        return REVIEWER_CONFLICT, [row for row in accepted if row["criterion_id"] in conflict_ids], criterion_checks, blocks
    if REFUTED in states:
        return REFUTED, [row for row in accepted if row["status"] == "refuted"], criterion_checks, blocks
    return (CONFIRMED if states == {CONFIRMED} else PENDING), accepted, criterion_checks, blocks


def check_edges(
    edges: list[dict[str, Any]], query: str, evidence: dict[str, Any],
) -> list[dict[str, Any]]:
    """Check independent edge predicates in the active review scope."""
    terms = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", query.casefold()))
    checks = []
    for edge in edges:
        trigger = edge["trigger"]
        contract = edge.get("evidence_contract", {})
        clues = match_clues(contract, query)
        echoed_terms = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", trigger.casefold()))
        supplied = evidence.get(edge["condition_id"]) if edge["condition_id"] else None
        status, verified, criterion_checks, blocks = _assess_observations(contract, query, supplied)
        source_quotes = [row["quote"] for row in verified] if status in (CONFIRMED, REFUTED) else []
        artifact = contract.get("required_artifact") or edge.get("evidence_note", "")
        question = artifact or f"Check whether this trigger applies before considering {edge['to_id']}: {trigger}"
        outstanding = [row["required_artifact"] for row in criterion_checks if row["status"] == PENDING]
        if outstanding:
            question = " ".join(outstanding)
        conflict_quotes = {}
        verdict = PENDING
        reason = ""
        if status == REVIEWER_CONFLICT:
            verdict = "conflict_requires_resolution"
            question = (f"Reconcile the supporting and opposing evidence before following {edge['to_id']}. "
                        "Verify that the quotes concern the same payment, obligation and period.")
            reason = question
            conflict_quotes = {direction: [row["quote"] for row in verified if row["status"] == direction]
                               for direction in ("confirmed", "refuted")}
        elif status in (CONFIRMED, REFUTED):
            verdict = "accepted_confirmed" if status == CONFIRMED else "accepted_refuted"
            reason = "Reviewer judgment recorded with cited evidence."
        elif "clue_only_insufficient" in blocks:
            verdict = "clue_only_insufficient"
            reason = contract["missing_proof"]
        elif "rejected_evidence_mismatch" in blocks:
            verdict = "rejected_evidence_mismatch"
            reason = "Supply a verbatim quote with operative evidence that supports the selected judgment."
        elif verified or "criteria_required" in blocks:
            verdict = "criteria_required"
            reason = "Cite a separate source passage for each outstanding criterion."

        candidate = {key: value for key, value in edge.items() if key != "evidence_contract"}
        candidate.update({
            "trigger_status": status,
            "matched_cues": sorted(terms & echoed_terms)[:6],
            "source_quote": source_quotes[0] if source_quotes else "",
            "source_quotes": source_quotes,
            "check_question": question,
            "clue_hit": bool(clues),
            "matched_clues": clues,
            "acceptance_verdict": verdict,
            "acceptance_reason": reason,
            "required_artifact": artifact,
            "confirm_if": contract.get("confirm_if", trigger),
            "prune_if": contract.get("prune_if", "Source evidence rules out the stated trigger for this payment and period."),
            "missing_proof": contract.get("missing_proof", ""),
            "conflict_quotes": conflict_quotes,
        })
        if criterion_checks:
            candidate["criterion_checks"] = criterion_checks
        if isinstance(supplied, list) or len(_observations(supplied)) > 1 or conflict_quotes:
            candidate["evidence_observations"] = verified
        checks.append(candidate)
    return sorted(checks, key=lambda edge: (
        edge["trigger_status"] != REVIEWER_CONFLICT,
        edge["trigger_status"] == REFUTED,
        not edge["clue_hit"],
        edge["trigger_status"] != CONFIRMED,
    ))


def confirmed_paths(
    store: RelateMemoryStore,
    start_id: str,
    first_edges: list[dict[str, Any]],
    query: str,
    evidence: dict[str, Any],
    fanout: int,
) -> list[dict[str, Any]]:
    """Return paths of one or two confirmed hops and memories anchored at their destinations."""
    paths = []
    frontier = [([start_id], [], first_edges)]
    for depth in range(2):
        follow = []
        for chain, steps, edges in frontier:
            for edge in edges:
                if edge["trigger_status"] != CONFIRMED or edge["to_id"] in chain:
                    continue
                end = edge["to_id"]
                extended = [*chain, end]
                progress = [*steps, edge]
                next_checks = []
                if depth == 0:
                    outgoing = store.evolution_neighbors(end, None) if fanout else []
                    next_checks = check_edges([edge for edge in outgoing if edge["to_id"] not in extended], query, evidence)[:fanout]
                    follow.append((extended, progress, next_checks))
                paths.append({
                    "mechanism_ids": extended,
                    "steps": progress,
                    "recalled_memories": store.list_memories(end)[:2],
                    "next_checks": next_checks,
                })
        frontier = follow
    return paths


def detect_mechanism_cycles(
    store: RelateMemoryStore,
    start_id: str,
    first_edges: list[dict[str, Any]],
    query: str,
    evidence: dict[str, Any],
    fanout: int = 4,
    max_depth: int = 4,
) -> list[dict[str, Any]]:
    """Detect closed feedback loops (e.g., B38 -> B78 -> B46 -> B38 or B37a <-> B17b) along confirmed EVOLVES_TO edges."""
    loops: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    frontier = [([start_id], [], first_edges)]
    for depth in range(max(2, min(int(max_depth), 5))):
        next_frontier = []
        for chain, steps, edges in frontier:
            for edge in edges:
                if edge["trigger_status"] != CONFIRMED:
                    continue
                target = edge["to_id"]
                if target in chain:
                    start_idx = chain.index(target)
                    loop_ids = [*chain[start_idx:], target]
                    loop_steps = [*steps[start_idx:], edge]
                    core = loop_ids[:-1]
                    best = min(range(len(core)), key=lambda i: core[i:] + core[:i])
                    sig = tuple(core[best:] + core[:best])
                    if sig not in seen:
                        seen.add(sig)
                        loops.append({
                            "mechanism_ids": loop_ids,
                            "hops": len(loop_steps),
                            "steps": loop_steps,
                            "kind": "mechanism_feedback_loop",
                        })
                    continue
                if depth + 1 < max_depth:
                    extended = [*chain, target]
                    progress = [*steps, edge]
                    outgoing = store.evolution_neighbors(target, None) if fanout else []
                    next_checks = check_edges(outgoing, query, evidence)[:fanout]
                    next_frontier.append((extended, progress, next_checks))
        frontier = next_frontier
    return loops


_AMBIGUOUS_SCOPE = re.compile(
    r"(?:C\d+\s*(?:或|或者|or)\s*C\d+|(?:either|one of)\s+[^.;\n]{0,40}\bor\b|其中一笔|某(?:一)?笔|任一笔)",
    re.I,
)
_ALL_STREAMS_SCOPE = re.compile(
    r"(?:全部|所有)(?:款项|付款|批次|笔)|(?:all|every)\s+(?:payments?|streams?|tranches?|installments?|instalments?)",
    re.I,
)


def _resolve_stream_ref(stream: dict[str, Any], index: int) -> str:
    ref = str(stream.get("stream_ref") or "").strip()
    if ref:
        return ref
    label = str(stream.get("label") or "").strip()
    m = re.match(r"^(C\d+|S\d+|T\d+|P\d+)\b", label, re.I)
    return m.group(1) if m else f"S{index}"


def check_edges_by_stream(
    edges: list[dict[str, Any]],
    streams: list[dict[str, Any]],
    query: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate shared edge rules per PaymentStream so refuting C1 never prunes C2/C3.

    Rules:
      - When a contract has >= 2 distinct streams (e.g. C1, C2, C3), evidence for an edge
        must bind to a specific `stream_id` (or explicitly cover all streams).
      - Ambiguous disjunctions (e.g., "C1 或 C2" / "either C1 or C2") or unscoped quotes
        cannot prune other streams; they return `scope_clarification_required`.
      - Refuting C1 + confirming C2 evaluates independently (C1=refuted, C2=confirmed, C3=pending)
        instead of falsely colliding into a contract-level `reviewer_conflict`.
      - Conflict (`reviewer_conflict`) fires only when the SAME stream receives opposing
        verified observations.
    """
    if len(streams) < 2:
        return {"scoped": False, "streams": [], "edge_rollups": {}}

    stream_refs = [_resolve_stream_ref(s, i) for i, s in enumerate(streams, 1)]
    ref_set = {r.casefold(): r for r in stream_refs}
    per_stream_results: list[dict[str, Any]] = []
    rollup_by_cond: dict[str, dict[str, Any]] = {}

    for edge in edges:
        cid = edge.get("condition_id") or ""
        if not cid:
            continue
        raw_supplied = evidence.get(cid)
        raw_obs = [o for o in _observations(raw_supplied) if isinstance(o, dict) and o.get("status") in ("confirmed", "refuted")]
        obs_by_stream: dict[str, list[dict[str, Any]]] = {r: [] for r in stream_refs}
        ambiguous_quotes: list[str] = []

        for obs in raw_obs:
            quote = str(obs.get("quote") or "")
            if _AMBIGUOUS_SCOPE.search(quote):
                ambiguous_quotes.append(quote)
                continue
            explicit = str(obs.get("stream_id") or "").strip()
            if explicit and explicit.casefold() in ref_set:
                obs_by_stream[ref_set[explicit.casefold()]].append(obs)
                continue
            if _ALL_STREAMS_SCOPE.search(quote):
                for r in stream_refs:
                    obs_by_stream[r].append(obs)
                continue
            # Infer single stream ONLY if the quote uniquely names one stream ref (e.g. C1, not C2)
            mentioned = [r for r in stream_refs if re.search(rf"(?<!\w){re.escape(r)}(?!\w)", quote, re.I)]
            if len(mentioned) == 1:
                obs_by_stream[mentioned[0]].append(obs)
            else:
                ambiguous_quotes.append(quote)

        stream_states: dict[str, dict[str, Any]] = {}
        for r in stream_refs:
            scoped_ev = {cid: {"observations": obs_by_stream[r]}} if obs_by_stream[r] else {}
            [checked] = check_edges([edge], query, scoped_ev)
            if not obs_by_stream[r] and ambiguous_quotes:
                checked["acceptance_verdict"] = "scope_clarification_required"
                checked["acceptance_reason"] = (
                    f"Submitted evidence does not uniquely identify whether it applies to {r}; "
                    "specify stream_id or cite a passage binding that payment."
                )
            stream_states[r] = {
                "stream_id": r,
                "trigger_status": checked["trigger_status"],
                "acceptance_verdict": checked["acceptance_verdict"],
                "acceptance_reason": checked["acceptance_reason"],
                "source_quotes": checked["source_quotes"],
                "conflict_quotes": checked["conflict_quotes"],
            }

        statuses = {st["trigger_status"] for st in stream_states.values()}
        if REVIEWER_CONFLICT in statuses:
            aggregate = REVIEWER_CONFLICT
        elif statuses == {REFUTED}:
            aggregate = REFUTED
        elif CONFIRMED in statuses:
            aggregate = CONFIRMED
        else:
            aggregate = PENDING

        rollup_by_cond[cid] = {
            "condition_id": cid,
            "to_id": edge["to_id"],
            "aggregate_status": aggregate,
            "ambiguous_scope_quotes": ambiguous_quotes,
            "by_stream": stream_states,
            "open_streams": [r for r, st in stream_states.items() if st["trigger_status"] != REFUTED],
            "pruned_streams": [r for r, st in stream_states.items() if st["trigger_status"] == REFUTED],
            "confirmed_streams": [r for r, st in stream_states.items() if st["trigger_status"] == CONFIRMED],
        }

    for r, s in zip(stream_refs, streams, strict=True):
        per_stream_results.append({
            "stream_id": r,
            "label": s.get("label", ""),
            "edges": {cid: info["by_stream"][r] for cid, info in rollup_by_cond.items()},
        })

    return {"scoped": True, "streams": per_stream_results, "edge_rollups": rollup_by_cond}
