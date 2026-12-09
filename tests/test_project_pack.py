"""Regression checks for portable packages and evidence-gated relationship traversal."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from demo_project_pack import (
    DEPENDENCY_QUOTE, EXIT_QUOTE, NO_REPLACEMENT_QUOTE, POOLING_QUOTE,
    PROPOSAL, REVIEWER_EVIDENCE, ROLLOVER_QUOTE, STRATA,
)
from structmem.api import StructMemService


class ProjectDecisionPackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.database = self.path / "project.rl"
        self.service = StructMemService(
            str(self.database), mechanism_pack="project-decisions", include_synthetic_demo=True,
        )
        self.addCleanup(self.service.close)

    def test_package_scope_and_route_beyond_refunds(self):
        stats = self.service.store.stats()
        self.assertEqual(stats["mechanisms"], 13)
        self.assertEqual(stats["personal_memories"], 13)
        self.assertEqual(stats["confusable_edges"], 16)
        self.assertEqual(stats["evolves_edges"], 14)
        for query, expected, memory in (
            ("The marketplace collects buyer deposits. Refund liability stays with the supplier.", "B37a", "PD-LEASE"),
            ("The agreement names a shell entity, but a separate operator controls the business and signs decisions.", "B17b", "PD-FRONT"),
            ("We already spent money that cannot be recovered, but want another round to justify it.", "B62", "PD-UPGRADE"),
            ("The vendor's backstop made the reseller take on more leverage.", "B46", "PD-GUARANTEE"),
            ("New orders cover old refunds instead of today's expense.", "B38", "PD-TICKETS"),
            ("The certificate was revoked. The archived workflow files are unchanged.", "B72", "PD-AUTHORITY"),
            ("After the first quote, a similar vendor looked affordable.", "B63", "PD-QUOTE"),
            ("Everyone assumed the acceptance handoff belonged to another team.", "B60", "PD-HANDOFF"),
            ("A bonus per case led teams to fabricate reports and inflate the number of problems.", "B47", "PD-INCENTIVE"),
            ("False alarms used to arrive daily and reviewers muted the queue and ignored the real failure.", "B58", "PD-ALERTS"),
            ("The screening test has high sensitivity and a low false positive rate, but prevalence is far lower.", "B75", "PD-SCREEN"),
            ("In each segment the pilot won but the overall rate showed a loss.", "B76", "PD-EXPERIMENT"),
            ("The expected return is positive, but one cash shortfall forces irreversible shutdown.", "B78", "PD-STUDIO"),
        ):
            with self.subTest(expected=expected):
                result = self.service.search(query)
                self.assertEqual(result["route"]["mechanism_id"], expected)
                self.assertIn(memory, [row["id"] for row in result["recalled_memories"]])
        self.assertIsNone(self.service.search("The shipping label has no space for an apartment number.")["route"]["mechanism_id"])

    def test_conditions_control_direction_and_which_old_cases_are_recalled(self):
        initial = self.service.search(PROPOSAL)
        self.assertEqual(initial["route"]["mechanism_id"], "B37a")
        self.assertTrue(any(row["confusable_id"] == "B46" for row in initial["confusable_comparisons"]))
        self.assertEqual(initial["confirmed_evolution_paths"], [])
        direct = self.service.search(PROPOSAL, condition_evidence=REVIEWER_EVIDENCE)
        paths = direct["confirmed_evolution_paths"]
        self.assertEqual([p["mechanism_ids"] for p in paths], [["B37a", "B38"], ["B37a", "B38", "B78"]])
        self.assertEqual([p["recalled_memories"][0]["id"] for p in paths], ["PD-TICKETS", "PD-STUDIO"])
        self.assertEqual(paths[-1]["steps"][-1]["source_quote"], EXIT_QUOTE)
        self.assertIsNone(paths[-1]["steps"][-1]["prob"])
        replaced = PROPOSAL.replace(EXIT_QUOTE, "Independent financing keeps the line running.")
        shorter = self.service.search(replaced, condition_evidence=REVIEWER_EVIDENCE)
        self.assertEqual([p["mechanism_ids"] for p in shorter["confirmed_evolution_paths"]], [["B37a", "B38"]])
        next_check = shorter["confirmed_evolution_paths"][0]["next_checks"][0]
        self.assertEqual(next_check["condition_id"], "rollover_shortfall_forces_exit")
        self.assertEqual(next_check["trigger_status"], "unverified_check_needed")
        rebuttal = "The ledger shows independently held reserves paid the earlier refunds."
        blocked = dict(REVIEWER_EVIDENCE)
        blocked["current_receipts_pay_old_obligations"] = {
            "criterion_id": "prior_payout", "status": "refuted", "quote": rebuttal,
        }
        report = self.service.search(f"{PROPOSAL} {rebuttal}", condition_evidence=blocked)
        self.assertEqual(report["confirmed_evolution_paths"], [])
        edge = next(row for row in report["conditional_next_steps"] if row["to_id"] == "B38")
        self.assertEqual(edge["trigger_status"], "reviewer_refuted")
        self.assertNotIn(edge["check_question"], report["assembled_context"])
        reverse = self.service.search(PROPOSAL, mechanism_id="B78", condition_evidence=REVIEWER_EVIDENCE)
        self.assertEqual(reverse["confirmed_evolution_paths"], [])

    def test_numeric_verification_is_selected_from_the_package(self):
        b76 = self.service.search("Each stratum had the same direction.", mechanism_id="B76", axiom_inputs={"strata": STRATA})
        self.assertEqual(b76["numerical_verification"]["status"], "HOLDS")
        changed_strata = [dict(STRATA[0], a_success=90), STRATA[1]]
        self.assertEqual(self.service.verify("B76", {"strata": changed_strata})["status"], "REFUTED")
        self.assertEqual(self.service.verify("B76", {})["status"], "CONDITIONAL")
        gamble = {"outcomes": [{"prob": "9/10", "mult": 2}, {"prob": "1/10", "mult": 0}]}
        self.assertEqual(self.service.verify("B78", gamble)["status"], "HOLDS")
        self.assertEqual(self.service.verify("B78", {"outcomes": gamble["outcomes"][:1]})["status"], "INVALID_INPUT")
        self.assertEqual(self.service.verify("B75", {"tp": 3, "fp": 5})["status"], "HOLDS")

    def test_conflict_blocks_only_the_contested_branch(self):
        control = "The treasury team owns the account and the refund company cannot approve payouts."
        rebuttal = "The ledger shows that independent reserves paid old refunds."
        proposal = f"{PROPOSAL} {control} {rebuttal}"
        rollover = {"criterion_id": "prior_payout", "status": "confirmed", "quote": ROLLOVER_QUOTE}
        reserves = {"criterion_id": "prior_payout", "status": "refuted", "quote": rebuttal}
        for observations in ([rollover, reserves, rollover], [reserves, rollover]):
            with self.subTest(order=observations[0]["status"]):
                result = self.service.search(proposal, mechanism_id="B37a", condition_evidence={
                    **REVIEWER_EVIDENCE,
                    "nominal_counterparty_controls_nothing": {"status": "confirmed", "quote": control},
                    "current_receipts_pay_old_obligations": observations,
                })
                self.assertEqual([path["mechanism_ids"] for path in result["confirmed_evolution_paths"]], [["B37a", "B17b"]])
                step = next(edge for edge in result["conditional_next_steps"] if edge["to_id"] == "B38")
                self.assertEqual(step["trigger_status"], "reviewer_conflict")
                self.assertEqual(step["acceptance_verdict"], "conflict_requires_resolution")
                self.assertEqual(step["conflict_quotes"], {"confirmed": [ROLLOVER_QUOTE], "refuted": [rebuttal]})
                self.assertEqual(step["source_quote"], "")
                self.assertEqual(step["evidence_observations"], observations[:2])
                [conflict] = result["evidence_conflicts"]
                self.assertEqual(conflict["mechanism_ids"], ["B37a", "B38"])
                self.assertEqual(conflict["observations"], observations[:2])
                for quote in (ROLLOVER_QUOTE, rebuttal):
                    self.assertIn(quote, result["assembled_context"])
        invalid = self.service.search(proposal, mechanism_id="B37a", condition_evidence={
            "current_receipts_pay_old_obligations": [
                rollover, {"criterion_id": "prior_payout", "status": "refuted", "quote": "No quoted evidence."},
                {"criterion_id": "rollover_dependency", "status": "confirmed", "quote": DEPENDENCY_QUOTE},
            ],
        })
        self.assertEqual(invalid["evidence_conflicts"], [])
        self.assertEqual([path["mechanism_ids"] for path in invalid["confirmed_evolution_paths"]], [["B37a", "B38"]])

    def test_guard_keeps_weak_clues_pending_and_accepts_reviewer_paraphrases(self):
        condition = "current_receipts_pay_old_obligations"
        paraphrase = "Sales proceeds from Series B buyers were wired straight into the escrow deficiency account for Series A cancellations."
        for quote, judgment, verdict in (
            (POOLING_QUOTE, "confirmed", "clue_only_insufficient"),
            (POOLING_QUOTE, "refuted", "clue_only_insufficient"),
            ("Old and new projects share the same pooling ledger.", "confirmed", "clue_only_insufficient"),
            ("新旧项目列在同一归集科目", "confirmed", "clue_only_insufficient"),
            ("New receipts are not used to pay earlier refunds.", "confirmed", "rejected_evidence_mismatch"),
            ("New advances were used to pay prior refunds.", "refuted", "rejected_evidence_mismatch"),
            ("The operator plans to pay earlier refunds with new deposits.", "confirmed", "rejected_evidence_mismatch"),
            ("If financing is approved, new customer receipts will be used to pay prior refunds.", "confirmed", "rejected_evidence_mismatch"),
            ("A blog alleged that new advances were used to pay prior refunds.", "confirmed", "rejected_evidence_mismatch"),
            ("The filing falsely claimed new receipts were not applied to earlier refunds.", "refuted", "rejected_evidence_mismatch"),
            (paraphrase, "confirmed", "accepted_confirmed"),
            (f"{POOLING_QUOTE} {paraphrase}", "confirmed", "accepted_confirmed"),
        ):
            with self.subTest(quote=quote, judgment=judgment):
                report = self.service.search(f"{quote} {DEPENDENCY_QUOTE}", mechanism_id="B37a", condition_evidence={
                    condition: {"observations": [
                        {"criterion_id": "prior_payout", "status": judgment, "quote": quote},
                        {"criterion_id": "rollover_dependency", "status": "confirmed", "quote": DEPENDENCY_QUOTE},
                    ]},
                })
                edge = next(row for row in report["conditional_next_steps"] if row["condition_id"] == condition)
                self.assertEqual(edge["acceptance_verdict"], verdict)
                self.assertTrue(edge["required_artifact"])
                self.assertEqual(bool(report["confirmed_evolution_paths"]), verdict == "accepted_confirmed")

    def test_each_rollover_criterion_needs_its_own_evidence(self):
        condition = "current_receipts_pay_old_obligations"
        original = {"criterion_id": "prior_payout", "status": "confirmed", "quote": ROLLOVER_QUOTE}
        report = self.service.search(PROPOSAL, mechanism_id="B37a", condition_evidence={condition: original})
        step = next(edge for edge in report["conditional_next_steps"] if edge["to_id"] == "B38")
        self.assertEqual([row["status"] for row in step["criterion_checks"]],
                         ["reviewer_confirmed", "unverified_check_needed"])
        self.assertEqual(step["acceptance_verdict"], "criteria_required")
        self.assertEqual(report["confirmed_evolution_paths"], [])

        misassigned = {"criterion_id": "rollover_dependency", "status": "confirmed", "quote": ROLLOVER_QUOTE}
        report = self.service.search(PROPOSAL, mechanism_id="B37a", condition_evidence={
            condition: [original, misassigned],
        })
        step = next(edge for edge in report["conditional_next_steps"] if edge["to_id"] == "B38")
        self.assertEqual(step["acceptance_verdict"], "rejected_evidence_mismatch")
        self.assertEqual(step["criterion_checks"][1]["observations"], [])
        self.assertEqual(report["confirmed_evolution_paths"], [])

    def test_reopening_a_selected_pack_backfills_missing_edge_contracts_once(self):
        condition = "current_receipts_pay_old_obligations"
        self.service.store.db.execute(
            "MATCH ()-[edge:EVOLVES_TO {condition_id:$id}]->() REMOVE edge.contract_json", {"id": condition},
        )
        self.service.close()
        for _ in range(2):
            with self.subTest():
                reopened = StructMemService(str(self.database), mechanism_pack="project-decisions")
                try:
                    edges = reopened.store.evolution_neighbors("B37a")
                    self.assertEqual(len(edges), 2)
                    self.assertTrue(all(edge["evidence_contract"]["required_artifact"] for edge in edges))
                    self.assertEqual(reopened.store.stats()["personal_memories"], 13)
                finally:
                    reopened.close()

    def test_conflicting_second_hop_retains_the_confirmed_prefix(self):
        rebuttal = "The standby facility can maintain production indefinitely."
        result = self.service.search(f"{PROPOSAL} {rebuttal}", condition_evidence={
            **REVIEWER_EVIDENCE,
            "rollover_shortfall_forces_exit": [
                {"criterion_id": "irreversible_deadline", "status": "confirmed", "quote": EXIT_QUOTE},
                {"criterion_id": "no_replacement", "status": "confirmed", "quote": NO_REPLACEMENT_QUOTE},
                {"criterion_id": "no_replacement", "status": "refuted", "quote": rebuttal},
            ],
        })
        [path] = result["confirmed_evolution_paths"]
        self.assertEqual(path["mechanism_ids"], ["B37a", "B38"])
        self.assertEqual(path["next_checks"][0]["trigger_status"], "reviewer_conflict")
        [conflict] = result["evidence_conflicts"]
        self.assertEqual(conflict["mechanism_ids"], ["B37a", "B38", "B78"])
        self.assertEqual([item["quote"] for item in conflict["observations"]], [NO_REPLACEMENT_QUOTE, rebuttal])

    def test_another_pack_is_data_and_does_not_overwrite_this_store(self):
        fixture = self.path / "example_pack.json"
        fixture.write_text(json.dumps({
            "id": "package-test",
            "version": "1",
            "mechanisms": [{
                "id": "X1",
                "name": "Review handoff",
                "summary": "A work item must be accepted by the next owner.",
                "required_evidence": ["Who accepted the ticket?"],
                "route_groups": [["handoff"], ["owner"]],
            }],
        }), encoding="utf-8")
        other = StructMemService(str(self.path / "other.rl"), mechanism_pack=str(fixture))
        self.addCleanup(other.close)
        result = other.search("The owner did not accept the handoff.")
        self.assertEqual(result["route"]["mechanism_id"], "X1")
        self.assertIsNone(result["payment_liability_review"])
        self.assertEqual(other.store.stats()["mechanisms"], 1)
        self.service.close()
        with self.assertRaisesRegex(ValueError, "bound to project-decisions"):
            StructMemService(str(self.database), mechanism_pack=str(fixture))
        reopened = StructMemService(str(self.database))
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.store.stats()["personal_memories"], 13)
        self.assertEqual(reopened.store.pack["id"], "project-decisions")
