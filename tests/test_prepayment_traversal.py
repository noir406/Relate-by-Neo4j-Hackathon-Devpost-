import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from review_contract import deepseek_client
from structmem.api import StructMemService
from structmem.prepayment import extract_facts, review_prepayment


DATA = Path(__file__).resolve().parents[1] / "data"


class PrepaymentTraversalTests(unittest.TestCase):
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
