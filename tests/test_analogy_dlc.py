# -*- coding: utf-8 -*-
"""End-to-end tests for the pluggable Analogy & Smokescreen DLC pack on Neo4j Relate."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from structmem.api import StructMemService
from structmem.packs import load_pack, validate_pack
from structmem.vectors import GraphTfIdfEmbedder, tokenize_stems


class TestAnalogyDLC(unittest.TestCase):
    def test_tfidf_keeps_overlapping_chinese_bigrams(self) -> None:
        self.assertEqual(tokenize_stems("退款权限, The refund."), ["退款", "款权", "权限", "refund"])
        embedder = GraphTfIdfEmbedder().fit(["退款权限", "设备交付"])
        query = embedder.embed("权限")
        self.assertGreater(sum(x * y for x, y in zip(query, embedder.embed("退款权限"))), 0)
        self.assertEqual(sum(x * y for x, y in zip(query, embedder.embed("设备交付"))), 0)

    def test_pack_schema_and_core_to_d7_reachability(self) -> None:
        doc = load_pack("analogy-smokescreen")
        validate_pack(doc)
        self.assertEqual(doc["id"], "analogy-smokescreen")
        self.assertGreaterEqual(len(doc["mechanisms"]), 20)
        self.assertGreaterEqual(len(doc["confusable_pairs"]), 16)
        self.assertGreaterEqual(len(doc["evolves_to"]), 20)

        # Ensure zero empty triggers and zero banned/sensitive card IDs
        self.assertTrue(all(str(e.get("trigger") or "").strip() for e in doc["evolves_to"]))
        mem_ids = {m["id"] for m in doc["synthetic_demo_memories"]}
        self.assertNotIn("ST-AD5", mem_ids)

        # Verify D7 is no longer a one-way island (Core -> D7 incoming edges exist)
        d7_ids = {"B71", "B72", "B74", "B75", "B76", "B78"}
        core_to_d7 = [e for e in doc["evolves_to"] if e["from_id"] not in d7_ids and e["to_id"] in d7_ids]
        self.assertGreaterEqual(len(core_to_d7), 3)

    def test_pluggable_rl_swap_and_isolation_guard(self) -> None:
        with tempfile.TemporaryDirectory(prefix="structmem_dlc_test_") as td:
            pub_path = str(Path(td) / "public.rl")
            dlc_path = str(Path(td) / "analogy.rl")

            pub = StructMemService(db_path=pub_path, mechanism_pack="public-seed", include_synthetic_demo=True, run_lean=False)
            dlc = StructMemService(db_path=dlc_path, mechanism_pack="analogy-smokescreen", include_synthetic_demo=True, run_lean=False)
            try:
                self.assertEqual(pub.store.get_pack_info()["id"], "public-demo")
                self.assertEqual(dlc.store.get_pack_info()["id"], "analogy-smokescreen")
                self.assertEqual(dlc.store.stats()["mechanisms"], 22)
                self.assertEqual(dlc.store.stats()["confusable_edges"], 18)
                self.assertGreaterEqual(dlc.store.stats()["personal_memories"], 16)
            finally:
                pub.close()
                dlc.close()

            # Reopen with same pack succeeds; wrong pack raises ValueError
            reopened = StructMemService(db_path=dlc_path, mechanism_pack="analogy-smokescreen", run_lean=False)
            try:
                self.assertEqual(reopened.store.get_pack_info()["id"], "analogy-smokescreen")
            finally:
                reopened.close()

            with self.assertRaises(ValueError):
                StructMemService(db_path=dlc_path, mechanism_pack="public-seed", run_lean=False)

    def test_smokescreen_disambiguation_and_next_hop_routing(self) -> None:
        svc = StructMemService(mechanism_pack="analogy-smokescreen", include_synthetic_demo=True, run_lean=False)
        self.addCleanup(svc.close)

        # S8-style B72 vs B22
        r_b72 = svc.search(
            "Local signing certificates remained intact, yet upstream root certificate was revoked from the trust store."
        )
        self.assertEqual(r_b72["route"]["mechanism_id"], "B72")
        self.assertIn("EX-02", [m["id"] for m in r_b72["recalled_memories"]])
        self.assertIn("B22", [c["confusable_id"] for c in r_b72["confusable_comparisons"]])

        # S6-style B66 vs B67
        r_b66 = svc.search("Being defensive and denying the charge is treated as proof of guilt—an unfalsifiable Kafka trap.")
        self.assertEqual(r_b66["route"]["mechanism_id"], "B66")
        self.assertIn("GD5-05", [m["id"] for m in r_b66["recalled_memories"]])
        self.assertIn("B67", [c["confusable_id"] for c in r_b66["confusable_comparisons"]])

        # Policy chain B47 -> B48
        r_b47 = svc.search("Paying a bounty per bug ticket led teams to split tickets like the Hanoi rat tail cobra effect.")
        self.assertEqual(r_b47["route"]["mechanism_id"], "B47")
        self.assertIn("GD2-04", [m["id"] for m in r_b47["recalled_memories"]])
        self.assertIn("B48", [h["to_id"] for h in r_b47["conditional_next_steps"]])

        # Core -> D7 bridge B22 -> B71
        r_b22 = svc.search("Mass-produced clone articles flooded the channel and caused severe crowding out and saturation.")
        self.assertEqual(r_b22["route"]["mechanism_id"], "B22")
        self.assertIn("B71", [h["to_id"] for h in r_b22["conditional_next_steps"]])

    def test_b75_b76_b78_verifiers_and_conservation_guard(self) -> None:
        svc = StructMemService(mechanism_pack="analogy-smokescreen", include_synthetic_demo=True, run_lean=False)
        self.addCleanup(svc.close)

        # B75 Harvard Medical Test (HOLDS)
        v75 = svc.verify("B75", {"total": 1000, "actual_pos": 1, "sensitivity": 1.0, "fpr": 0.05}, "test://b75")
        self.assertEqual(v75["status"], "HOLDS")

        # B76 UC Berkeley 1973 Dept A vs Dept F Simpson's Reversal (HOLDS vs REFUTED)
        # Women: Dept A 89/108 (82.4%) > Men 512/825 (62.1%); Dept F 24/341 (7.0%) > Men 22/373 (5.9%);
        # Pooled: Women 113/449 (25.2%) < Men 534/1198 (44.6%)!
        v76_holds = svc.verify(
            "B76",
            {"a1": 89, "na1": 108, "a2": 24, "na2": 341, "b1": 512, "nb1": 825, "b2": 22, "nb2": 373},
            "test://b76-holds",
        )
        self.assertEqual(v76_holds["status"], "HOLDS")
        v76_refuted = svc.verify(
            "B76",
            {"a1": 80, "na1": 100, "a2": 70, "na2": 100, "b1": 50, "nb1": 100, "b2": 40, "nb2": 100},
            "test://b76-refuted",
        )
        self.assertEqual(v76_refuted["status"], "REFUTED")

        # B78 LTCM absorbing zero (HOLDS) + probability conservation guard (INVALID_INPUT) + non-decay (REFUTED)
        v78_holds = svc.verify(
            "B78",
            {"outcomes": [{"prob": "0.95", "mult": "1.1"}, {"prob": "0.05", "mult": "0"}]},
            "test://b78-holds",
        )
        self.assertEqual(v78_holds["status"], "HOLDS")
        v78_guard = svc.verify(
            "B78",
            {"outcomes": [{"prob": "0.95", "mult": "1.1"}]},
            "test://b78-missing-tail",
        )
        self.assertEqual(v78_guard["status"], "INVALID_INPUT")
        v78_refuted = svc.verify(
            "B78",
            {"outcomes": [{"prob": "0.5", "mult": "1.5"}, {"prob": "0.5", "mult": "0.9"}]},
            "test://b78-refuted",
        )
        self.assertEqual(v78_refuted["status"], "REFUTED")

    def test_offline_b75_auto_extraction_and_stemmed_trigger_check(self) -> None:
        svc = StructMemService(mechanism_pack="analogy-smokescreen", include_synthetic_demo=True, run_lean=False)
        self.addCleanup(svc.close)

        # Plain English B75 prose WITHOUT manual axiom_inputs -> auto-extracts & verifies HOLDS
        r_b75 = svc.search(
            "Our fraud screening test has 99% sensitivity and 5% false positive rate, "
            "while the true base rate of fraud is 1 in 1,000, so almost every flagged alert is a false alarm."
        )
        self.assertEqual(r_b75["route"]["mechanism_id"], "B75")
        ver = r_b75["numerical_verification"]
        self.assertIsNotNone(ver)
        self.assertEqual(ver["status"], "HOLDS")
        self.assertTrue(ver["input_source"].endswith("#offline_b75_extract"))
        self.assertAlmostEqual(ver["counts"]["tp"], 0.99, places=2)
        self.assertAlmostEqual(ver["counts"]["fp"], 49.95, places=2)

        # Partial numbers must NOT fabricate missing slots -> CONDITIONAL
        r_partial = svc.search("Our fraud screening test has 99% sensitivity and low base rate, producing many false alarms.")
        self.assertEqual(r_partial["route"]["mechanism_id"], "B75")
        self.assertEqual(r_partial["numerical_verification"]["status"], "CONDITIONAL")

        # Confirmed EVOLVES_TO hop via quoted condition_evidence returns destination path
        quote = "Upstream licensing authority withdrew root certificates."
        r_b72 = svc.search(
            f"{quote} Local copies remained intact but stopped working.",
            condition_evidence={
                "revoked_authority_exposes_nominal_shell": {
                    "status": "confirmed",
                    "quote": quote,
                }
            },
        )
        self.assertEqual(r_b72["route"]["mechanism_id"], "B72")
        self.assertTrue(any(h["trigger_status"] == "reviewer_confirmed" for h in r_b72["conditional_next_steps"]))
        self.assertTrue(any("B17b" in p["mechanism_ids"] for p in r_b72["confirmed_evolution_paths"]))

    def test_b75_does_not_replace_invalid_counts_with_another_rate(self) -> None:
        svc = StructMemService(mechanism_pack="analogy-smokescreen")
        self.addCleanup(svc.close)
        for query in (
            "1 in 0 base rate 99% sensitivity 5% false positive rate",
            "3 out of 2 base rate 99% sensitivity 5% false positive rate",
            "-1 in 100 base rate, 99% sensitivity, 5% false positive rate",
            "1 in 0 base rate",
            "Total -1, base rate 1%, sensitivity 99%, FPR 5%",
            "Total 100, actual pos -1, base rate 1%, sensitivity 99%, FPR 5%",
        ):
            with self.subTest(query=query):
                result = svc.search(query, mechanism_id="B75")["numerical_verification"]
                self.assertEqual(result["status"], "INVALID_INPUT")
                self.assertTrue(result["input_source"].endswith("#offline_b75_extract"))
                self.assertFalse(result["cache_hit"])
        result = svc.search("Population 150, base rate 1%, sensitivity 99%, FPR 5%", mechanism_id="B75")
        self.assertEqual(result["numerical_verification"]["status"], "CONDITIONAL")
        self.assertEqual(result["numerical_verification"]["missing_slots"], ["actual_pos"])
        for slots in (
            {"tp": 1.9, "fp": 2},
            {"tp": True, "fp": 2},
            {"total": 100, "actual_pos": 1.9, "sensitivity": "0.99", "fpr": "0.05"},
        ):
            with self.subTest(slots=slots):
                self.assertEqual(svc.verify("B75", slots)["status"], "INVALID_INPUT")
        self.assertEqual(svc.verify("B75", {"tp": "1", "fp": "2"})["status"], "HOLDS")

    def test_b75_preserves_valid_formatted_counts_and_labelled_fractions(self) -> None:
        svc = StructMemService(mechanism_pack="analogy-smokescreen")
        self.addCleanup(svc.close)
        for query, tp, fp in (
            ("TP: 1,000, FP: 2,000", 1000, 2000),
            ("TP: 9.0, FP: 15.0", 9, 15),
            ("Base rate 1%, 99/100 sensitivity, FPR 5%.", 0.99, 4.95),
            ("Base rate is 1%, sensitivity 99/100 (99% sensitivity), FPR 5%.", 0.99, 4.95),
            ("Base rate 1 in 100, sensitivity 99 / 100, FPR 5 / 100.", 0.99, 4.95),
            ("Base rate 1/100 sensitivity 99%, FPR 5%.", 0.99, 4.95),
        ):
            with self.subTest(query=query):
                result = svc.search(query, mechanism_id="B75")["numerical_verification"]
                self.assertEqual(result["status"], "HOLDS")
                self.assertAlmostEqual(result["counts"]["tp"], tp)
                self.assertAlmostEqual(result["counts"]["fp"], fp)
        result = svc.search("TP: 9.5, FP: 15", mechanism_id="B75")["numerical_verification"]
        self.assertEqual(result["status"], "INVALID_INPUT")

        # Out-of-graph abstention stays strictly clean
        r_out = svc.search("How do I center a div vertically and horizontally inside a flexbox container in CSS?")
        self.assertIsNone(r_out["route"]["mechanism_id"])

    def test_cypher25_relate_vector_persistence_and_hybrid_search(self) -> None:
        with tempfile.TemporaryDirectory(prefix="structmem_vec_test_") as td:
            db_path = str(Path(td) / "vec_dlc.rl")
            emb = GraphTfIdfEmbedder(max_dim=512)
            svc = StructMemService(
                db_path=db_path,
                mechanism_pack="analogy-smokescreen",
                include_synthetic_demo=True,
                embedder=emb,
                run_lean=False,
            )
            try:
                hits = svc.store.hybrid_vector_graph_search(
                    "Ubisoft shut down central auth servers so intact paid game discs became unplayable coasters",
                    embedder=emb,
                    top_k=3,
                )
                self.assertTrue(hits)
                self.assertEqual(hits[0]["mechanism_id"], "B72")
                self.assertIn("B22", hits[0]["confusable_ids"])
                self.assertTrue(hits[0]["evolves_to_ids"])
            finally:
                svc.close()

            # Reopen .rl and verify persisted relate.Vector + vocab work without re-indexing
            reopened = StructMemService(
                db_path=db_path,
                mechanism_pack="analogy-smokescreen",
                run_lean=False,
            )
            try:
                rows = reopened.store._rows("MATCH (m:Mechanism) WHERE m.emb IS NOT NULL RETURN count(m) AS c")
                self.assertEqual(int(rows[0]["c"]), 22)
                hits2 = reopened.store.hybrid_vector_graph_search(
                    "Kafka trap where denying guilt is treated as proof of guilt",
                    top_k=2,
                )
                self.assertEqual(hits2[0]["mechanism_id"], "B66")
                self.assertIn("B67", hits2[0]["confusable_ids"])
            finally:
                reopened.close()


if __name__ == "__main__":
    unittest.main()
