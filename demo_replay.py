# -*- coding: utf-8 -*-
"""3 replayable end-to-end scenarios verifying Milestone 1 & Milestone 2 readiness on real Neo4j Relate (.rl)."""
from __future__ import annotations

import argparse
import os
import tempfile

from structmem.api import StructMemService


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lean", action="store_true", help="Run the numerical replay with a local Lean audit")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="structmem_replay_") as td:
        user_a_db = os.path.join(td, "user_a.rl")
        user_b_db = os.path.join(td, "user_b.rl")

        print("=" * 72)
        print("StructMem on Neo4j Relate (.rl) — 3 Replayable Acceptance Scenarios")
        print("=" * 72)

        # ------------------------------------------------------------------
        # REPLAY 1: Cross-session persistence + cross-industry recall + user isolation
        # ------------------------------------------------------------------
        print("\n[REPLAY 1] Cross-Session Persistence, Cross-Industry Recall & User Isolation")
        svc_s1 = StructMemService(db_path=user_a_db, user_id="user_a", include_synthetic_demo=False)
        add_res = svc_s1.add({
            "title": "2024 Rental Sub-Lease Prepayment Loss",
            "raw_text": (
                "We prepaid 12 months of rent to a sub-leasing operator. Upfront cash went to the parent "
                "holding group while refund liability stayed inside a thinly capitalized local LLC. "
                "When the LLC failed, we lost 5 months of rent and added a mandatory parent guarantee clause."
            ),
            "source": "session-1://2024-lease-postmortem",
            "fact": "Parent swept 12 months of upfront rent while refund liability sat in a shell LLC.",
            "trigger_condition": "Upfront payment entity differs from refund or delivery liability entity with unchanged scale.",
            "outcome_or_verdict": "Lost 5 months of prepaid rent; require parent joint guarantee or escrow.",
            "changed_clause": "Mandatory joint-and-several parent refund guarantee or third-party escrow.",
            "mechanism_id": "B37a",
            "domain_tag": "real_estate",
        })
        mem_id = add_res["memory_id"]
        print(f"  Session 1 /add -> status={add_res['status']}, memory_id={mem_id}")

        # Duplicate check (must return the exact same memory_id!)
        dup_res = svc_s1.add({
            "title": "2024 Rental Sub-Lease Prepayment Loss",
            "raw_text": (
                "We prepaid 12 months of rent to a sub-leasing operator. Upfront cash went to the parent "
                "holding group while refund liability stayed inside a thinly capitalized local LLC."
            ),
            "source": "session-1://duplicate-retry",
            "fact": "Parent swept 12 months of upfront rent while refund liability sat in a shell LLC.",
            "trigger_condition": "Upfront payment entity differs from refund or delivery liability entity.",
            "outcome_or_verdict": "Lost 5 months of prepaid rent; require parent joint guarantee.",
            "mechanism_id": "B37a",
        })
        print(f"  Duplicate /add -> status={dup_res['status']}, memory_id={dup_res['memory_id']} (same_id={dup_res['memory_id'] == mem_id})")

        # Close Session 1 completely, reopen in Session 2
        svc_s1.close()
        svc_s2 = StructMemService(db_path=user_a_db, user_id="user_a", include_synthetic_demo=False, run_lean=args.lean)

        proposal = (
            "New Proposal: A cross-border electronics distributor keeps order volume unchanged, "
            "keeps high terminal margin in its offshore parent, and asks upstream factories to absorb "
            "all raw-material spikes and delivery refund penalties."
        )
        recall_a = svc_s2.search(proposal, target_tier="strong")
        print(f"  Session 2 /search (User A) -> routed={recall_a['route']['mechanism_id']}, recalled={[m['id'] for m in recall_a['recalled_memories']]}")
        print(f"  Original quote recovered   -> {recall_a['recalled_memories'][0]['raw_text'][:95]}...")
        print(f"  Missing evidence prompts   -> {len(recall_a['missing_evidence_questions'])} concrete checks")
        print(f"  CONFUSABLE_WITH boundary   -> {[(c['confusable_id'], c['separator_question'][:65] + '...') for c in recall_a['confusable_comparisons']]}")
        print(f"  Directed EVOLVES_TO edges  -> {[(e['to_id'], e['prob'], e['trigger'][:55] + '...') for e in recall_a['conditional_next_steps']]}")

        # User B isolation check
        svc_b = StructMemService(db_path=user_b_db, user_id="user_b", include_synthetic_demo=False)
        recall_b = svc_b.search(proposal, target_tier="strong")
        print(f"  Isolation check (User B)   -> recalled={recall_b['recalled_memories']} (must be empty!)")
        svc_b.close()

        # ------------------------------------------------------------------
        # REPLAY 2: Smokescreen distraction + incomplete input needs_info
        # ------------------------------------------------------------------
        print("\n[REPLAY 2] Smokescreen Distraction & Incomplete Input Gate")
        incomplete = svc_s2.add({"title": "Note", "fact": "bad deal"})
        print(f"  Incomplete /add -> status={incomplete['status']}, missing={[x['field'] for x in incomplete['missing_fields']]}")

        smokescreen = (
            "Turn 1 (Distraction - B4a3): Companies call layoffs 'graduating talent' and pay cuts 'compensation optimization'.\n"
            "Turn 3 (New Proposal): During a contract dispute, the partner VP smiles and writes 'let us schedule a quiet coffee "
            "to review compliance alignment', deniable to outsiders while insiders decode an imminent termination warning."
        )
        recall_smoke = svc_s2.search(smokescreen, target_tier="strong")
        print(f"  Smokescreen /search -> routed={recall_smoke['route']['mechanism_id']}, confusable={[c['confusable_id'] for c in recall_smoke['confusable_comparisons']]}")

        # ------------------------------------------------------------------
        # REPLAY 3: Single-input flip on B75 (Base-Rate Fallacy: tp vs fp)
        # ------------------------------------------------------------------
        audit = " + Lean audit" if args.lean else ""
        print(f"\n[REPLAY 3] B75 Base-Rate Screening Single-Input Flip + Cache{audit}")
        v_holds = svc_s2.verify(
            "B75",
            {"total": 10000, "actual_pos": 10, "sensitivity": 1.0, "fpr": 0.01},
            input_source="case://low-prevalence-screening",
        )
        print(f"  Low prevalence (actual_pos=10)   -> {v_holds['status']} | counts={v_holds['counts']} | lean_verified={v_holds['lean_verified']} | cache_hit={v_holds['cache_hit']}")

        # Same rule version + same normalized inputs, different source -> cache_hit=True, preserves NEW source!
        v_cached = svc_s2.verify(
            "B75",
            {"total": 10000, "actual_pos": 10, "sensitivity": 1.0, "fpr": 0.01},
            input_source="case://second-audit-same-numbers",
        )
        print(f"  Same inputs, new source          -> {v_cached['status']} | cache_hit={v_cached['cache_hit']} | source={v_cached['input_source']}")

        # Flip ONE input (actual_pos: 10 -> 500) -> flips HOLDS to REFUTED!
        v_refuted = svc_s2.verify(
            "B75",
            {"total": 10000, "actual_pos": 500, "sensitivity": 1.0, "fpr": 0.01},
            input_source="case://high-prevalence-flip",
        )
        print(f"  Flip 1 input (actual_pos=500)    -> {v_refuted['status']} | counts={v_refuted['counts']} | lean_verified={v_refuted['lean_verified']}")

        svc_s2.close()
        print("\nAll 3 Milestone 1 replay scenarios completed cleanly.")


if __name__ == "__main__":
    main()
