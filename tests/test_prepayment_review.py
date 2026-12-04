import json
import unittest
from unittest.mock import Mock

from structmem.api import StructMemService
from structmem.prepayment import extract_facts, review_prepayment


class PrepaymentReviewTests(unittest.TestCase):
    def setUp(self):
        self.service = StructMemService(mechanism_pack="project-decisions", include_synthetic_demo=True)
        self.addCleanup(self.service.close)

    def test_contrast_drawn_from_graph_and_seeding_is_idempotent(self):
        text = "收款主体：甲方；交付主体：乙方；退款主体：乙方；担保安排：无。"
        first = review_prepayment(self.service.store, text)
        second = review_prepayment(self.service.store, text.replace("退款主体：乙方", "退款主体：甲方"))
        self.assertEqual(first["match"]["relation"], "supports_split")
        self.assertEqual(second["match"]["relation"], "rebuts_split")
        self.assertIn("retained", [row["id"] for row in first["counterexamples"]])
        self.assertIn("transferred", [row["id"] for row in second["counterexamples"]])
        self.assertTrue(first["past_memories"])
        self.assertEqual(second["past_memories"], [])
        rows = self.service.store._rows("MATCH (c:PrepaymentCase) RETURN count(c) AS total")
        self.assertEqual(rows[0]["total"], 5)

    def test_conflicting_refund_clauses_prompt_for_evidence(self):
        text = "收款方：甲方；交付方：乙方；退款方：乙方；退款义务方：丙方。"
        result = review_prepayment(self.service.store, text)
        self.assertEqual(result["assessment"], "insufficient")
        self.assertEqual(len(result["facts"]["refund"]["conflicting_quotes"]), 2)
        self.assertTrue(any("返还该笔预付款" in row for row in result["questions"]))

    def test_deepseek_quotes_must_exist_and_cannot_reverse_negation(self):
        llm = Mock()
        llm.chat.return_value = (json.dumps({
            "payment": [{"value": "甲方", "quote": "甲方收取预付款"}],
            "delivery": [{"value": "乙方", "quote": "乙方负责交付"}],
            "refund": [{"value": "乙方", "quote": "乙方不承担退款"}],
            "backstop": [{"value": "银行出具预付款保函", "quote": "银行出具预付款保函"}],
        }, ensure_ascii=False), 0.1, False)
        result = review_prepayment(self.service.store, "甲方收取预付款。乙方负责交付，但乙方不承担退款。", llm)
        self.assertEqual(result["facts"]["refund"]["state"], "unclear")
        self.assertEqual(result["facts"]["backstop"]["state"], "missing")
        self.assertEqual(result["assessment"], "insufficient")

    def test_planned_guarantee_is_not_decided_coverage(self):
        facts = extract_facts("预付款担保：供应商计划提供覆盖全额预付款的保函。")
        self.assertEqual(facts["backstop"]["state"], "unclear")

    def test_backstop_status_is_read_from_the_quote_not_the_model_label(self):
        quote = "预付款担保：华通银行已出具覆盖该笔预付款的返还保函"
        llm = Mock()
        llm.chat.return_value = (json.dumps({
            "payment": [], "delivery": [], "refund": [], "backstop": [{"value": "有担保", "quote": quote}],
        }, ensure_ascii=False), 0.1, False)
        fact = extract_facts(quote, llm)["backstop"]
        self.assertEqual(fact["state"], "covered")
        self.assertIn("deepseek", fact["sources"])

    def test_explicit_clause_and_model_only_paraphrase_both_supply_evidence(self):
        quote = "首期资金记进北辰公司往来账"
        llm = Mock()
        llm.chat.return_value = (json.dumps({
            "payment": [{"value": "北辰公司", "quote": quote}], "delivery": [], "refund": [], "backstop": [],
        }, ensure_ascii=False), 0.1, False)
        facts = extract_facts(f"{quote}。交付方：北辰公司；退款方：北辰公司；兜底安排：无。", llm)
        self.assertEqual(facts["payment"]["sources"], ["deepseek"])
        self.assertEqual(facts["refund"]["sources"], ["pattern"])
        self.assertEqual(facts["backstop"]["state"], "none")

    def test_named_party_and_its_contract_alias_are_the_same_entity(self):
        text = "乙方：北辰公司。\n收款方：乙方；交付方：乙方；退款方：北辰公司。"
        result = review_prepayment(self.service.store, text)
        self.assertEqual(result["assessment"], "retained")
        self.assertEqual(result["facts"]["payment"]["value"], "北辰公司")
        self.assertEqual(result["facts"]["payment"]["quote"], "收款方：乙方")
