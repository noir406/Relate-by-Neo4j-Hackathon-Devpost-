import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from eval_graph_ablation import load_records, reached_records, run
from review_contract import deepseek_client
from structmem.api import StructMemService
from structmem.packs import load_pack
from structmem.prepayment import extract_facts, review_prepayment
from structmem.store import RelateMemoryStore


DATA = Path(__file__).resolve().parents[1] / "data"


class PrepaymentTraversalTests(unittest.TestCase):
    def test_same_payee_and_refunder_keeps_independent_rollover_question(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        base = "Payment recipient: Equipment Ltd\nDelivery party: Equipment Ltd\nRefund obligor: Equipment Ltd\n"
        self.assertEqual(review_prepayment(service.store, base)["evidence_checks"], [])
        result = review_prepayment(service.store, base + "New customer deposits were used to pay earlier refunds.")
        self.assertEqual(result["assessment"], "retained")
        [check] = result["evidence_checks"]
        self.assertEqual(check["path"][-1], "B38")
        self.assertEqual([row["id"] for row in check["criterion_checks"]], ["prior_payout", "rollover_dependency"])

    def test_candidate_budget_is_applied_after_matching_edges(self):
        doc = load_pack("project-decisions")
        for edge in doc["evolves_to"]:
            if edge["from_id"] == "B37a":
                edge["prob"] = 0.1
        for target in ("B46", "B47", "B58"):
            doc["evolves_to"].append({
                "from_id": "B37a", "to_id": target, "prob": 0.9, "condition_id": f"test_{target}", "trigger": "Example condition.",
            })
        store = RelateMemoryStore()
        self.addCleanup(store.close)
        store.init_from_seed(doc)
        excerpt = "Payment recipient: Holdings Ltd\nDelivery party: Equipment Ltd\nNew customer deposits were used to pay earlier refunds."
        result = review_prepayment(store, excerpt)
        self.assertEqual([row["path"][-1] for row in result["evidence_checks"]], ["B38", "B17b"])

    def test_funding_arrangements_ask_about_the_named_intermediary_without_asserting_refund(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        cases = (
            ("The buyer will provide payment made payable to the artist's agent. Coast Receipts, as follows. "
             "Payments shall be made to Coast Receipts.", "Coast Receipts", "identify_refund_obligor", "B17b"),
            ("Contractor shall deposit into bank accounts designated by the Company all amounts received from customers. "
             "Contractor may retain monies for 18 months following termination.",
             "Contractor", "verify_release_of_retained_funds", "B17b"),
            ("An escrow procedure shall be established with Cedar Bank as escrow agent. "
             "The company shall transmit all funds received from subscribers to the escrow agent.",
             "Cedar Bank", "verify_escrow_refund_conditions", "B46"),
            ('Payments shall be made payable to the order of "Coast Receipts, LLC, as agent for the artist".',
             "Coast Receipts, LLC", "verify_collection_authority", "B17b"),
            ("The Expense Advance shall be deemed held in escrow solely for approved expenses.",
             "this advance", "verify_escrow_refund_conditions", "B46"),
        )
        for text, party, action, target in cases:
            with self.subTest(action=action):
                report = review_prepayment(service.store, text)
                self.assertEqual(report["assessment"], "insufficient")
                self.assertEqual(report["facts"]["refund"]["state"], "missing")
                check = next(row for row in report["evidence_checks"] if action in row.get("actions", ()))
                self.assertEqual(check["path"], ["B37a", "CONFUSABLE_WITH", target])
                self.assertEqual(check["party"], party)
                self.assertIn(party, check["question"])
                self.assertTrue(all(quote in text for quote in check["clue_quotes"]))
        for safe in (
            "The buyer shall wire the advance to the bank account designated by Seller.",
            "The source code shall be held in escrow for release to the licensee.",
        ):
            self.assertEqual(review_prepayment(service.store, safe)["evidence_checks"], [])

    def test_partial_clues_raise_ranked_checks_without_confirming_a_path(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        text = "收款方：集团公司；交付方：供应商公司。台账并列本期新订单收款和历史退款。"
        result = review_prepayment(service.store, text)
        self.assertEqual(result["assessment"], "insufficient")
        checks = result["evidence_checks"]
        self.assertEqual([row["path"][-1] for row in checks], ["B38", "B17b"])
        self.assertEqual(result["questions"][:2], [row["question"] for row in checks])
        self.assertTrue(all(row["clue"] in text and row["confirm_if"] and row["prune_if"] for row in checks))
        self.assertTrue(all(row["status"] == "verify_trigger" and not row["next_checks"]
                            for row in result["evolution_paths"]))

    def test_affiliate_and_blank_security_forms_have_separate_review_checks(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        for text, path in (
            ("Payment is to an account designated by the supplier or its local Affiliate.",
             ["B37a", "CONFUSABLE_WITH", "B17b"]),
            ("Exhibit 13 - FORM OF STANDBY LETTER OF CREDIT with USD XXXX placeholder.",
             ["B37a", "CONFUSABLE_WITH", "B46"]),
        ):
            with self.subTest(text=text):
                result = review_prepayment(service.store, text)
                self.assertEqual(result["assessment"], "insufficient")
                self.assertEqual([row["path"] for row in result["evidence_checks"]], [path])
                self.assertEqual(result["evidence_checks"][0]["status"], "verify_trigger")
                self.assertNotEqual(result["facts"]["backstop"]["state"], "covered")
        self.assertEqual(review_prepayment(service.store, "The affiliate may receive a copy of the notices.")["evidence_checks"], [])
        issued = "The bank issued an advance payment guarantee in favor of the Buyer, payable upon written demand."
        self.assertEqual(review_prepayment(service.store, issued)["evidence_checks"], [])

    def test_official_client_accepts_both_configured_model_names(self):
        for name in ("deepseek-chat", "deepseek-flash"):
            with patch.dict(os.environ, {"LLM_BASE_URL": "https://api.deepseek.com",
                                         "LLM_API_KEY": "testing-token", "FAST_MODEL": name}):
                self.assertEqual(deepseek_client(Path("missing-fixture.env")).fast_model, name)

    def test_bilingual_paragraphs_and_directed_paths(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        for lang, assessment, payee, supplier in (
            ("zh", "backstopped", "瑞达公司", "光桥公司"),
            ("en", "agency", "Harbour Settlement Ltd", "Ridgeway Equipment Ltd"),
        ):
            with self.subTest(language=lang):
                text = (DATA / f"demo_prepayment_{lang}.txt").read_text(encoding="utf-8")
                result = review_prepayment(service.store, text)
                self.assertEqual(result["assessment"], assessment)
                self.assertEqual([result["facts"][k]["value"] for k in ("payment", "delivery", "refund")],
                                 [payee, supplier, supplier])
                self.assertTrue(all(row["quote"] and row["quote"] in text for row in result["facts"].values()))
                self.assertEqual({row["confusable_id"] for row in result["confusable_paths"]}, {"B46", "B17b"})
                self.assertTrue(all(row["separator_question"] for row in result["confusable_paths"]))
                self.assertEqual({row["path"][-1] for row in result["evolution_paths"]}, {"B17b", "B38"})
                self.assertTrue(all(row["evidence_check"] and row["status"] == "verify_trigger" for row in result["evolution_paths"]))
                two_hops = [step["path"] for row in result["evolution_paths"] for step in row["next_checks"]]
                self.assertIn(["B37a", "EVOLVES_TO", "B38", "EVOLVES_TO", "B78"], two_hops)

    def test_model_citation_wins_for_its_field_only(self):
        text = "甲方（买方）：北港公司\n乙方（供货方）：瑞达公司\n收款方：瑞达公司（下称瑞达）\n交付方：乙方；退款义务方：乙方。"
        llm = Mock()
        llm.chat.return_value = (json.dumps({
            "payment": [{"value": "瑞达", "quote": "收款方：瑞达公司（下称瑞达）"}],
            "delivery": [{"value": "第三方", "quote": "交付方：第三方"}],
            "refund": [{"value": "乙方", "quote": "退款义务方：乙方"}],
            "backstop": [],
        }, ensure_ascii=False), 0.1, False)
        facts = extract_facts(text, llm)
        self.assertEqual(facts["payment"]["value"], "瑞达公司")
        self.assertEqual(facts["payment"]["sources"], ["deepseek"])
        self.assertEqual(facts["delivery"]["value"], "瑞达公司")
        self.assertEqual(facts["delivery"]["sources"], ["pattern"])
        self.assertEqual(facts["refund"]["value"], "瑞达公司")
        self.assertEqual(facts["refund"]["sources"], ["deepseek"])

        without_alias = text.replace("（下称瑞达）", "")
        llm.chat.return_value = (llm.chat.return_value[0].replace("（下称瑞达）", ""), 0.1, False)
        payment = extract_facts(without_alias, llm)["payment"]
        self.assertEqual(payment["value"], "瑞达")
        self.assertEqual(payment["sources"], ["deepseek"])

    def test_ablation_uses_shared_budget_and_directed_checks(self):
        service = StructMemService(mechanism_pack="project-decisions", include_synthetic_demo=True)
        self.addCleanup(service.close)
        records = load_records(service.store)
        demo = DATA / "demo_prepayment_en_split.txt"
        safe = DATA / "real_cases" / "en-sec-miltenyi-bellicum.txt"
        key = "condition:nominal_counterparty_controls_nothing"
        report = review_prepayment(service.store, demo.read_text(encoding="utf-8"))
        paths = reached_records(report, records)
        self.assertEqual(paths[key], ["B37a", "B17b"])
        self.assertEqual(paths["condition:rollover_shortfall_forces_exit"], ["B37a", "B38", "B78"])

        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "cases.json"
            manifest.write_text(json.dumps({"cases": [
                {"id": "split", "input": str(demo), "required_checks": [key]},
                {"id": "same-party", "input": str(safe), "forbidden_checks": [key]},
            ]}), encoding="utf-8")
            result = run(service.store, manifest, records)
        self.assertEqual(result["budget"], {"candidates": 5, "questions": 3})
        self.assertEqual([row["assessment"] for row in result["cases"]], ["transferred", "retained"])
        self.assertEqual(sum(result["paired_required_hits"].values()), 1)
        for row in result["cases"]:
            for arm in ("flat", "graph"):
                sample = row[arm]
                self.assertLessEqual(len(sample["retrieved_ids"]), 5)
                self.assertLessEqual(len(sample["questions"]), 3)
                self.assertTrue(all(question["status"] == "verify_trigger"
                                    for question in sample["questions"] if "trigger" in question))
        for arm in ("flat", "graph"):
            self.assertEqual(result["cases"][1][arm]["forbidden_hits"], [])

    def test_ablation_grades_shared_actions_with_the_correct_party(self):
        service = StructMemService(mechanism_pack="project-decisions", include_synthetic_demo=True)
        self.addCleanup(service.close)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "case.txt").write_text('The advance is payable to "Coast Receipts, LLC, as agent for the supplier".', encoding="utf-8")
            manifest = root / "cases.json"
            manifest.write_text(json.dumps({"cases": [{
                "id": "agent", "input": "case.txt",
                "required_actions": {"verify_collection_authority": "Coast Receipts, LLC"},
                "forbidden_actions": {"verify_escrow_refund_conditions": ""},
            }]}), encoding="utf-8")
            report = run(service.store, manifest, load_records(service.store))
        for arm in ("flat", "graph"):
            result = report["cases"][0][arm]
            self.assertEqual(result["required_action_hits"], ["verify_collection_authority"])
            self.assertEqual(result["forbidden_action_hits"], [])
            check = next(row for row in result["questions"] if "verify_collection_authority" in row["actions"])
            self.assertEqual(check["party"], "Coast Receipts, LLC")
            self.assertIn("Coast Receipts, LLC", check["question"])
        self.assertEqual(report["paired_action_hits"], {"graph_more": 0, "flat_more": 0, "equal": 1})
