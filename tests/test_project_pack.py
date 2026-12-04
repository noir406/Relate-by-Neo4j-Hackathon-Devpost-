"""Regression checks for portable packages and evidence-gated relationship traversal."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from demo_project_pack import EXIT_QUOTE, PROPOSAL, REVIEWER_EVIDENCE, STRATA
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
        blocked = dict(REVIEWER_EVIDENCE)
        blocked["current_receipts_pay_old_obligations"] = {
            **blocked["current_receipts_pay_old_obligations"], "status": "refuted",
        }
        self.assertEqual(self.service.search(PROPOSAL, condition_evidence=blocked)["confirmed_evolution_paths"], [])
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
