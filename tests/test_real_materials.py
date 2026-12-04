import json
import unittest
from pathlib import Path

from structmem.api import StructMemService
from structmem.prepayment import _classify, extract_facts, normalize_text, review_prepayment


DATA = Path(__file__).resolve().parents[1] / "data" / "real_cases"
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
CASES = MANIFEST["cases"]


class RealMaterialTests(unittest.TestCase):
    def setUp(self):
        self.service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(self.service.close)

    def _text(self, case):
        return (Path(__file__).resolve().parents[1] / case["provenance"]["text_file"]).read_text(encoding="utf-8")

    def test_manifest_lists_public_cases_with_page_evidence(self):
        self.assertGreaterEqual(len(CASES), 3)
        for case in CASES:
            self.assertEqual(case["source"], "public")
            self.assertTrue(case["contract_no"])
            provenance = case["provenance"]
            self.assertTrue(provenance.get("document_url") or provenance.get("api_payload_url"))
            self.assertTrue(case["evidence"])
            text = self._text(case)
            for item in case["evidence"]:
                if item["check"] == "text":
                    self.assertIn(item["quote"], text, f"{case['id']} 页 {item['page']} 的引用不在文本层中")

    def test_normalization_maps_pdf_compatibility_radicals(self):
        self.assertEqual(normalize_text("预付款保证⾦"), "预付款保证金")
        self.assertEqual(normalize_text("经使用部⻔确认"), "经使用部门确认")
        self.assertEqual(normalize_text("⻅索即付"), "见索即付")
        # Regular punctuation must stay verbatim.
        self.assertEqual(normalize_text("合同签订后，支付30%；"), "合同签订后，支付30%；")

    def test_real_contracts_review_offline(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                text = self._text(case)
                outcome = review_prepayment(self.service.store, text)
                expected = case["expected"]
                facts = outcome["facts"]
                self.assertEqual(outcome["assessment"], expected["assessment"])
                self.assertEqual(facts["payment"]["value"], expected["payment"])
                self.assertEqual(facts["delivery"]["value"], expected["delivery"])
                self.assertEqual(facts["refund"]["value"], expected["refund"] or "")
                self.assertEqual(facts["backstop"]["state"], expected["backstop_state"])
                self.assertEqual(outcome["match"]["edge"], "REVIEWS_PREPAYMENT")
                self.assertEqual(outcome["match"]["id"], expected["assessment"])
                self.assertTrue(outcome["questions"])
                for row in facts.values():
                    if row["quote"]:
                        self.assertIn(row["quote"], text)

    def test_supporting_judgments_cover_agency_and_transferred_families(self):
        import hashlib

        root = Path(__file__).resolve().parents[1]
        supporting = json.loads((DATA / "supporting.json").read_text(encoding="utf-8"))
        cases = supporting["cases"]
        self.assertGreaterEqual(len(cases), 6)
        self.assertEqual({case["family"] for case in cases}, {"agency", "transferred"})
        verified_quotes = 0
        for case in cases:
            text_path = root / case["text_file"]
            text = text_path.read_text(encoding="utf-8")
            self.assertEqual(len(text), case["text_chars"])
            digest = hashlib.sha256(text_path.read_bytes()).hexdigest()
            self.assertEqual(digest, case["text_sha256"], case["id"])
            for quote in case["clause_quotes"]:
                if quote["in_text"]:
                    self.assertIn(quote["quote"], text, f"{case['id']} 的引文不在文本中")
                    verified_quotes += 1
                else:
                    # A1 is a scan with OCR errors; its quotes are page-image verified.
                    self.assertIn("页面图像", quote.get("verification_note", ""))
        self.assertGreaterEqual(verified_quotes, 17)

    def test_performance_bond_boilerplate_is_not_a_prepayment_backstop(self):
        # The real Gansu contract has generic 13.3 wording about refunding a
        # performance bond while the special terms leave the bond uncollected.
        outcome = review_prepayment(self.service.store, self._text(CASES[0]))
        self.assertEqual(outcome["facts"]["backstop"]["state"], "missing")
        self.assertNotIn("履约保证金", outcome["facts"]["backstop"]["quote"])
        fragment = "13.3 甲方在项目通过验收后按照【政府采购合同专用条款】规定的时间内将履约保证金退还乙方；其中涉及预付款的：（应明确预付款的支付比例和支付条件）。"
        self.assertEqual(extract_facts(fragment)["backstop"]["state"], "missing")

    def test_prepayment_guarantee_backs_the_review_even_without_named_refund_obligor(self):
        facts = {
            "payment": {"state": "stated", "value": "瑞达公司", "quote": ""},
            "delivery": {"state": "stated", "value": "瑞达公司", "quote": ""},
            "refund": {"state": "missing", "value": "", "quote": ""},
            "backstop": {"state": "covered", "value": "预付款保证金", "quote": ""},
        }
        self.assertEqual(_classify(facts), "backstopped")
        facts["backstop"] = {"state": "missing", "value": "", "quote": ""}
        self.assertEqual(_classify(facts), "insufficient")


if __name__ == "__main__":
    unittest.main()
