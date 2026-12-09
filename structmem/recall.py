# -*- coding: utf-8 -*-
"""Box R + L + P -> F/S: Event fact extraction, candidate mechanisms, EVOLVES_TO trigger checking,
directional CONFUSABLE_WITH comparison, and tiered fast/strong context packaging.
"""
from __future__ import annotations

import math
import re
import time
from typing import Any

from .evolution import PENDING, REVIEWER_CONFLICT, check_edges, confirmed_paths
from .liability import assess_payment_liability
from .llm_client import OpenAICompatClient, extract_json_object
from .store import RelateMemoryStore
from .vectors import TextEmbedder, tokenize_stems
from .verify import extract_b75_slots_from_text, verify_rule


def _extract_focus_segment(query: str) -> str:
    for marker in ("Turn 3", "第三跳", "New Proposal:", "New Contract:", "新方案：", "新合同："):
        if marker in query:
            return query.split(marker)[-1].strip()
    return (query or "").strip()


def extract_event_facts(query: str, llm: OpenAICompatClient | None = None) -> dict[str, Any]:
    """Box R (Part 1): Extract structured facts from the active incoming proposal/event."""
    focus = _extract_focus_segment(query)
    low = focus.lower()

    if llm and llm.enabled:
        try:
            sys_prompt = (
                "Extract ONLY explicit factual cues from the incoming event/proposal. Do NOT invent missing facts.\n"
                "For commercial allocation, extract the named entities receiving buyer payment or retaining the core "
                "margin, and the named entities with actual refund, delivery or default liability. Include the payment "
                "recipient among the refund obligors if it is directly or jointly liable. Use the same party wording for "
                "the same entity and verbatim source quotes containing the party you cite. Exclude proposed alternatives, "
                "negated obligations and roles still unclear. Leave doubtful role lists empty.\n"
                'Return ONLY JSON: {"active_summary":"","cash_or_benefit_holder":"","loss_or_liability_bearer":"",'
                '"scale_or_risk_change":"","missing_or_unclear":[],'
                '"liability_roles":{"payment_recipients":[{"party":"","quote":""}],'
                '"refund_obligors":[{"party":"","quote":""}]}}'
            )
            txt, dt, cached = llm.chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": focus}],
                model=llm.fast_model,
                temp=0.0,
            )
            obj = extract_json_object(txt)
            if obj:
                obj["method"] = "llm_cached" if cached else "llm_extract"
                obj["latency_sec"] = dt
                return obj
        except Exception:
            pass

    # Deterministic extractive fact summary (works offline & zero-key)
    benefit_cues = [w for w in ("parent", "offshore parent", "holding", "margin", "upfront", "母公司", "分红", "预付") if w in low]
    liability_cues = [w for w in ("subsidiary", "shell", "factory", "factories", "supplier", "refund", "penalty", "liability", "空壳", "代工厂", "退款", "违约") if w in low]
    scale_change = "unchanged" if any(w in low for w in ("unchanged", "same volume", "未扩张", "不变")) else (
        "expanded" if any(w in low for w in ("expanded leverage", "more reckless", "加杠杆", "扩张")) else "unspecified"
    )
    missing_or_unclear: list[str] = []
    if not any(w in low for w in ("escrow", "guarantee", "joint", "担保", "托管")):
        missing_or_unclear.append("No mention of parent joint guarantee or third-party escrow protection.")
    if scale_change == "unspecified":
        missing_or_unclear.append("Unclear whether operational scale/risk exposure changed.")

    return {
        "active_summary": focus[:240],
        "benefit_holder_cues": benefit_cues,
        "liability_bearer_cues": liability_cues,
        "scale_or_risk_change": scale_change,
        "missing_or_unclear": missing_or_unclear,
        "method": "deterministic_offline",
    }


