# -*- coding: utf-8 -*-
"""Admission Control for POST /add: returns 'stored', 'duplicate' (same ID), 'needs_info', or 'pending_candidate'."""
from __future__ import annotations

import re
from typing import Any

from .store import RelateMemoryStore


SLOGAN_RE = [
    re.compile(r"^与[『「\"“].+[』」\"”](倒置|构成对照)[。.]?$"),
    re.compile(r"^(bad|good|avoid|remember|todo|lesson)[:：\s]*$", re.IGNORECASE),
]


def _tokens(text: str) -> set[str]:
    low = (text or "").lower()
    toks = set(re.findall(r"[a-z0-9_]{2,}", low))
    cjk = re.findall(r"[\u4e00-\u9fff]", low)
    for i in range(len(cjk) - 1):
        toks.add(cjk[i] + cjk[i + 1])
    if len(cjk) == 1:
        toks.add(cjk[0])
    return toks


def _jaccard(a: str, b: str) -> float:
    sa, sb = _tokens(a), _tokens(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def admit_memory(
    store: RelateMemoryStore,
    payload: dict[str, Any],
    dup_threshold: float = 0.55,
) -> dict[str, Any]:
    """Validate and admit a postmortem record into the user's Relate .rl graph."""
    raw_text = str(payload.get("raw_text") or "").strip()
    source = str(payload.get("source") or "").strip()
    mechanism_id = str(payload.get("mechanism_id") or "").strip()
    title = str(payload.get("title") or "").strip()
    fact = str(payload.get("fact") or "").strip()
    trigger_condition = str(payload.get("trigger_condition") or "").strip()
    outcome_or_verdict = str(payload.get("outcome_or_verdict") or "").strip()
    changed_clause = str(payload.get("changed_clause") or "").strip()
    evidence_basis = str(payload.get("evidence_basis") or "").strip()
    allow_out_of_graph = bool(payload.get("allow_out_of_graph", False))

    # Out-of-graph candidate path: preserve raw_text + source without forcing into fixed mechanisms
    if allow_out_of_graph and raw_text and (not mechanism_id or not store.get_mechanism(mechanism_id)):
        cand = store.insert_pending_candidate({
            "raw_text": raw_text,
            "source": source or "user://manual",
            "proposed_path": str(payload.get("proposed_path") or mechanism_id or "unclassified"),
            "reason": str(payload.get("reason") or "Grounded user path outside current seed mechanisms."),
        })
        return {
            "status": "pending_candidate",
            "candidate_id": cand["id"],
            "candidate": cand,
            "missing_fields": [],
        }

    missing: list[dict[str, str]] = []
    if len(raw_text) < 20:
        missing.append({"field": "raw_text", "why": "Preserve the original postmortem wording (>=20 chars) for quote-backed recall."})
    if not source:
        missing.append({"field": "source", "why": "Provide a provenance tag (e.g. 'review://2025-q1-vendor' or session ID)."})
    if len(title) < 4:
        missing.append({"field": "title", "why": "Provide a concise identifying title (>=4 chars)."})
    if len(fact) < 18 or any(p.match(fact) for p in SLOGAN_RE):
        missing.append({"field": "fact", "why": "Describe concrete actors and who paid/absorbed loss (>=18 chars), not a bare slogan."})
    if len(trigger_condition) < 15 or any(p.match(trigger_condition) for p in SLOGAN_RE):
        missing.append({"field": "trigger_condition", "why": "State the boundary condition that triggers this lesson (>=15 chars)."})
    if len(outcome_or_verdict) < 10:
        missing.append({"field": "outcome_or_verdict", "why": "Record the actual consequence or decision rule (>=10 chars)."})

    mech = store.get_mechanism(mechanism_id) if mechanism_id else None
    if not mech:
        missing.append({
            "field": "mechanism_id",
            "why": f"Mechanism '{mechanism_id}' not found in graph (or set allow_out_of_graph=true to save as PendingCandidate).",
        })

    if missing:
        return {
            "status": "needs_info",
            "memory_id": None,
            "missing_fields": missing,
            "stored": None,
        }

    # Same-mechanism / same-scenario deduplication: idempotently return the existing memory_id
    existing = store.list_memories(mechanism_id)
    cand_blob = f"{title} {fact} {raw_text}"
    for ex in existing:
        ex_blob = f"{ex['title']} {ex['fact']} {ex['raw_text']}"
        if (
            raw_text == ex["raw_text"]
            or title.lower() == ex["title"].lower()
            or _jaccard(cand_blob, ex_blob) >= dup_threshold
        ):
            return {
                "status": "duplicate",
                "memory_id": ex["id"],
                "existing_title": ex["title"],
                "missing_fields": [],
                "stored": ex,
            }

    stored = store.insert_memory({
        "id": payload.get("id"),
        "mechanism_id": mechanism_id,
        "title": title,
        "raw_text": raw_text,
        "source": source,
        "fact": fact,
        "trigger_condition": trigger_condition,
        "outcome_or_verdict": outcome_or_verdict,
        "changed_clause": changed_clause,
        "domain_tag": str(payload.get("domain_tag") or "general").strip(),
        "evidence_basis": evidence_basis or f"Anchored to {mechanism_id} based on stated fact & trigger_condition.",
        "synthetic": bool(payload.get("synthetic", False)),
    })
    return {
        "status": "stored",
        "memory_id": stored["id"],
        "missing_fields": [],
        "stored": stored,
    }
