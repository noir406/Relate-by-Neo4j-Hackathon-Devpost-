# -*- coding: utf-8 -*-
"""Milestone 1 acceptance tests against real embedded Neo4j Relate (.rl) and local Lean 4."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import patch

from structmem.api import StructMemService


class TestMilestone1Acceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user_a_db = os.path.join(self.tmp.name, "user_a.rl")
        self.user_b_db = os.path.join(self.tmp.name, "user_b.rl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_cross_session_persistence_idempotent_duplicate_and_user_isolation(self):
        # 1) Write postmortem in Session 1
        svc1 = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=False)
        payload = {
            "title": "2024 Rental Sub-Lease Shell Default",
            "raw_text": (
                "We prepaid 12 months of rent to a sub-leasing platform; upfront cash swept to the parent "
                "holding group while refund liability stayed in a local shell LLC. Lost 5 months of rent."
            ),
            "source": "postmortem://2024-rental",
            "fact": "Parent swept 12 months upfront rent while refund liability sat in a shell LLC.",
            "trigger_condition": "Upfront payment entity differs from refund liability entity with unchanged scale.",
            "outcome_or_verdict": "Lost 5 months of prepaid rent; require parent guarantee or escrow.",
            "changed_clause": "Require joint-and-several parent refund guarantee or third-party escrow.",
            "mechanism_id": "B37a",
            "domain_tag": "real_estate",
        }
        r_add = svc1.add(payload)
        self.assertEqual(r_add["status"], "stored")
        mem_id = r_add["memory_id"]
        self.assertTrue(mem_id)

        # 2) Duplicate submission returns the EXACT same memory_id
        r_dup = svc1.add(dict(payload, source="postmortem://retry"))
        self.assertEqual(r_dup["status"], "duplicate")
        self.assertEqual(r_dup["memory_id"], mem_id)

        # 3) Missing fields returns needs_info with actionable field list
        r_missing = svc1.add({"title": "Too short", "fact": "bad"})
        self.assertEqual(r_missing["status"], "needs_info")
        self.assertIn("raw_text", [m["field"] for m in r_missing["missing_fields"]])

        # 4) Close completely, reopen in Session 2, and recall original verbatim raw_text cross-industry
        svc1.close()
        svc2 = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=False)
        res = svc2.search(
            "New Proposal: Cross-border electronics distributor keeps terminal margin in offshore parent "
            "while shifting raw-material spikes and delivery refund liability to upstream factories.",
            target_tier="strong",
        )
        self.assertEqual(res["route"]["mechanism_id"], "B37a")
        self.assertEqual(len(res["recalled_memories"]), 1)
        self.assertEqual(res["recalled_memories"][0]["id"], mem_id)
        self.assertEqual(res["recalled_memories"][0]["raw_text"], payload["raw_text"])
        self.assertEqual(res["recalled_memories"][0]["source"], payload["source"])
        self.assertTrue(any("parent refund guarantee" in q for q in res["missing_evidence_questions"]))
        svc2.close()

        # 5) User B's separate .rl database MUST NOT see User A's private memory
        svc_b = StructMemService(db_path=self.user_b_db, user_id="user_b", include_synthetic_demo=False)
        res_b = svc_b.search(
            "Cross-border electronics distributor keeps margin in parent and shifts refund liability to factories."
        )
        self.assertEqual(res_b["recalled_memories"], [])
        svc_b.close()

    def test_directional_confusable_and_triggered_evolves_and_out_of_graph(self):
        svc = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=False)

        # Forward vs reverse CONFUSABLE_WITH read distinct required evidence for each side
        fwd = svc.search("Check B37a", mechanism_id="B37a")
        rev = svc.search("Check B46", mechanism_id="B46")
        fwd_cp = fwd["confusable_comparisons"][0]
        rev_cp = rev["confusable_comparisons"][0]
        self.assertEqual(fwd_cp["confusable_id"], "B46")
        self.assertEqual(rev_cp["confusable_id"], "B37a")
        self.assertNotEqual(fwd_cp["target_mechanism_requires"], rev_cp["target_mechanism_requires"])

        # EVOLVES_TO strictly follows recorded direction and every edge has non-empty trigger
        self.assertGreaterEqual(len(fwd["conditional_next_steps"]), 1)
        for edge in fwd["conditional_next_steps"]:
            self.assertTrue(edge["trigger"].strip())
        # Reverse node B17b has no outgoing EVOLVES_TO to B37a
        b17b = svc.search("Check B17b", mechanism_id="B17b")
        self.assertFalse(any(e["to_id"] == "B37a" for e in b17b["conditional_next_steps"]))

        # Out-of-graph grounded user path saved cleanly as PendingCandidate
        cand = svc.add({
            "raw_text": "Supplier required exclusive software lock-in during pilot before pricing terms were finalized.",
            "source": "review://2026-pilot-lockin",
            "allow_out_of_graph": True,
            "proposed_path": "pilot_lock_in_before_pricing",
        })
        self.assertEqual(cand["status"], "pending_candidate")
        self.assertEqual(svc.store.stats()["pending_candidates"], 1)
        svc.close()

    def test_b75_single_input_flip_cache_provenance_and_real_lean(self):
        svc = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=False, run_lean=True)

        # Missing parameter -> CONDITIONAL
        r_cond = svc.verify("B75", {"total": 10000, "actual_pos": 10}, input_source="src://missing")
        self.assertEqual(r_cond["status"], "CONDITIONAL")
        self.assertEqual(r_cond["missing_slots"], ["sensitivity", "fpr"])
        self.assertFalse(r_cond["lean_verified"])
        self.assertIsNone(r_cond["lean_witness"])

        # Complete inputs: 10 true pos * 1.0 = 10 tp vs 9990 normal * 0.01 = 99.9 fp -> HOLDS
        r_holds = svc.verify(
            "B75",
            {"total": 10000, "actual_pos": 10, "sensitivity": 1.0, "fpr": 0.01},
            input_source="src://audit-1",
        )
        self.assertEqual(r_holds["status"], "HOLDS")
        self.assertFalse(r_holds["cache_hit"])
        self.assertEqual(r_holds["input_source"], "src://audit-1")
        if shutil.which("lean"):
            self.assertTrue(r_holds["lean_verified"])
            self.assertIn("B75_FalsePositivesDominate", r_holds["lean_witness"])
        else:
            self.assertFalse(r_holds["lean_verified"])
            self.assertIsNone(r_holds["lean_witness"])

        # Cache reuse on same version + normalized inputs, preserving NEW input_source
        r_cached = svc.verify(
            "B75",
            {"total": 10000, "actual_pos": 10, "sensitivity": 1.0, "fpr": 0.01},
            input_source="src://audit-2",
        )
        self.assertTrue(r_cached["cache_hit"])
        self.assertEqual(r_cached["input_source"], "src://audit-2")
        self.assertEqual(r_cached["status"], "HOLDS")

        # Flip ONE input (actual_pos: 10 -> 500 -> tp=500 >= fp=95) -> flips to REFUTED
        r_refuted = svc.verify(
            "B75",
            {"total": 10000, "actual_pos": 500, "sensitivity": 1.0, "fpr": 0.01},
            input_source="src://audit-3",
        )
        self.assertEqual(r_refuted["status"], "REFUTED")
        self.assertFalse(r_refuted["cache_hit"])
        if shutil.which("lean"):
            self.assertTrue(r_refuted["lean_verified"])
        svc.close()

    def test_numeric_cache_does_not_block_a_later_audit(self):
        svc = StructMemService(db_path=self.user_a_db, user_id="user_a")
        self.addCleanup(svc.close)
        slots = {"tp": 10, "fp": 20}
        with patch("structmem.verify._run_real_lean_b75", return_value=(True, "checked Lean witness")) as compile_lean:
            self.assertFalse(svc.verify("B75", slots)["lean_verified"])
            compile_lean.assert_not_called()
            svc.run_lean = True
            first_audit = svc.verify("B75", slots, input_source="audit://first")
            self.assertTrue(first_audit["lean_verified"])
            self.assertFalse(first_audit["cache_hit"])
            second_audit = svc.verify("B75", slots, input_source="audit://second")
            self.assertTrue(second_audit["cache_hit"])
            self.assertEqual(second_audit["input_source"], "audit://second")
            compile_lean.assert_called_once()

    def test_missing_refund_role_asks_for_evidence_before_routing(self):
        svc = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=True)
        self.addCleanup(svc.close)
        query = "The marketplace collects buyer deposits. The draft may assign the refund to its supplier."
        with patch("structmem.recall.propose_candidate_mechanisms") as propose:
            result = svc.search(query)
            propose.assert_not_called()
        self.assertIsNone(result["route"]["mechanism_id"])
        self.assertEqual(result["recalled_memories"], [])
        self.assertEqual(result["payment_liability_review"]["status"], "unclear")
        self.assertIn("Which named entity has the refund obligation", result["missing_evidence_questions"][0])

    def test_box_b_raw_text_auto_extraction_and_box_r_l_p_flow(self):
        svc = StructMemService(db_path=self.user_a_db, user_id="user_a", include_synthetic_demo=False)

        # Box B: Submit ONLY raw_text + source (no manual fact/trigger/outcome/clause fields!)
        raw_only = {
            "raw_text": (
                "Postmortem (2024 Lease): We prepaid 12 months of rent to a sub-leasing operator. "
                "Upfront cash was swept to the parent holding company while refund liability stayed in a shell LLC. "
                "We lost 5 months of rent when the LLC defaulted. Afterward we added a mandatory rule: "
                "require parent joint guarantee or third-party escrow whenever collection entity differs from refund entity."
            ),
            "source": "raw://session-auto-extract",
        }
        r_auto = svc.add(raw_only)
        self.assertEqual(r_auto["status"], "stored")
        self.assertEqual(r_auto["stored"]["mechanism_id"], "B37a")
        self.assertEqual(r_auto["stored"]["raw_text"], raw_only["raw_text"])
        self.assertTrue(r_auto["stored"]["changed_clause"])

        # Incomplete raw paragraph missing consequence/rule -> honestly returns needs_info (zero fabrication!)
        r_inc = svc.add({
            "raw_text": "We met a vendor yesterday at the office lobby to chat about schedules.",
            "source": "raw://incomplete",
        })
        self.assertEqual(r_inc["status"], "needs_info")
        self.assertGreaterEqual(len(r_inc["missing_fields"]), 2)

        # Box R + L + P -> F/S: search returns event_facts, candidate_mechanisms, EVOLVES_TO trigger_status, and assembled_context
        proposal = (
            "New Proposal: The parent collects upfront payments. Refund liability stays in a local subsidiary. "
            "The counterparty did not spin up any nominal local subsidiaries to separate upfront collection from refund claims."
        )
        res_fast = svc.search(proposal, target_tier="fast")
        res_strong = svc.search(proposal, target_tier="strong")
        self.assertIn("benefit_holder_cues", res_fast["event_facts"])
        self.assertGreaterEqual(len(res_fast["route"]["candidates"]), 1)
        # Wording overlap, even in a negated sentence, leaves the directed edge conditional.
        b17b_hop = [h for h in res_fast["conditional_next_steps"] if h["to_id"] == "B17b"][0]
        self.assertGreaterEqual(len(b17b_hop["matched_cues"]), 2)
        self.assertEqual(b17b_hop["trigger_status"], "unverified_check_needed")
        self.assertIn("FAST_MODEL_DIRECT_ANCHOR", res_fast["assembled_context"])
        self.assertIn("STRONG_MODEL_EVIDENCE_ONLY", res_strong["assembled_context"])
        svc.close()


if __name__ == "__main__":
    unittest.main()
