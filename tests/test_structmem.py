# -*- coding: utf-8 -*-
"""End-to-end integration tests running against real Neo4j Relate (.rl) Cypher 25."""
import os
import tempfile
import unittest

from structmem.engine import StructMemEngine


class TestStructMemOnRelate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_structmem.rl")
        self.engine = StructMemEngine(db_path=self.db_path)

    def tearDown(self):
        self.engine.close()
        self.tmp.cleanup()

    def test_seed_counts_and_persistence(self):
        st = self.engine.store.stats()
        self.assertEqual(st["bridges"], 103)
        self.assertEqual(st["evolves_edges"], 392)
        self.assertEqual(st["confusable_edges"], 16)  # 8 bidirectional sibling pairs
        self.assertEqual(st["axioms"], 4)
        self.assertEqual(st["personal_memories"], 3)

        # Re-open the persisted .rl file and verify durability
        self.engine.close()
        reopened = StructMemEngine(db_path=self.db_path)
        self.engine = reopened
        self.assertEqual(reopened.store.stats()["bridges"], 103)
        self.assertEqual(reopened.store.stats()["personal_memories"], 3)

    def test_cross_domain_recall_and_confusable_guard(self):
        query = (
            "Turn 1: Bailouts create moral hazard.\n"
            "Turn 3: A distributor keeps volume unchanged, sweeps margin into parent company, "
            "and pushes delivery and refund liability to small upstream factories."
        )
        res = self.engine.search(query, target_tier="strong")
        self.assertEqual(res["route"]["bridge_id"], "B37a")
        self.assertTrue(any(m["id"] == "PM-001" for m in res["personal_memories"]))
        self.assertTrue(any(d["decoy_id"] == "B46" for d in res["confusable_decoys"]))
        self.assertGreaterEqual(len(res["next_hops"]), 1)

    def test_admission_control_rejects_slogan_and_duplicate_and_accepts_valid(self):
        # 1) Reject slogan-only
        r1 = self.engine.add({
            "bridge_id": "B37a",
            "title": "Bad",
            "fact": "与『风险共担』构成对照。",
            "trigger_delta": "too short",
            "outcome": "bad",
            "verdict": "no",
        })
        self.assertEqual(r1["status"], "rejected")
        self.assertGreaterEqual(len(r1["admission"]["reasons"]), 3)

        # 2) Reject duplicate of PM-001
        r2 = self.engine.add({
            "bridge_id": "B37a",
            "title": "2024 Long-Term Rental Prepayment Collapse Postmortem",
            "fact": "Signed an annual lease with a sub-leasing platform that swept upfront annual rent into a parent holding company while leaving refund liability in a subsidiary.",
            "trigger_delta": "Check whether parent sweeps cashflow while isolating refund liability in a shell LLC.",
            "outcome": "Lost 5 months of prepaid rent.",
            "verdict": "HARD_REJECT: Never prepay without parent guarantee.",
        })
        self.assertEqual(r2["status"], "rejected")
        self.assertEqual(r2["admission"]["duplicate_of"], "PM-001")

        # 3) Accept concrete new cross-domain memory
        r3 = self.engine.add({
            "bridge_id": "B37a",
            "title": "2025 SaaS Channel Reseller Chargeback Trap",
            "fact": "Channel partner collected annual upfront customer fees into its holding entity while assigning 100% SLA breach refunds to our delivery subsidiary.",
            "trigger_delta": "Check whether revenue collection and refund liability sit in separate legal entities.",
            "outcome": "Absorbed $18k in unilateral refund clawbacks.",
            "verdict": "CONTRACT_RULE: Keep revenue split and refund liability in the same legal entity.",
            "domain_tag": "saas_b2b",
        })
        self.assertEqual(r3["status"], "accepted")
        self.assertEqual(self.engine.store.stats()["personal_memories"], 4)

    def test_proof_carrying_cache_axioms(self):
        # B78 invalid probability conservation -> REFUTED
        bad = self.engine.search("tail risk", bridge_id="B78", axiom_slots={"outcomes": [{"prob": 0.8, "payoff": 10}, {"prob": 0.3, "payoff": -50}]})
        self.assertEqual(bad["proof_cache"][0]["status"], "REFUTED")

        # B78 negative EV tail -> HOLDS
        holds = self.engine.search("tail risk", bridge_id="B78", axiom_slots={"outcomes": [{"prob": 0.95, "payoff": 10}, {"prob": 0.05, "payoff": -300}]})
        self.assertEqual(holds["proof_cache"][0]["status"], "HOLDS")

        # B75 mean up, median down -> HOLDS
        b75 = self.engine.search("scissors", bridge_id="B75", axiom_slots={"mean_before": 100, "mean_after": 120, "median_before": 90, "median_after": 78})
        self.assertEqual(b75["proof_cache"][0]["status"], "HOLDS")

        # B71 soft prose -> always CONDITIONAL checklist (never hallucinates HOLDS)
        b71 = self.engine.search("synthetic collapse", bridge_id="B71")
        self.assertEqual(b71["proof_cache"][0]["status"], "CONDITIONAL")
        self.assertEqual(len(b71["proof_cache"][0]["checklist"]), 3)


if __name__ == "__main__":
    unittest.main()
