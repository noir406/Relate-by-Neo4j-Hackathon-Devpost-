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
