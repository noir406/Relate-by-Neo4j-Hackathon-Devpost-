"""Follow the selected package's directional edges with reviewer-confirmed evidence."""
from __future__ import annotations

import re
from typing import Any

from .store import RelateMemoryStore


def check_edges(
    edges: list[dict[str, Any]], query: str, evidence: dict[str, Any],
) -> list[dict[str, Any]]:
    terms = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", query.casefold()))
    checks = []
    for edge in edges:
        trigger = edge["trigger"]
        echoed_terms = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", trigger.casefold()))
        observation = evidence.get(edge["condition_id"]) if edge["condition_id"] else None
        source_quote = ""
        status = "unverified_check_needed"
        if isinstance(observation, dict) and observation.get("status") in ("confirmed", "refuted"):
            quote = observation.get("quote")
            # The caller supplies the judgment. The engine checks that the evidence is in the active material.
            if isinstance(quote, str) and quote.strip() and quote in query:
                source_quote = quote
                status = "reviewer_" + observation["status"]
        candidate = dict(edge)
        candidate.update({
            "trigger_status": status,
            "matched_cues": sorted(terms & echoed_terms)[:6],
            "source_quote": source_quote,
            "check_question": f"Check whether this trigger applies before considering {edge['to_id']}: {trigger}",
        })
        checks.append(candidate)
    return checks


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
                if edge["trigger_status"] != "reviewer_confirmed" or edge["to_id"] in chain:
                    continue
                end = edge["to_id"]
                extended = [*chain, end]
                progress = [*steps, edge]
                next_checks = []
                if depth == 0:
                    outgoing = store.evolution_neighbors(end, fanout)
                    next_checks = check_edges([edge for edge in outgoing if edge["to_id"] not in extended], query, evidence)
                    follow.append((extended, progress, next_checks))
                paths.append({
                    "mechanism_ids": extended,
                    "steps": progress,
                    "recalled_memories": store.list_memories(end)[:2],
                    "next_checks": next_checks,
                })
        frontier = follow
    return paths