def propose_candidate_mechanisms(
    store: RelateMemoryStore,
    query: str,
    explicit_mechanism_id: str | None = None,
    llm: OpenAICompatClient | None = None,
    embedder: TextEmbedder | None = None,
    top_k: int = 2,
) -> dict[str, Any]:
    """Box R (Part 2): Propose ranked candidate mechanisms (or empty list when out-of-graph)."""
    t0 = time.time()
    if explicit_mechanism_id and store.get_mechanism(explicit_mechanism_id):
        return {
            "mechanism_id": explicit_mechanism_id,
            "candidates": [{"mechanism_id": explicit_mechanism_id, "score": 1.0, "reason": "Explicit caller override."}],
            "method": "explicit",
            "reason": "Caller supplied explicit mechanism_id.",
            "latency_sec": 0.0,
        }

    mechanisms = store.list_mechanisms()

    if llm and llm.enabled:
        try:
            focus = _extract_focus_segment(query)
            require_quote = store.pack.get("id") != "public-demo"
            catalog = "\n".join(
                f"{m['id']} ({m['name']}): {m['summary']} Evidence to look for: {' '.join(m['required_evidence'])}"
                for m in mechanisms
            )
            sys_prompt = (
                "Propose up to 2 candidate mechanism_ids for the final active event, or return empty list if OUT_OF_GRAPH.\n"
                "Check the mechanism's distinguishing evidence before suggesting it. A missing fact alone does not establish a mechanism.\n"
                "Provide a verbatim quote from the event that supports each candidate.\n"
                'Output ONLY JSON: {"candidates":[{"mechanism_id":"Bxx","score":0.9,"reason":"<=20 words","quote":""}]}\n\n'
                + catalog
            )
            usr_prompt = f"<event>\n{focus}\n</event>\nReturn ONLY JSON."
            txt, dt, cached = llm.chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                model=llm.fast_model,
                temp=0.1,
            )
            obj = extract_json_object(txt)
            raw_cands = obj.get("candidates") or []
            valid = []
            for c in raw_cands:
                if not isinstance(c, dict):
                    continue
                mid = str(c.get("mechanism_id") or "").strip()
                quote = str(c.get("quote") or "").strip()
                if require_quote and (not quote or quote not in focus):
                    continue
                if mid and store.get_mechanism(mid):
                    valid.append({
                        "mechanism_id": mid,
                        "score": float(c.get("score", 0.5)),
                        "reason": str(c.get("reason") or "").strip(),
                        "quote": quote,
                    })
            if valid:
                return {
                    "mechanism_id": valid[0]["mechanism_id"],
                    "candidates": valid[:top_k],
                    "method": "llm_cached" if cached else "llm_fast_router",
                    "reason": valid[0]["reason"],
                    "latency_sec": dt,
                }
            if "candidates" in obj:
                return {
                    "mechanism_id": None,
                    "candidates": [],
                    "method": "llm_cached" if cached else "llm_fast_router",
                    "reason": "Event lies outside current seed mechanisms.",
                    "latency_sec": dt,
                }
        except Exception:
            pass

    focus = _extract_focus_segment(query).lower()
    scored: list[tuple[int, str, list[str]]] = []
    for mechanism in mechanisms:
        groups = mechanism["route_groups"]
        if groups:
            group_hits = [next((term for term in group if term.casefold() in focus), None) for group in groups]
            matched = [term for term in group_hits if term]
            if len(matched) != len(groups):
                continue
        else:
            matched = [term for term in mechanism.get("legacy_keywords", []) if term.casefold() in focus]
        if matched:
            scored.append((len(matched), mechanism["id"], matched))
    scored.sort(key=lambda x: x[0], reverse=True)

    cands = [
        {"mechanism_id": mid, "score": round(min(1.0, cnt / 3.0), 2), "reason": f"Matched cues: {matched[:4]}"}
        for cnt, mid, matched in scored[:top_k]
    ]
    if not cands and embedder is not None:
        vec_hits = store.hybrid_vector_graph_search(focus, embedder=embedder, top_k=top_k)
        if vec_hits:
            cands = [
                {
                    "mechanism_id": h["mechanism_id"],
                    "score": h["cosine_sim"],
                    "reason": f"Relate Cypher 25 vector.similarity.cosine={h['cosine_sim']} ({h['embedder']})",
                }
                for h in vec_hits
            ]
            return {
                "mechanism_id": cands[0]["mechanism_id"],
                "candidates": cands,
                "method": f"relate_vector_hybrid:{embedder.name}",
                "reason": cands[0]["reason"],
                "latency_sec": round(time.time() - t0, 4),
            }

    if not cands and store.pack.get("id") == "analogy-smokescreen":
        q_tokens = set(tokenize_stems(focus))
        if q_tokens:
            mems_by_mid: dict[str, list[str]] = {}
            for pm in store.list_memories():
                mid_k = str(pm.get("mechanism_id") or "")
                if mid_k:
                    mems_by_mid.setdefault(mid_k, []).append(
                        f"{pm.get('title', '')} {pm.get('fact', '')} {pm.get('trigger_condition', '')}"
                    )
            docs: list[tuple[str, set[str]]] = []
            df: dict[str, int] = {}
            for m in mechanisms:
                blob = f"{m['name']} {m['summary']} {' '.join(m.get('required_evidence') or [])} {' '.join(mems_by_mid.get(m['id'], []))}"
                dtoks = set(tokenize_stems(blob))
                docs.append((m["id"], dtoks))
                for t in dtoks:
                    df[t] = df.get(t, 0) + 1
            n_docs = max(len(docs), 1)
            idf_hits: list[tuple[float, int, str, list[str]]] = []
            for mid_k, dtoks in docs:
                ov = sorted(q_tokens & dtoks)
                if len(ov) < 3:
                    continue
                idf_score = sum(math.log((n_docs + 1.0) / (df.get(t, 1) + 0.5)) + 0.5 for t in ov)
                if idf_score >= 6.0:
                    idf_hits.append((round(idf_score, 3), len(ov), mid_k, ov))
            idf_hits.sort(key=lambda x: (x[0], x[1]), reverse=True)
            cands = [
                {"mechanism_id": mid_k, "score": round(min(0.85, sc / 14.0), 2), "reason": f"Graph IDF stemmed match ({cnt} stems): {ov[:4]}"}
                for sc, cnt, mid_k, ov in idf_hits[:top_k]
            ]

    if not cands:
        tokens = set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", focus))
        lex_hits = []
        for m in mechanisms:
            if m["route_groups"]:
                continue
            blob = f"{m['name']} {m['summary']}".lower()
            ov = [tok for tok in tokens if tok in blob]
            if len(ov) >= 2:
                lex_hits.append((len(ov), m["id"], ov))
        lex_hits.sort(key=lambda x: x[0], reverse=True)
        cands = [
            {"mechanism_id": mid, "score": round(min(0.8, cnt / 4.0), 2), "reason": f"Lexical overlap: {ov[:4]}"}
            for cnt, mid, ov in lex_hits[:top_k]
        ]

    top_id = cands[0]["mechanism_id"] if cands else None
    return {
        "mechanism_id": top_id,
        "candidates": cands,
        "method": "deterministic_offline",
        "reason": cands[0]["reason"] if cands else "No mechanism matched; out-of-graph answer allowed.",
        "latency_sec": round(time.time() - t0, 4),
    }


