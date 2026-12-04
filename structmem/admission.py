# -*- coding: utf-8 -*-
"""Box B + C: Automatic structured field extraction from raw_text + 3-state Admission Control.

Returns:
  - 'stored'            : written into the user's local Relate .rl with verbatim raw_text & source
  - 'duplicate'         : idempotently returns the exact existing memory_id
  - 'needs_info'        : returns exact missing_fields so user/agent can supply missing evidence
  - 'pending_candidate' : preserves out-of-graph grounded user paths without forcing a seed bridge
"""
from __future__ import annotations

import re
from typing import Any

from .llm_client import OpenAICompatClient, extract_json_object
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


def _split_sentences(raw_text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？.!?;\n])\s*", (raw_text or "").strip())
    return [p.strip() for p in parts if len(p.strip()) >= 8]


def extract_postmortem_fields(
    raw_text: str,
    llm: OpenAICompatClient | None = None,
) -> dict[str, Any]:
    """Box B: Extract {title, fact, trigger_condition, outcome_or_verdict, changed_clause, domain_tag}
    from a raw postmortem paragraph while preserving raw_text untouched.
    Never invents missing fields: leaves absent fields empty so Admission Control asks for them!
    """
    text = (raw_text or "").strip()
    if len(text) < 20:
        return {"extraction_method": "skipped_too_short"}

    # 1) Optional BYOK LLM extraction (sends ONLY raw_text required for this step)
    if llm and llm.enabled:
        try:
            sys_prompt = (
                "Extract structured postmortem fields ONLY from facts explicitly present in the text. "
                "Do NOT invent missing information; leave any absent field as an empty string.\n"
                'Return ONLY valid JSON: {"title":"","fact":"","trigger_condition":"","outcome_or_verdict":"","changed_clause":"","domain_tag":""}'
            )
            txt, dt, cached = llm.chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": text}],
                model=llm.fast_model,
                temp=0.0,
            )
            obj = extract_json_object(txt)
            if obj:
                obj["extraction_method"] = "llm_cached" if cached else "llm_extract"
                obj["extraction_latency_sec"] = dt
                return obj
        except Exception:
            pass

    # 2) Deterministic offline sentence-role extractor (strictly extractive, zero hallucination)
    sents = _split_sentences(text)
    fact_cues = ("prepaid", "swept", "collected", "subsidiary", "parent", "shell", "signed", "charged", "wrote", "revoked",
                 "预付", "收款", "上划", "母公司", "空壳", "子公司", "分红", "违约", "签署", "吊销", "发出")
    outcome_cues = ("lost", "defaulted", "missed", "absorbed", "froze", "failed", "never", "do not", "reject", "outage",
                    "损失", "亏了", "踩坑", "违约", "错过", "停摆", "绝不", "拒绝", "止损", "教训")
    clause_cues = ("clause", "rule", "added", "changed", "updated", "require", "escrow", "guarantee", "playbook", "trigger",
                   "条款", "约定", "改成", "改为", "新增", "要求", "担保", "托管", "规则", "必须")
    trigger_cues = ("whenever", "when ", "if ", "unless", "condition", "entity !=", "differs from", "during active",
                    "只要", "当", "前提", "如果", "一旦", "条件", "且规模未变", "凡是")

    fact = ""
    outcome = ""
    changed_clause = ""
    trigger_cond = ""

    for s in sents:
        low = s.lower()
        if not fact and any(c in low for c in fact_cues):
            fact = s
        if not outcome and any(c in low for c in outcome_cues):
            outcome = s
        if not changed_clause and any(c in low for c in clause_cues):
            changed_clause = s
        if not trigger_cond and any(c in low for c in trigger_cues):
            trigger_cond = s

    # If a concrete clause/rule sentence contains the condition ("require ... whenever ..."), reuse that exact span
    if not trigger_cond and changed_clause and any(w in changed_clause.lower() for w in ("whenever", "when", "if", "require", "只要", "当", "必须", "要求")):
        trigger_cond = changed_clause

    title = ""
    m_head = re.match(r"^(?:Postmortem|复盘|Case)\s*[:：(（][^）)\n]{2,50}[）):：]?", text)
    if m_head:
        title = m_head.group(0).strip(" :：")
    elif fact:
        title = fact[:56].rstrip(".,;。；")

    domain = "general"
    low_all = text.lower()
    if any(k in low_all for k in ("rent", "lease", "real estate", "租房", "长租", "房东")):
        domain = "real_estate"
    elif any(k in low_all for k in ("factory", "supplier", "supply chain", "代工厂", "供应链")):
        domain = "manufacturing"
    elif any(k in low_all for k in ("saas", "reseller", "sla", "software", "软件", "云端")):
        domain = "saas_b2b"
    elif any(k in low_all for k in ("procurement", "vendor", "audit", "采购", "合规")):
        domain = "enterprise_ops"

    return {
        "title": title,
        "fact": fact,
        "trigger_condition": trigger_cond,
        "outcome_or_verdict": outcome,
        "changed_clause": changed_clause,
        "domain_tag": domain,
        "extraction_method": "deterministic_offline_extractive",
    }


def admit_memory(
    store: RelateMemoryStore,
    payload: dict[str, Any],
    dup_threshold: float = 0.55,
    llm: OpenAICompatClient | None = None,
) -> dict[str, Any]:
    """Box B + C: Extract missing structured fields from raw_text (never fabricating), then gate into Relate .rl."""
    raw_text = str(payload.get("raw_text") or "").strip()
    source = str(payload.get("source") or "").strip()

    extracted: dict[str, Any] = {}
    need_extract = any(
        not str(payload.get(k) or "").strip()
        for k in ("title", "fact", "trigger_condition", "outcome_or_verdict", "changed_clause")
    )
    if raw_text and need_extract:
        extracted = extract_postmortem_fields(raw_text, llm=llm)

    def _pick(key: str) -> str:
        explicit = str(payload.get(key) or "").strip()
        return explicit if explicit else str(extracted.get(key) or "").strip()

    mechanism_id = str(payload.get("mechanism_id") or "").strip()
    title = _pick("title")
    fact = _pick("fact")
    trigger_condition = _pick("trigger_condition")
    outcome_or_verdict = _pick("outcome_or_verdict")
    changed_clause = _pick("changed_clause")
    domain_tag = _pick("domain_tag") or "general"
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
            "extracted": extracted,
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
            "extracted": extracted,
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
                "extracted": extracted,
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
        "domain_tag": domain_tag,
        "evidence_basis": evidence_basis or f"Anchored to {mechanism_id} based on extracted fact & trigger_condition.",
        "synthetic": bool(payload.get("synthetic", False)),
    })
    return {
        "status": "stored",
        "memory_id": stored["id"],
        "extracted": extracted,
        "missing_fields": [],
        "stored": stored,
    }
