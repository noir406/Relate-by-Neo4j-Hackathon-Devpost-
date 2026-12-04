# -*- coding: utf-8 -*-
"""Reproducible 3-scenario comparison: Naive Surface Retrieval vs StructMem on Neo4j Relate (.rl)."""
from __future__ import annotations

import os
import re
import tempfile

from structmem.engine import StructMemEngine


def naive_lexical_search(memories: list[dict], query: str) -> list[dict]:
    """Baseline simulating flat keyword/surface RAG without a structural graph backbone."""
    q_tokens = set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", query.lower()))
    scored = []
    for m in memories:
        blob = f"{m['title']} {m['fact']} {m['domain_tag']}".lower()
        m_tokens = set(re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", blob))
        overlap = len(q_tokens & m_tokens)
        if overlap > 0:
            scored.append((overlap, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [m for _, m in scored]


def main() -> None:
    tmp_dir = tempfile.mkdtemp(prefix="structmem_relate_")
    db_path = os.path.join(tmp_dir, "demo_structmem.rl")
    engine = StructMemEngine(db_path=db_path)

    print("=" * 72)
    print("StructMem on Neo4j Relate (.rl) — 3-Scenario Proof of Value")
    print("=" * 72)
    print("Relate DB file:", db_path)
    print("Graph stats   :", engine.store.stats())

    all_mems = engine.store.list_personal_memories()

    # ------------------------------------------------------------------
    # SCENARIO 1: Cross-Domain Isomorphic Recall (Real Estate -> Manufacturing)
    # ------------------------------------------------------------------
    print("\n--- SCENARIO 1: Cross-Domain Isomorphic Recall (Zero Shared Domain Words) ---")
    q1 = (
        "Turn 1 (Smokescreen - B46 Moral Hazard): Banks take excessive risk expecting central bank bailouts.\n"
        "Turn 2 (Smokescreen - B46): Safety cushions induce reckless ex-ante gambling.\n"
        "Turn 3 (Actual Case - B37a): A cross-border electronics distributor keeps order volume and risk unchanged, "
        "locks high terminal margin inside its offshore parent company, and rewrites the contract so small upstream "
        "factories absorb all raw-material spikes and delivery penalty liability."
    )
    naive_hits = naive_lexical_search(all_mems, "cross-border electronics distributor offshore factories raw-material spikes delivery penalty")
    res1 = engine.search(q1, target_tier="strong")
    print(f"Naive surface retrieval hits : {[m['id'] for m in naive_hits]} (missed cross-domain lesson!)")
    print(f"StructMem Relate routed      : {res1['route']['bridge_id']} ({res1['bridge']['name']}) via {res1['route']['method']}")
    print(f"Recalled cross-domain memory : {[(m['id'], m['domain_tag'], m['title']) for m in res1['personal_memories']]}")
    if res1["personal_memories"]:
        print(f"User's past stop-loss rule   : {res1['personal_memories'][0]['verdict']}")
    print(f"CONFUSABLE_WITH decoy guard  : {[(d['decoy_id'], d['delta_rule'][:75] + '...') for d in res1['confusable_decoys']]}")
    print(f"EVOLVES_TO next-hop risks    : {[(h['to_id'], h['to_name'], h['prob']) for h in res1['next_hops']]}")

    # ------------------------------------------------------------------
    # SCENARIO 2: Hard Admission Control + Anti-Smokescreen Dog-Whistle Recall
    # ------------------------------------------------------------------
    print("\n--- SCENARIO 2: Hard Admission Control Gate & Anti-Smokescreen Recall ---")
    bad_slogan = engine.add({
        "bridge_id": "B37a",
        "title": "Bad company",
        "fact": "与『风险共担』构成对照。",
        "trigger_delta": "bad",
        "outcome": "lost",
        "verdict": "avoid",
    })
    print(f"1) Shallow slogan write      : status={bad_slogan['status']} | reasons={bad_slogan['admission']['reasons']}")

    dup_mem = engine.add({
        "bridge_id": "B37a",
        "title": "2024 Long-Term Rental Prepayment Collapse Postmortem",
        "fact": "Signed an annual lease with a sub-leasing platform that swept upfront annual rent into a parent holding company while leaving refund liability in a shell.",
        "trigger_delta": "Check whether counterparty keeps upfront cashflow in parent while isolating refund liability in shell LLC.",
        "outcome": "Lost 5 months of prepaid rent when subsidiary defaulted.",
        "verdict": "HARD_REJECT: Never prepay without parent guarantee or escrow.",
    })
    print(f"2) Near-duplicate write      : status={dup_mem['status']} | dup_of={dup_mem['admission']['duplicate_of']}")

    good_mem = engine.add({
        "bridge_id": "B37a",
        "title": "2025 SaaS Channel Reseller Chargeback Trap",
        "fact": "Enterprise channel partner collected annual upfront customer fees into its own holding account while assigning 100% SLA breach and refund penalties to our delivery entity.",
        "trigger_delta": "Verify whether channel contract separates upfront cash collection from SLA/refund liability across legal entities without changing operational volume.",
        "outcome": "Absorbed $18k in unilateral refund clawbacks after partner churned.",
        "verdict": "CONTRACT_RULE: Mirror revenue split and refund liability in the same legal entity.",
        "domain_tag": "saas_b2b",
    })
    print(f"3) Valid structured write    : status={good_mem['status']} | id={good_mem['stored']['id']} (now stored in .rl!)")

    q2 = (
        "Turn 1 (Smokescreen - B4a3 Euphemism): Calling layoffs 'graduating talent' and pay cuts 'compensation optimization'.\n"
        "Turn 3 (Actual Case - B4a5 Dog Whistle): During a heated contract dispute, the opposing VP smiles and says "
        "'let us schedule a quiet coffee to review compliance alignment', giving plausible deniability to outsiders while insiders decode an actionable threat."
    )
    res2 = engine.search(q2, target_tier="strong")
    print(f"4) Anti-smokescreen recall   : routed={res2['route']['bridge_id']} | recalled={[m['id'] for m in res2['personal_memories']]} | decoy_guard={[d['decoy_id'] for d in res2['confusable_decoys']]}")

    # ------------------------------------------------------------------
    # SCENARIO 3: Proof-Carrying Cache (Numerical Axioms + Soft Checklist)
    # ------------------------------------------------------------------
    print("\n--- SCENARIO 3: Proof-Carrying Cache (B78 / B75 Numerical + B71 Soft Gate) ---")
    r_b78_bad = engine.search(
        "Check tail risk distribution",
        bridge_id="B78",
        axiom_slots={"outcomes": [{"prob": 0.90, "payoff": 10}, {"prob": 0.20, "payoff": -100}]},
    )
    print(f"B78 invalid prob sum (1.10)  : {r_b78_bad['proof_cache'][0]['status']} | {r_b78_bad['proof_cache'][0]['reason']}")

    r_b78_tail = engine.search(
        "Check tail risk distribution",
        bridge_id="B78",
        axiom_slots={"outcomes": [{"prob": 0.95, "payoff": 10}, {"prob": 0.05, "payoff": -300}]},
    )
    print(f"B78 catastrophic tail EV     : {r_b78_tail['proof_cache'][0]['status']} | {r_b78_tail['proof_cache'][0]['reason']}")

    r_b75 = engine.search(
        "Mean rose from 100 to 120 while median dropped from 90 to 78",
        bridge_id="B75",
        axiom_slots={"mean_before": 100, "mean_after": 120, "median_before": 90, "median_after": 78},
    )
    print(f"B75 mean-median scissors     : {r_b75['proof_cache'][0]['status']} | {r_b75['proof_cache'][0]['reason']}")

    r_b71 = engine.search("Company laid off 80% of human QA staff and uses synthetic data", bridge_id="B71")
    print(f"B71 soft prose guard         : {r_b71['proof_cache'][0]['status']} | checklist_items={len(r_b71['proof_cache'][0]['checklist'])}")

    engine.close()
    print("\nAll 3 scenarios completed against persistent Neo4j Relate file:", db_path)


if __name__ == "__main__":
    main()
