# -*- coding: utf-8 -*-
"""Cross-industry structural recall + directional CONFUSABLE_WITH comparison + tiered model packaging."""
from __future__ import annotations

import re
import time
from typing import Any

from .llm_client import OpenAICompatClient, extract_json_object
from .store import RelateMemoryStore
from .verify import verify_b75


# Fixed deterministic router hints for zero-key offline replay (always runs against real Relate .rl)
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
    """When multi-turn context is provided, isolate the final active event while keeping full query for inspection."""
    for marker in ("Turn 3", "第三跳", "New Proposal:", "New Contract:", "新方案：", "新合同："):
        if marker in query:
            return query.split(marker)[-1]
    return query


def route_candidate_mechanism(
    store: RelateMemoryStore,
    query: str,
    explicit_mechanism_id: str | None = None,
    llm: OpenAICompatClient | None = None,
) -> dict[str, Any]:
    t0 = time.time()
    if explicit_mechanism_id and store.get_mechanism(explicit_mechanism_id):
        return {
            "mechanism_id": explicit_mechanism_id,
            "method": "explicit",
            "reason": "Caller supplied explicit mechanism_id.",
            "latency_sec": 0.0,
        }

    mechanisms = store.list_mechanisms()

    # Optional BYOK LLM routing: sends ONLY the minimal text required for this step
    if llm and llm.enabled:
        try:
            catalog = "\n".join(f"{m['id']} ({m['name']}): {m['summary']}" for m in mechanisms)
            sys_prompt = (
                "Map the final active event to the single best mechanism_id from the list below, "
                "or return 'OUT_OF_GRAPH' if none fits.\n"
                'Output ONLY JSON: {"mechanism_id":"Bxx or OUT_OF_GRAPH","reason":"<=25 words"}\n\n'
                + catalog
            )
            usr_prompt = f"<event>\n{query}\n</event>\nReturn ONLY JSON."
            txt, dt, cached = llm.chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                model=llm.fast_model,
                temp=0.1,
            )
            obj = extract_json_object(txt)
            mid = str(obj.get("mechanism_id") or "").strip()
            if mid == "OUT_OF_GRAPH":
                return {
                    "mechanism_id": None,
                    "method": "llm_cached" if cached else "llm_fast_router",
                    "reason": str(obj.get("reason") or "Event lies outside current seed mechanisms."),
                    "latency_sec": dt,
                }
            if mid and store.get_mechanism(mid):
                return {
                    "mechanism_id": mid,
                    "method": "llm_cached" if cached else "llm_fast_router",
                    "reason": str(obj.get("reason") or "").strip(),
                    "latency_sec": dt,
                }
        except Exception:
            pass

    # Deterministic offline router on focus segment (reproducible with zero API key)
    focus = _extract_focus_segment(query).lower()
    best_id, best_hits = None, 0
    for mid, kws in OFFLINE_ROUTER_RULES:
        hits = sum(1 for kw in kws if kw.lower() in focus)
        if hits > best_hits:
            best_id, best_hits = mid, hits

    if not best_id:
        tokens = set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", focus))
        for m in mechanisms:
            blob = f"{m['name']} {m['summary']}".lower()
            hits = sum(1 for tok in tokens if tok in blob)
            if hits > best_hits:
                best_id, best_hits = m["id"], hits

    return {
        "mechanism_id": best_id,
        "method": "deterministic_offline",
        "reason": f"Matched {best_hits} structural cue(s) in active event." if best_id else "No mechanism matched; out-of-graph answer allowed.",
        "latency_sec": round(time.time() - t0, 4),
    }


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
    """Search user's Relate .rl graph and return quote-backed past lessons, boundaries, and missing-evidence checks."""
    route = route_candidate_mechanism(store, query, explicit_mechanism_id=mechanism_id, llm=llm)
    mid = route["mechanism_id"]

    if not mid:
        return {
            "query": query,
            "route": route,
            "mechanism": None,
            "recalled_memories": [],
            "confusable_comparisons": [],
            "conditional_next_steps": [],
            "missing_evidence_questions": [
                "No existing seed mechanism matched with confidence; proceed with direct fact analysis or save a new PendingCandidate."
            ],
            "numerical_verification": None,
            "target_tier": target_tier,
            "context_policy": "OUT_OF_GRAPH_ALLOWED: Do not force-fit this event into an unrelated seed mechanism.",
        }

    ctx = store.query_mechanism_context(mid, max_next_hops=max_next_hops)
    mech = ctx["mechanism"]

    # Build explicit missing-evidence checklist for the user / downstream model
    questions: list[str] = []
    if mech:
        questions.extend(mech.get("required_evidence") or [])
    for cp in ctx["confusable"]:
        if cp.get("separator_question"):
            questions.append(cp["separator_question"])
    for mem in ctx["memories"]:
        if mem.get("changed_clause"):
            questions.append(f"Past lesson ({mem['id']}) added clause: {mem['changed_clause']} — Is this present in the new proposal?")

    # Optional B75 numerical verification if mechanism is B75 or axiom_inputs explicitly provided
    verification = None
    if mid == "B75" or axiom_inputs is not None:
        verification = verify_b75(
            slots=axiom_inputs,
            input_source=input_source,
            store=store,
            run_lean=run_lean,
        )

    if target_tier == "fast":
        context_policy = (
            "FAST_MODEL_POLICY: May directly cite verified past memories and numerical verification outputs."
        )
    else:
        context_policy = (
            "STRONG_MODEL_POLICY: Receives original postmortem quotes, mechanism boundaries, and missing-evidence questions; "
            "the model and user decide whether the past lesson applies and may choose an out-of-graph grounded explanation."
        )

    return {
        "query": query,
        "route": route,
        "mechanism": mech,
        "recalled_memories": ctx["memories"],
        "confusable_comparisons": ctx["confusable"],
        "conditional_next_steps": ctx["evolves_to"],
        "missing_evidence_questions": questions,
        "numerical_verification": verification,
        "target_tier": target_tier,
        "context_policy": context_policy,
    }
