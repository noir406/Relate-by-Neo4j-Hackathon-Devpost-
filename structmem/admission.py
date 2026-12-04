# -*- coding: utf-8 -*-
"""Admission Control gate for Personal Structural Memories.

Directly motivated by our 8-case blind evaluation finding: uncurated / slogan-only /
duplicate / mis-anchored memories actively degrade strong frontier models when injected
into Top-1 context. Every write to /add must pass these four hard gates.
"""
from __future__ import annotations

import re
from typing import Any

from .graph_store import RelateGraphStore


SLOGAN_PATTERNS = [
    r"^与[『「\"“].+[』」\"”](倒置|构成对照)[。.]?$",
    r"^(note|todo|remember|lesson|bad|good)[:：\s]*$",
]


def _tokenize(text: str) -> set[str]:
    low = (text or "").lower()
    words = set(re.findall(r"[a-z0-9_]{2,}", low))
    cjk = re.findall(r"[\u4e00-\u9fff]", low)
    for i in range(len(cjk) - 1):
        words.add(cjk[i] + cjk[i + 1])
    if len(cjk) == 1:
        words.add(cjk[0])
    return words


def _jaccard(a: str, b: str) -> float:
    sa, sb = _tokenize(a), _tokenize(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def validate_memory_admission(
    store: RelateGraphStore,
    payload: dict[str, Any],
    dup_threshold: float = 0.58,
) -> dict[str, Any]:
    """Check whether a candidate PersonalMemory passes all 4 Admission Control gates."""
    reasons: list[str] = []

    bridge_id = str(payload.get("bridge_id") or "").strip()
    title = str(payload.get("title") or "").strip()
    fact = str(payload.get("fact") or "").strip()
    trigger_delta = str(payload.get("trigger_delta") or "").strip()
    outcome = str(payload.get("outcome") or "").strip()
    verdict = str(payload.get("verdict") or "").strip()

    # Gate 1: Valid leaf bridge coordinate in Relate
    bridge = store.get_bridge(bridge_id) if bridge_id else None
    if not bridge:
        reasons.append(f"INVALID_BRIDGE: '{bridge_id}' does not exist in Relate Bridge taxonomy.")

    # Gate 2: Concrete fact (anti-slogan / anti-empty)
    if len(title) < 4:
        reasons.append("SHALLOW_TITLE: title must be at least 4 characters.")
    if len(fact) < 20 or any(re.match(p, fact) for p in SLOGAN_PATTERNS):
        reasons.append(
            "SHALLOW_FACT: fact must describe a concrete event/actor/arrangement (>=20 chars), not a bare slogan."
        )

    # Gate 3: Explicit boundary trigger_delta + actionable outcome/verdict
    if len(trigger_delta) < 15 or any(re.match(p, trigger_delta) for p in SLOGAN_PATTERNS):
        reasons.append(
            "MISSING_DELTA: trigger_delta must state the verifiable mechanism boundary (>=15 chars)."
        )
    if len(outcome) < 8 or len(verdict) < 8:
        reasons.append(
            "MISSING_VERDICT: both outcome (>=8 chars) and actionable verdict/rule (>=8 chars) are required."
        )

    # Gate 4: Same-bridge duplicate / near-duplicate suppression
    duplicate_of = None
    if bridge:
        existing = store.list_personal_memories(bridge_id)
        candidate_blob = f"{title} {fact}"
        for ex in existing:
            sim = _jaccard(candidate_blob, f"{ex['title']} {ex['fact']}")
            if sim >= dup_threshold or title.lower() == ex["title"].lower():
                duplicate_of = ex["id"]
                reasons.append(
                    f"DUPLICATE_MEMORY: overlaps existing memory {ex['id']} ('{ex['title']}', jaccard={sim:.2f})."
                )
                break

    accepted = len(reasons) == 0
    quality_score = 1.0 if accepted else max(0.0, round(1.0 - 0.25 * len(reasons), 2))
    return {
        "accepted": accepted,
        "quality_score": quality_score,
        "reasons": reasons,
        "duplicate_of": duplicate_of,
        "normalized": {
            "bridge_id": bridge_id,
            "title": title,
            "fact": fact,
            "trigger_delta": trigger_delta,
            "outcome": outcome,
            "verdict": verdict,
            "domain_tag": str(payload.get("domain_tag") or "general").strip(),
        },
    }
