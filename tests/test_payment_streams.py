import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from eval_graph_ablation import load_records, run as run_ablation
from structmem.api import StructMemService
from structmem.prepayment import FIELDS, extract_facts, review_prepayment


ROOT = Path(__file__).resolve().parents[1]
ABLATION_DIR = ROOT / "data" / "real_cases" / "ablation"


class PaymentStreamsAndAblationTests(unittest.TestCase):
    def test_structural_multi_stream_non_refundable_carve_out(self):
        """#4 structural fix: refundable goods clause must not swallow a non-refundable upfront fee."""
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        text = (ABLATION_DIR / "real-ablation-04-miltenyi-bellicum-affiliate-payee.full.txt").read_text(encoding="utf-8")
        result = review_prepayment(service.store, text)
        self.assertEqual(result["assessment"], "retained")
        codes = [w["code"] for w in result["structural_warnings"]]
        self.assertIn("multi_stream_non_refundable_carve_out", codes)
        self.assertGreaterEqual(len(result["payment_streams"]), 2)
        for stream in result["payment_streams"]:
            self.assertTrue(all(q in text for q in stream["quotes"]))

    def test_structural_split_refund_executor_and_bearer(self):
        """#3 structural fix: capture two-role refund execution vs. settlement bearing."""
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        text = (ABLATION_DIR / "real-ablation-03-idreamsky-dazzle-platform-agency.full.txt").read_text(encoding="utf-8")
        result = review_prepayment(service.store, text)
        codes = [w["code"] for w in result["structural_warnings"]]
        self.assertIn("split_refund_executor_and_bearer", codes)
        split_stream = next(s for s in result["payment_streams"] if "split_refund_executor_and_bearer" in s["findings"])
        self.assertEqual(split_stream["refund_executor"], "Party A")
        self.assertEqual(split_stream["refund_obligor"], "Party B")
        self.assertTrue(all(q in text for q in split_stream["quotes"]))

    def test_structural_reversed_beneficiary_blank_template_and_separate_deposit(self):
        """#5 structural fix: vendor-beneficiary blank L/C template + separate deposit return."""
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        text = (ABLATION_DIR / "real-ablation-05-azul-atr-blank-lc-negative.full.txt").read_text(encoding="utf-8")
        result = review_prepayment(service.store, text)
        self.assertNotEqual(result["facts"]["backstop"]["state"], "covered")
        codes = [w["code"] for w in result["structural_warnings"]]
        self.assertIn("reversed_security_beneficiary", codes)
        self.assertIn("multi_stream_separate_security_and_deposit", codes)
        sec_stream = next(s for s in result["payment_streams"] if s["stream_kind"] == "security_instrument")
        self.assertEqual(sec_stream["beneficiary_side"], "vendor")
        self.assertTrue(sec_stream["is_template"])
        self.assertTrue(all(q in text for q in sec_stream["quotes"]))

    def test_llm_unhandcuffed_accepts_verbatim_passive_and_causative_refunds_but_rejects_hallucinations(self):
        """#6/#7 architectural fix: LLM handles passive/causative clauses with strict verbatim guard."""
        philips_text = (ABLATION_DIR / "real-ablation-07-profound-philips-safe-retained.full.txt").read_text(encoding="utf-8")
        llm = Mock()
        llm.chat.return_value = (json.dumps({
            "payment": [{"value": "Philips", "quote": "Customer shall make all payments in Euros by check, wire transfer or automated clearing house to the bank account designated by Philips."}],
            "delivery": [{"value": "Philips", "quote": "Philips will manufacture, handle, properly pack, mark and ship the Products"}],
            "refund": [{"value": "Philips", "quote": "returned to Philips in exchange for a full refund of the purchase price for the non-conforming Products paid under this Agreement."}],
            "backstop": [],
            "payment_streams": [],
        }), 0.1, False)
        facts = extract_facts(philips_text, llm)
        self.assertEqual(facts["payment"]["value"], "Philips")
        self.assertEqual(facts["delivery"]["value"], "Philips")
        self.assertEqual(facts["refund"]["value"], "Philips")
        self.assertEqual(facts["refund"]["sources"], ["deepseek"])

        # Hallucinated (non-verbatim) quote is still strictly rejected.
        bad_llm = Mock()
        bad_llm.chat.return_value = (json.dumps({
            "payment": [], "delivery": [],
            "refund": [{"value": "Philips", "quote": "Philips guarantees a full cash refund within 5 days."}],
            "backstop": [],
        }), 0.1, False)
        self.assertEqual(extract_facts(philips_text, bad_llm)["refund"]["state"], "missing")

        # Causative escrow refund ("cause the Escrow Agent to refund") accepted verbatim via LLM.
        el_banco_text = (ABLATION_DIR / "real-ablation-06-el-banco-flag-bank-escrow.full.txt").read_text(encoding="utf-8")
        escrow_llm = Mock()
        escrow_llm.chat.return_value = (json.dumps({
            "payment": [{"value": "Flag Bank", "quote": "The Company and the Agent shall transmit all funds received from subscribers to the Escrow Agent"}],
            "delivery": [],
            "refund": [{"value": "Company", "quote": "the Company shall cause the Escrow Agent (as defined below) to refund to any persons who have subscribed for any of the Shares the full amount it received from them"}],
            "backstop": [],
            "payment_streams": [{
                "label": "Escrow refund flow",
                "stream_kind": "settlement_flow",
                "payment_recipient": "Flag Bank",
                "refund_obligor": "Company",
                "refund_executor": "Escrow Agent",
                "refundable": "conditional",
                "quote": "the Company shall cause the Escrow Agent (as defined below) to refund to any persons who have subscribed for any of the Shares the full amount it received from them",
            }],
        }), 0.1, False)
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)
        res = review_prepayment(service.store, el_banco_text, escrow_llm)
        self.assertEqual(res["facts"]["payment"]["value"], "Flag Bank")
        self.assertEqual(res["facts"]["refund"]["value"], "Company")
        self.assertIn("split_refund_executor_and_bearer", [w["code"] for w in res["structural_warnings"]])

    def test_three_arm_ablation_on_committed_sec_manifest(self):
        service = StructMemService(mechanism_pack="project-decisions", include_synthetic_demo=True)
        self.addCleanup(service.close)
        report = run_ablation(service.store, ABLATION_DIR / "cases.json", load_records(service.store))
        self.assertEqual(set(report["summary"].keys()), {"pure_flat", "flat", "graph"})
        self.assertGreater(
            report["summary"]["graph"]["required_actions_hit_at_3"],
            report["summary"]["pure_flat"]["required_actions_hit_at_3"],
        )
        self.assertGreater(
            report["summary"]["graph"]["required_hits_at_3"],
            report["summary"]["pure_flat"]["required_hits_at_3"],
        )
        self.assertEqual(
            report["summary"]["graph"]["negative_cases_without_forbidden_checks"],
            report["summary"]["graph"]["negative_cases_total"],
        )
        self.assertEqual(
            report["summary"]["graph"]["negative_action_cases_clean"],
            report["summary"]["graph"]["negative_action_cases_total"],
        )
        self.assertLessEqual(
            report["summary"]["graph"]["trigger_checks_total"],
            report["summary"]["flat"]["trigger_checks_total"],
        )

    def test_relate_payment_stream_subgraph_persists_across_reopen_and_isolates_users(self):
        miltenyi_text = (ABLATION_DIR / "real-ablation-04-miltenyi-bellicum-affiliate-payee.full.txt").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            db_path = str(Path(folder) / "streams.rl")
            svc_a = StructMemService(db_path, user_id="user_a", mechanism_pack="project-decisions")
            try:
                res = review_prepayment(svc_a.store, miltenyi_text)
                review_id = res["stream_graph"]["review_id"]
                self.assertEqual(res["stream_graph"]["stream_count"], 2)
                relations = {link["relation"] for link in res["stream_graph"]["mechanism_links"]}
                self.assertEqual(relations, {"rebuts_split", "non_refundable_exposure"})
                # Re-running the same contract must be idempotent (no duplicate PaymentStream nodes).
                review_prepayment(svc_a.store, miltenyi_text)
                count_rows = svc_a.store._rows(
                    "MATCH (s:PaymentStream {review_id: $rid, user_id: $uid}) RETURN count(s) AS c",
                    {"rid": review_id, "uid": "user_a"},
                )
                self.assertEqual(count_rows[0]["c"], 2)
            finally:
                svc_a.close()

            # Reopen on disk as same user -> subgraph persists via Cypher.
            svc_a2 = StructMemService(db_path, user_id="user_a", mechanism_pack="project-decisions")
            try:
                reloaded = svc_a2.store.query_contract_stream_graph(review_id)
                self.assertEqual(reloaded["stream_count"], 2)
                self.assertEqual({n["kind"] for n in reloaded["nodes"]}, {"ContractReview", "PaymentStream", "Mechanism"})
                self.assertTrue(len(reloaded["neighbor_edges"]) >= 2)
            finally:
                svc_a2.close()

            # Reopen on disk as another user -> strictly isolated.
            svc_b = StructMemService(db_path, user_id="user_b", mechanism_pack="project-decisions")
            try:
                isolated = svc_b.store.query_contract_stream_graph(review_id)
                self.assertEqual(isolated["stream_count"], 0)
                self.assertEqual(isolated["nodes"], [])
            finally:
                svc_b.close()

    def test_relate_subgraph_routes_distinct_streams_to_distinct_mechanisms(self):
        service = StructMemService(mechanism_pack="project-decisions")
        self.addCleanup(service.close)

        azul_text = (ABLATION_DIR / "real-ablation-05-azul-atr-blank-lc-negative.full.txt").read_text(encoding="utf-8")
        azul = review_prepayment(service.store, azul_text)
        azul_links = {(l["relation"], l["mechanism_id"]) for l in azul["stream_graph"]["mechanism_links"]}
        self.assertIn(("reversed_security_beneficiary", "B46"), azul_links)
        self.assertIn(("conditional_deposit_return", "B37a"), azul_links)

        idreamsky_text = (ABLATION_DIR / "real-ablation-03-idreamsky-dazzle-platform-agency.full.txt").read_text(encoding="utf-8")
        idreamsky = review_prepayment(service.store, idreamsky_text)
        idreamsky_links = {(l["relation"], l["mechanism_id"]) for l in idreamsky["stream_graph"]["mechanism_links"]}
        self.assertIn(("split_refund_chain", "B17b"), idreamsky_links)
        self.assertIn(("needs_evidence", "B37a"), idreamsky_links)


if __name__ == "__main__":
    unittest.main()