def build_assembled_context(result: dict[str, Any], target_tier: str) -> str:
    """Box P -> F / S: Build ready-to-inject context packet differentiated for fast vs strong models."""
    mech = result.get("mechanism")
    mems = result.get("recalled_memories") or []
    cps = result.get("confusable_comparisons") or []
    hops = [hop for hop in (result.get("conditional_next_steps") or []) if hop.get("trigger_status") == PENDING]
    paths = result.get("confirmed_evolution_paths") or []
    conflicts = result.get("evidence_conflicts") or []
    qs = result.get("missing_evidence_questions") or []
    ver = result.get("numerical_verification")
    review = result.get("payment_liability_review")

    lines: list[str] = []
    if target_tier == "fast":
        lines.append("[MODE: FAST_MODEL_DIRECT_ANCHOR]")
        lines.append("Use the verified past postmortem quote, boundary checks, and numerical result directly in your decision.")
    else:
        lines.append("[MODE: STRONG_MODEL_EVIDENCE_ONLY]")
        lines.append(
            "Below are retrieved past postmortem quotes and boundary checks from the user's Relate graph. "
            "Evaluate independently whether they fit the new proposal; you may reject them or propose a grounded out-of-graph conclusion."
        )

    if mech:
        lines.append(f"\nCandidate Mechanism: {mech['id']} — {mech['name']}\nSummary: {mech['summary']}")
    if review and (review["payment_recipients"] or review["refund_obligors"]):
        lines.append(f"\nPayment and Refund Allocation: {review['status']}")
        for role in ("payment_recipients", "refund_obligors"):
            for item in review[role]:
                lines.append(f"- {role}: {item['party']} — {item['quote']}")
    if mems:
        lines.append("\nRecalled Past Postmortems (Verbatim):")
        for m in mems[:3]:
            lines.append(f"- [{m['id']} | {m['source']}] {m['title']}")
            lines.append(f"  Quote: {m['raw_text']}")
            if m.get("changed_clause"):
                lines.append(f"  Changed Clause: {m['changed_clause']}")
    if cps:
        lines.append("\nConfusable Mechanism Boundary Checks:")
        for c in cps:
            lines.append(f"- vs {c['confusable_id']} ({c['confusable_name']}): {c['separator_question']}")
    if hops:
        lines.append("\nDirected Conditional Next Steps (EVOLVES_TO):")
        for h in hops:
            lines.append(f"- {h['check_question']}")
    if conflicts:
        lines.append("\nConflicting Evidence — path pending reviewer resolution:")
        for conflict in conflicts:
            lines.append("- " + " -> ".join(conflict["mechanism_ids"]))
            for observation in conflict["observations"]:
                label = "Supports trigger" if observation["status"] == "confirmed" else "Refutes trigger"
                criterion = conflict["criteria"].get(observation.get("criterion_id"))
                if criterion:
                    label += f" ({criterion})"
                lines.append(f"  {label}: {observation['quote']}")
            lines.append(f"  {conflict['question']}")
    if paths:
        lines.append("\nDirected Paths Confirmed by the Reviewer:")
        for path in paths:
            lines.append("- " + " -> ".join(path["mechanism_ids"]))
            for step in path["steps"]:
                if step.get("criterion_checks"):
                    for criterion in step["criterion_checks"]:
                        for observation in criterion["observations"]:
                            lines.append(f"  {criterion['label']}: {observation['quote']}")
                else:
                    lines.append(f"  Evidence: {step['source_quote']}")
            for memory in path["recalled_memories"]:
                lines.append(f"  Prior case [{memory['source']}]: {memory['raw_text']}")
            for followup in path["next_checks"]:
                if followup["trigger_status"] == PENDING:
                    lines.append(f"  {followup['check_question']}")
    if ver:
        lines.append(
            f"\nNumerical Rule Check ({ver['rule_id']} {ver.get('rule_version','')}): "
            f"status={ver['status']} | {ver.get('reason','')} | lean_verified={ver.get('lean_verified', False)}"
        )
    if qs:
        lines.append("\nMissing Evidence to Confirm with User:")
        for q in qs[:6]:
            lines.append(f"- {q}")

    return "\n".join(lines)


