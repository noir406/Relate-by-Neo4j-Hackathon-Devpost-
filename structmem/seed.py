# -*- coding: utf-8 -*-
"""Public inspectable seed graph for StructMem on Neo4j Relate.

Design constraints:
  - Public repository ships only curated public mechanism definitions, directed
    EVOLVES_TO edges with explicit non-empty triggers, directional CONFUSABLE_WITH
    evidence requirements, accurate Axiom specs (B75/B76/B78), and clearly labeled
    synthetic demo memories.
  - Real users' raw postmortems are written strictly to their own local .rl file.
"""
from __future__ import annotations

import json
import os
from typing import Any


PUBLIC_SEED: dict[str, Any] = {
    "version": "public-seed-v1.0",
    "mechanisms": [
        {
            "id": "B37a",
            "name": "Internalized Profit / Externalized Liability",
            "summary": "Core entity keeps upfront cashflow, margin, or dividends while shifting refund, delivery, or debt losses onto an external counterparty or thinly capitalized shell without expanding operational risk.",
            "required_evidence": [
                "Who collects upfront payment or retains core margin?",
                "Which legal entity bears refund, warranty, or delivery default liability?",
                "Did operating scale or risk-taking stay unchanged (distinguishing from B46 moral hazard)?",
            ],
        },
        {
            "id": "B46",
            "name": "Moral Hazard / Bailout-Induced Risk Expansion",
            "summary": "An expected external bailout, guarantee, or safety net removes downside penalty and induces the actor to expand leverage or take greater ex-ante risk.",
            "required_evidence": [
                "Is there an explicit or implicit third-party bailout / safety net?",
                "Did the actor visibly increase leverage, speed, or risk exposure BEFORE any loss occurred?",
            ],
        },
        {
            "id": "B4a5",
            "name": "Dual-Coding / Dog-Whistle Signal",
            "summary": "Innocent everyday phrasing preserves plausible deniability to outsiders while in-group targets decode an actionable threat, order, or escalation.",
            "required_evidence": [
                "Does the literal wording remain harmless and deniable to an outsider?",
                "Do specific insiders/counterparties decode a concrete action, threat, or sanction?",
            ],
        },
        {
            "id": "B4a3",
            "name": "Euphemistic Rebranding",
            "summary": "Negative reality (layoffs, pay cuts, downgrades) is renamed with polite or positive phrasing to lower resistance or rationalize losses.",
            "required_evidence": [
                "Is an already-visible negative outcome merely being renamed with softer vocabulary?",
                "Is there NO hidden operational command decoded exclusively by insiders?",
            ],
        },
        {
            "id": "B72",
            "name": "Root-Authority Revocation Invalidation",
            "summary": "Local copies remain physically and functionally intact (count/distribution unchanged), yet revoking upstream root authority instantly invalidates them and restoring root authority revives them.",
            "required_evidence": [
                "Does the local artifact remain intact with unchanged copy count?",
                "Does revoking/restoring an upstream root key, certificate, or authority toggle validity?",
            ],
        },
        {
            "id": "B22",
            "name": "Industrial Clone Oversupply",
            "summary": "Mass-produced near-identical clones flood distribution channels, crowding out originals and collapsing category value through saturation.",
            "required_evidence": [
                "Did copy volume expand massively across channels?",
                "Did value drop due to crowding/fatigue rather than an upstream revocation switch?",
            ],
        },
        {
            "id": "B17b",
            "name": "Front-Stage Shell / Surrogate Prestige",
            "summary": "A nominal front entity or persona collects trust/revenue while an undisclosed backstage actor controls decisions.",
            "required_evidence": [
                "Is the front-stage entity acting as a nominal shell while another party controls operations?",
            ],
        },
        {
            "id": "B20",
            "name": "Commons Depletion / Trust Exhaustion",
            "summary": "Unilateral extraction erodes shared channel or counterparty trust until the whole ecosystem stalls.",
            "required_evidence": [
                "Are multiple counterparties withdrawing participation after repeated uncompensated losses?",
            ],
        },
        {
            "id": "B75",
            "name": "Base-Rate Fallacy / False-Positive Dominance",
            "summary": "When true prevalence is low, even a high-sensitivity screening test produces more false positives than true positives (fp > tp).",
            "required_evidence": [
                "Total sample size (total) and actual positive count (actual_pos), or direct tp & fp counts.",
                "Test sensitivity and false-positive rate (fpr) on normal samples.",
            ],
        },
        {
            "id": "B76",
            "name": "Simpson's Reversal",
            "summary": "An aggregate rate reverses the direction observed within every stratified subgroup due to confounding group sizes.",
            "required_evidence": [
                "Subgroup success and total counts for both groups across strata (a1/na1, a2/na2 vs b1/nb1, b2/nb2).",
            ],
        },
        {
            "id": "B78",
            "name": "Discrete Ergodicity Breaking",
            "summary": "In a multiplicative process over discrete outcomes (prob, mult), ensemble expectation can exceed 1 while time-average wealth decays or hits an absorbing zero barrier (probability sum = 1 is an input validity check).",
            "required_evidence": [
                "Complete list of discrete outcomes [{prob, mult}] summing to 1.0.",
            ],
        },
    ],
    "confusable_pairs": [
        {
            "source_id": "B37a",
            "target_id": "B46",
            "shared_surface": "Actor keeps upside while expecting not to pay for downside.",
            "source_required_evidence": "Contract/entity split keeping upfront margin inside while shifting refund/delivery loss externally with unchanged operating scale.",
            "target_required_evidence": "Presence of an external bailout/guarantee that induced larger ex-ante leverage or risk-taking.",
            "separator_question": "Did the counterparty expand reckless risk because of a bailout (B46), OR keep operations unchanged while shifting liability via contract/shell structure (B37a)?",
        },
        {
            "source_id": "B46",
            "target_id": "B37a",
            "shared_surface": "Actor keeps upside while expecting not to pay for downside.",
            "source_required_evidence": "Presence of an external bailout/guarantee that induced larger ex-ante leverage or risk-taking.",
            "target_required_evidence": "Contract/entity split keeping upfront margin inside while shifting refund/delivery loss externally with unchanged operating scale.",
            "separator_question": "Is there evidence of ex-ante risk expansion caused by a safety net (B46), OR only static contractual risk shifting to a shell/supplier (B37a)?",
        },
        {
            "source_id": "B4a5",
            "target_id": "B4a3",
            "shared_surface": "Polite or everyday phrasing replaces blunt wording.",
            "source_required_evidence": "Harmless literal wording to outsiders paired with a concrete threat/action decoded by specific insiders.",
            "target_required_evidence": "Soft cosmetic rebranding of an already-open negative reality (e.g. layoffs) without an insider-only command.",
            "separator_question": "Does the phrasing carry a hidden actionable signal for insiders while staying deniable to outsiders (B4a5), OR merely soften bad news publicly (B4a3)?",
        },
        {
            "source_id": "B4a3",
            "target_id": "B4a5",
            "shared_surface": "Polite or everyday phrasing replaces blunt wording.",
            "source_required_evidence": "Soft cosmetic rebranding of an already-open negative reality without an insider-only command.",
            "target_required_evidence": "Harmless literal wording to outsiders paired with a concrete threat/action decoded by specific insiders.",
            "separator_question": "Is everyone meant to read only softened PR language (B4a3), OR are insiders decoding an actionable warning/order (B4a5)?",
        },
        {
            "source_id": "B72",
            "target_id": "B22",
            "shared_surface": "Copied artifacts suddenly lose value.",
            "source_required_evidence": "Intact local copies with unchanged volume fail instantly upon upstream root-authority revocation and recover upon restoration.",
            "target_required_evidence": "Massive increase in clone volume saturating channels and eroding value.",
            "separator_question": "Did intact copies stop working because upstream root trust was revoked (B72), OR because mass clones flooded the market (B22)?",
        },
        {
            "source_id": "B22",
            "target_id": "B72",
            "shared_surface": "Copied artifacts suddenly lose value.",
            "source_required_evidence": "Massive increase in clone volume saturating channels and eroding value.",
            "target_required_evidence": "Intact local copies with unchanged volume fail instantly upon upstream root-authority revocation.",
            "separator_question": "Is the failure caused by channel oversupply (B22), OR by an upstream revocation kill-switch (B72)?",
        },
    ],
    # Strictly directed edges with explicit non-empty triggers only (empty-trigger legacy edges excluded)
    "evolves_to": [
        {
            "from_id": "B37a",
            "to_id": "B17b",
            "prob": 0.34,
            "trigger": "Counterparty spins up nominal local subsidiaries or brand shells to separate upfront collection from refund claims.",
            "evidence_note": "Verify beneficial ownership and intercompany cash-sweep agreements.",
        },
        {
            "from_id": "B37a",
            "to_id": "B20",
            "prob": 0.26,
            "trigger": "Repeated uncompensated supplier or customer defaults cause counterparties to demand escrow or exit the channel.",
            "evidence_note": "Check recent payment-delay disputes or supplier churn.",
        },
        {
            "from_id": "B37a",
            "to_id": "B4a3",
            "prob": 0.14,
            "trigger": "Entity frames unilateral liability transfer as 'flexible partnership' or 'ecosystem synergy' during contract renewal.",
            "evidence_note": "Compare marketing terms against actual indemnity and refund clauses.",
        },
        {
            "from_id": "B4a5",
            "to_id": "B72",
            "prob": 0.22,
            "trigger": "After coded escalation warning goes unheeded, upstream authority revokes API keys, certificates, or platform access.",
            "evidence_note": "Audit dependencies on counterparty-controlled credentials before responding.",
        },
    ],
    "axioms": [
        {
            "id": "B75",
            "mechanism_id": "B75",
            "rule_version": "b75-v1.0",
            "name": "Base-Rate Fallacy / False-Positive Dominance",
            "verifier_kind": "quantitative_screening",
            "implemented": True,
            "lean_def": "AbstractMap.B75_FalsePositivesDominate",
            "summary": "Compares exact true-positive count (tp) vs false-positive count (fp); holds when fp > tp, refuted when tp >= fp.",
            "slots_schema": ["total", "actual_pos", "sensitivity", "fpr"],
        },
        {
            "id": "B76",
            "mechanism_id": "B76",
            "rule_version": "b76-v1.0",
            "name": "Simpson's Reversal",
            "verifier_kind": "quantitative_simpson",
            "implemented": False,
            "lean_def": "AbstractMap.B76_SimpsonReversal",
            "summary": "Planned verifier: stratified vs aggregated rate reversal (a1/na1, a2/na2 vs b1/nb1, b2/nb2).",
            "slots_schema": ["a1", "na1", "a2", "na2", "b1", "nb1", "b2", "nb2"],
        },
        {
            "id": "B78",
            "mechanism_id": "B78",
            "rule_version": "b78-v1.0",
            "name": "Discrete Ergodicity Breaking",
            "verifier_kind": "quantitative_gamble",
            "implemented": False,
            "lean_def": "AbstractMap.B78_DiscreteErgodicityBreaking",
            "summary": "Planned verifier: multiplicative ensemble growth vs time-average decay / absorbing zero; probability sum = 1 is an input check.",
            "slots_schema": ["outcomes"],
        },
    ],
    # Public synthetic demo memories (clearly labeled synthetic; never mixed into clean private user DBs unless requested)
    "synthetic_demo_memories": [
        {
            "id": "SYN-001",
            "mechanism_id": "B37a",
            "title": "Synthetic Postmortem: Upfront Rental Sub-Lease Shell",
            "raw_text": (
                "Postmortem (2024-09, Real Estate Lease Review): We prepaid 12 months of rent to a sub-leasing "
                "operator. Cash was swept immediately to the parent holding group, while refund and deposit "
                "obligations sat inside a thinly capitalized local LLC. When the LLC defaulted in month 7, "
                "we lost 5 months of prepaid rent. Afterward we added a mandatory rule: require parent joint "
                "guarantee or third-party escrow whenever collection entity != refund entity."
            ),
            "source": "synthetic://postmortem/2024-09-lease-review",
            "fact": "Sub-leasing parent swept 12 months of upfront rent while isolating refund liability in a thinly capitalized local LLC.",
            "trigger_condition": "Upfront cash collection or margin sits in a parent entity while refund, warranty, or delivery liability sits in a separate shell or external party with unchanged operating scale.",
            "outcome_or_verdict": "Lost 5 months of prepaid rent on LLC default; do not sign without parent guarantee or escrow.",
            "changed_clause": "Added mandatory joint-and-several parent refund guarantee or third-party escrow clause.",
            "domain_tag": "real_estate",
            "evidence_basis": "Directly demonstrates internalized upfront cashflow with externalized default liability (B37a).",
            "synthetic": True,
        },
        {
            "id": "SYN-002",
            "mechanism_id": "B4a5",
            "title": "Synthetic Postmortem: Coded Procurement Escalation",
            "raw_text": (
                "Postmortem (2025-03, Enterprise Vendor Review): During a billing dispute, the counterparty VP "
                "wrote 'let us have a quiet coffee to review compliance alignment'. Outsiders read it as routine "
                "courtesy, but insiders knew it signaled imminent contract termination. We missed our 48-hour "
                "audit-log export window. Updated our escalation playbook to treat polite adversarial check-ins "
                "during active disputes as formal notice triggers."
            ),
            "source": "synthetic://postmortem/2025-03-vendor-dispute",
            "fact": "Adversarial VP used harmless 'quiet coffee for compliance alignment' phrasing during an active dispute to signal contract termination.",
            "trigger_condition": "Counterparty uses literally harmless, deniable wording during an active dispute that insiders decode as an actionable sanction or termination warning.",
            "outcome_or_verdict": "Missed 48-hour audit export window; treat coded polite invitations in disputes as immediate escalation triggers.",
            "changed_clause": "Added 24-hour evidence-preservation trigger on informal dispute check-ins.",
            "domain_tag": "enterprise_ops",
            "evidence_basis": "Literally deniable phrasing carrying an insider-decoded escalation signal (B4a5).",
            "synthetic": True,
        },
    ],
}


def export_public_seed_json(path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(PUBLIC_SEED, f, ensure_ascii=False, indent=2)
    return path
