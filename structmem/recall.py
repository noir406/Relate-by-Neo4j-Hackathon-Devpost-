# -*- coding: utf-8 -*-
"""Box R + L + P -> F/S: Event fact extraction, candidate mechanisms, EVOLVES_TO trigger checking,
directional CONFUSABLE_WITH comparison, and tiered fast/strong context packaging.
"""
from __future__ import annotations

import re
import time
from typing import Any

from .llm_client import OpenAICompatClient, extract_json_object
from .store import RelateMemoryStore
from .verify import verify_b75


OFFLINE_ROUTER_RULES: list[tuple[str, list[str]]] = [
    (
        "B37a",
        [
            "margin", "upfront", "parent", "subsidiary", "shell", "refund", "supplier", "factory", "liability",
            "分红", "预付", "母公司", "空壳", "退款", "代工厂", "违约", "兜底转移", "谁先收款", "承担损失",
        ],
    ),
    (
        "B46",
        [
            "bailout", "moral hazard", "too big to fail", "safety net", "more reckless", "expanded leverage",
            "救市", "刚性兑付", "道德风险", "加杠杆飙车", "事前冒险",
        ],
    ),
    (
        "B4a5",
        [
            "quiet coffee", "compliance alignment", "dog whistle", "deniable", "coded", "insiders decode",
            "喝茶", "吃鱼", "狗哨", "暗语", "默契解码", "免责空间",
        ],
    ),
    (
        "B4a3",
        [
            "graduating talent", "euphemism", "rebranding layoffs", "cost optimization",
            "输送人才", "薪酬优化", "委婉美化", "性价比",
        ],
    ),
    (
        "B72",
        [
            "root key", "root certificate", "revoked", "kill-switch", "signing key", "intact copies",
            "根证书", "根签名", "吊销", "权源", "门禁卡",
        ],
    ),
    (
        "B22",
        [
            "flooded", "mass-produced clones", "oversupply", "crowding out",
            "洗稿", "换皮量产", "铺满货架", "审美疲劳",
        ],
    ),
    (
        "B75",
        [
            "false positive", "base rate", "sensitivity", "fpr", "screening test", "true positive",
            "假阳性", "基础概率", "检出率", "误报率", "筛查",
        ],
    ),
]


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
                'Return ONLY JSON: {"active_summary":"","cash_or_benefit_holder":"","loss_or_liability_bearer":"","scale_or_risk_change":"","missing_or_unclear":[]}'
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
            catalog = "\n".join(f"{m['id']} ({m['name']}): {m['summary']}" for m in mechanisms)
            sys_prompt = (
                "Propose up to 2 candidate mechanism_ids for the final active event, or return empty list if OUT_OF_GRAPH.\n"
                'Output ONLY JSON: {"candidates":[{"mechanism_id":"Bxx","score":0.9,"reason":"<=20 words"}]}\n\n'
                + catalog
            )
            usr_prompt = f"<event>\n{query}\n</event>\nReturn ONLY JSON."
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
                if mid and store.get_mechanism(mid):
                    valid.append({
                        "mechanism_id": mid,
                        "score": float(c.get("score", 0.5)),
                        "reason": str(c.get("reason") or "").strip(),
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
    for mid, kws in OFFLINE_ROUTER_RULES:
        matched = [kw for kw in kws if kw.lower() in focus]
        if matched:
            scored.append((len(matched), mid, matched))
    scored.sort(key=lambda x: x[0], reverse=True)

    cands = [
        {"mechanism_id": mid, "score": round(min(1.0, cnt / 3.0), 2), "reason": f"Matched cues: {matched[:4]}"}
        for cnt, mid, matched in scored[:top_k]
    ]
    if not cands:
        tokens = set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", focus))
        lex_hits = []
        for m in mechanisms:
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


def _check_evolves_triggers(evolves_edges: list[dict[str, Any]], query_focus: str) -> list[dict[str, Any]]:
    """Box L: Actively check each directed EVOLVES_TO edge's trigger against the incoming event text."""
    focus_tokens = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", (query_focus or "").lower()))
    stop = {"that", "this", "with", "from", "into", "their", "while", "when", "during", "after", "which"}
    focus_tokens -= stop

    checked = []
    for e in evolves_edges:
        trig_tokens = set(re.findall(r"[a-z0-9_]{4,}|[\u4e00-\u9fff]{2}", (e.get("trigger") or "").lower())) - stop
        overlap = sorted(focus_tokens & trig_tokens)
        status = "matched" if len(overlap) >= 2 else "unverified_check_needed"
        item = dict(e)
        item["trigger_status"] = status
        item["matched_cues"] = overlap[:6]
        item["check_question"] = (
            f"Trigger evidence found ({', '.join(overlap[:4])}); verify risk of evolving to {e['to_id']} ({e['to_name']})."
            if status == "matched"
            else f"Unverified evolution trigger toward {e['to_id']} ({e['to_name']}): check whether '{e['trigger']}' applies."
        )
        checked.append(item)
    return checked


def build_assembled_context(result: dict[str, Any], target_tier: str) -> str:
    """Box P -> F / S: Build ready-to-inject context packet differentiated for fast vs strong models."""
    mech = result.get("mechanism")
    mems = result.get("recalled_memories") or []
    cps = result.get("confusable_comparisons") or []
    hops = result.get("conditional_next_steps") or []
    qs = result.get("missing_evidence_questions") or []
    ver = result.get("numerical_verification")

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
            lines.append(f"- -> {h['to_id']} ({h['to_name']}, p={h['prob']}, trigger={h['trigger_status']}): {h['trigger']}")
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
    run_lean: bool = True,
) -> dict[str, Any]:
    """Full Q -> R -> L (+ V) -> P -> F/S search pipeline."""
    event_facts = extract_event_facts(query, llm=llm)
    route = propose_candidate_mechanisms(store, query, explicit_mechanism_id=mechanism_id, llm=llm)
    mid = route["mechanism_id"]

    if not mid:
        out = {
            "query": query,
            "event_facts": event_facts,
            "route": route,
            "mechanism": None,
            "recalled_memories": [],
            "confusable_comparisons": [],
            "conditional_next_steps": [],
            "missing_evidence_questions": [
                "No existing seed mechanism matched with confidence; proceed with direct fact analysis or save a PendingCandidate."
            ],
            "numerical_verification": None,
            "target_tier": target_tier,
            "context_policy": "OUT_OF_GRAPH_ALLOWED: Do not force-fit this event into an unrelated seed mechanism.",
        }
        out["assembled_context"] = build_assembled_context(out, target_tier)
        return out

    ctx = store.query_mechanism_context(mid, max_next_hops=max_next_hops)
    mech = ctx["mechanism"]
    checked_hops = _check_evolves_triggers(ctx["evolves_to"], _extract_focus_segment(query))

    questions: list[str] = []
    if mech:
        questions.extend(mech.get("required_evidence") or [])
    for cp in ctx["confusable"]:
        if cp.get("separator_question"):
            questions.append(cp["separator_question"])
    for mem in ctx["memories"]:
        if mem.get("changed_clause"):
            questions.append(
                f"Past lesson ({mem['id']}) added clause: {mem['changed_clause']} — Is this present in the new proposal?"
            )

    verification = None
    if mid == "B75" or axiom_inputs is not None:
        verification = verify_b75(
            slots=axiom_inputs,
            input_source=input_source,
            store=store,
            run_lean=run_lean,
        )

    context_policy = (
        "FAST_MODEL_POLICY: May directly cite verified past memories and numerical verification outputs."
        if target_tier == "fast"
        else "STRONG_MODEL_POLICY: Receives verbatim quotes, boundaries, and missing-evidence questions; "
             "model and user decide whether the past lesson applies and may choose an out-of-graph explanation."
    )

    out = {
        "query": query,
        "event_facts": event_facts,
        "route": route,
        "mechanism": mech,
        "recalled_memories": ctx["memories"],
        "confusable_comparisons": ctx["confusable"],
        "conditional_next_steps": checked_hops,
        "missing_evidence_questions": questions,
        "numerical_verification": verification,
        "target_tier": target_tier,
        "context_policy": context_policy,
    }
    out["assembled_context"] = build_assembled_context(out, target_tier)
    return out