def route_candidate_mechanism(
    store: RelateMemoryStore,
    query: str,
    explicit_mechanism_id: str | None = None,
    llm: OpenAICompatClient | None = None,
) -> dict[str, Any]:
    return propose_candidate_mechanisms(store, query, explicit_mechanism_id=explicit_mechanism_id, llm=llm)


def search_memory(
    store: RelateMemoryStore,
    query: str,
    mechanism_id: str | None = None,
    axiom_inputs: dict[str, Any] | None = None,
    input_source: str = "request://search",
    target_tier: str = "strong",
    max_next_hops: int = 3,
    llm: OpenAICompatClient | None = None,
    embedder: TextEmbedder | None = None,
    run_lean: bool = False,
    condition_evidence: dict[str, Any] | None = None,
    axiom_id: str | None = None,
) -> dict[str, Any]:
    """Full Q -> R -> L (+ V) -> P -> F/S search pipeline."""
    event_facts = extract_event_facts(query, llm=llm)
    focus = _extract_focus_segment(query)
    review = assess_payment_liability(focus, event_facts.get("liability_roles"))
    payment_id = next((m["id"] for m in store.list_mechanisms() if m.get("assessor") == "payment_liability"), None)
    explicit = bool(mechanism_id and store.get_mechanism(mechanism_id))
    has_payment_evidence = bool(review["payment_recipients"] or review["refund_obligors"])
    review_in_progress = has_payment_evidence or review["method"] == "conflicting_evidence"
    payment_can_decide_route = review["status"] == "separated" or store.pack.get("id") == "public-demo"
    if not explicit and review_in_progress and payment_id and payment_can_decide_route:
        status = review["status"]
        reasons = {
            "separated": "The text assigns payment and refund or delivery liability to different entities.",
            "retained": "The payment recipient also bears the quoted obligation.",
            "unclear": "The payment and refund obligations need clarification.",
        }
        reason = reasons[status]
        candidates = [{"mechanism_id": payment_id, "score": 1.0, "reason": reason}] if status == "separated" else []
        route = {
            "mechanism_id": payment_id if candidates else None,
            "candidates": candidates,
            "method": review["method"],
            "reason": reason,
            "latency_sec": event_facts.get("latency_sec", 0.0),
        }
    else:
        route = propose_candidate_mechanisms(
            store, query, explicit_mechanism_id=mechanism_id, llm=llm, embedder=embedder
        )

    considered_payment_risk = any(c["mechanism_id"] == payment_id for c in route["candidates"])
    if not explicit and considered_payment_risk and review["status"] != "separated":
        remaining = [c for c in route["candidates"] if c["mechanism_id"] != payment_id]
        route["candidates"] = remaining
        route["mechanism_id"] = remaining[0]["mechanism_id"] if remaining else None
        route["reason"] = remaining[0]["reason"] if remaining else "The evidence leaves the payment and refund allocation open."
    mid = route["mechanism_id"]

    if not mid:
        questions = []
        if payment_id and (considered_payment_risk or review_in_progress) and review["question"]:
            questions.append(review["question"])
        elif not payment_id or review["status"] != "retained":
            questions.append("No existing seed mechanism matched with confidence; use the case facts or save a PendingCandidate.")
        out = {
            "query": query,
            "event_facts": event_facts,
            "payment_liability_review": review if payment_id else None,
            "route": route,
            "mechanism": None,
            "recalled_memories": [],
            "confusable_comparisons": [],
            "conditional_next_steps": [],
            "confirmed_evolution_paths": [],
            "evidence_conflicts": [],
            "missing_evidence_questions": questions,
            "numerical_verification": (
                verify_rule(store, axiom_id, axiom_inputs, input_source, run_lean) if axiom_id else None
            ),
            "target_tier": target_tier,
            "context_policy": "OUT_OF_GRAPH_ALLOWED: Do not force-fit this event into an unrelated seed mechanism.",
        }
        out["assembled_context"] = build_assembled_context(out, target_tier)
        return out

    fanout = max(0, min(max_next_hops, 20))
    ctx = store.query_mechanism_context(mid, max_next_hops=None if fanout else 0)
    mech = ctx["mechanism"]
    evidence = condition_evidence if isinstance(condition_evidence, dict) else {}
    checked_hops = check_edges(ctx["evolves_to"], focus, evidence)[:fanout]
    paths = confirmed_paths(store, mid, checked_hops, focus, evidence, fanout)
    reachable_checks = [([mid], checked_hops)]
    reachable_checks.extend((path["mechanism_ids"], path["next_checks"]) for path in paths)
    conflicts = [
        {
            "condition_id": edge["condition_id"],
            "mechanism_ids": [*prefix, edge["to_id"]],
            "trigger": edge["trigger"],
            "observations": edge["evidence_observations"],
            "criteria": {row["id"]: row["label"] for row in edge.get("criterion_checks", [])},
            "question": edge["check_question"],
        }
        for prefix, steps in reachable_checks
        for edge in steps
        if edge["trigger_status"] == REVIEWER_CONFLICT
    ]

    questions: list[str] = []
    if mid == payment_id and review["question"]:
        questions.append(review["question"])
    elif mid != payment_id and mech:
        questions.extend(mech.get("required_evidence") or [])
        if payment_id and review_in_progress and review["status"] == "unclear":
            questions.append(review["question"])
    for cp in ctx["confusable"]:
        if cp.get("separator_question"):
            questions.append(cp["separator_question"])
    memories = ctx["memories"] if mid != payment_id or review["status"] == "separated" else []
    for mem in memories:
        if mem.get("changed_clause"):
            questions.append(
                f"Past lesson ({mem['id']}) added clause: {mem['changed_clause']} — Is this present in the new proposal?"
            )

    attached = ctx["axioms"]
    rule_id = axiom_id or (attached[0]["id"] if len(attached) == 1 else None)
    if not rule_id and axiom_inputs is not None and store.pack.get("id") == "public-demo":
        rule_id = "B75"  # Existing callers may submit screening slots without a rule ID.
    eff_slots = axiom_inputs
    eff_source = input_source
    if rule_id == "B75" and eff_slots is None:
        auto_slots = extract_b75_slots_from_text(query)
        if auto_slots is not None:
            eff_slots = auto_slots
            eff_source = f"{input_source}#offline_b75_extract"
    verification = verify_rule(store, rule_id, eff_slots, eff_source, run_lean) if rule_id else None

    context_policy = (
        "FAST_MODEL_POLICY: May directly cite verified past memories and numerical verification outputs."
        if target_tier == "fast"
        else "STRONG_MODEL_POLICY: Receives verbatim quotes, boundaries, and missing-evidence questions; "
             "model and user decide whether the past lesson applies and may choose an out-of-graph explanation."
    )

    out = {
        "query": query,
        "event_facts": event_facts,
        "payment_liability_review": review if payment_id else None,
        "route": route,
        "mechanism": mech,
        "recalled_memories": memories,
        "confusable_comparisons": ctx["confusable"],
        "conditional_next_steps": checked_hops,
        "confirmed_evolution_paths": paths,
        "evidence_conflicts": conflicts,
        "missing_evidence_questions": questions,
        "numerical_verification": verification,
        "target_tier": target_tier,
        "context_policy": context_policy,
    }
    out["assembled_context"] = build_assembled_context(out, target_tier)
    return out
