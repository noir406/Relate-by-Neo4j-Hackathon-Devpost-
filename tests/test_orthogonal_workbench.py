# -*- coding: utf-8 -*-
"""Tests for cross-contract entity cycles, per-stream scoped pruning, orthogonal .rl workbench, and HTTP API."""
from __future__ import annotations

from contextlib import closing
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

import relate

from server import make_handler
from structmem.api import StructMemService
from structmem.entity_graph import analyze_entity_topology, ingest_contract_entities
from structmem.evolution import CONFIRMED, PENDING, REFUTED, REVIEWER_CONFLICT, check_edges, detect_mechanism_cycles
from structmem.orthogonal import StateFlowWorkbench
from structmem.prepayment import review_prepayment
from structmem.streams import extract_payment_streams


class _Wire:
    def __init__(self, request: bytes):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *_):
        return self.request

    def sendall(self, data: bytes):
        self.response.extend(data)


class EntityCycleAndMechanismLoopTests(unittest.TestCase):
    def test_cross_contract_cycle_vs_single_doc_baseline_and_counterfactual(self):
        doc1 = (
            "Buyer: Apex Industrial Holdings Ltd\n"
            "Supplier: Prime Fabrication Co\n"
            "Apex Industrial Holdings Ltd shall pay an advance payment of $2,000,000 to Prime Fabrication Co."
        )
        doc2 = (
            "Contractor: Prime Fabrication Co\n"
            "Subcontractor: Field Ops Shell LLC\n"
            "Prime Fabrication Co subcontracts all installation obligations to Field Ops Shell LLC."
        )
        doc3_loop = (
            "Field Ops Shell LLC sweeps all cash receipts daily to Apex Industrial Holdings Ltd."
        )
        doc3_safe = (
            "Field Ops Shell LLC holds all cash receipts in an independent ring-fenced escrow account."
        )

        # Single-document baseline: each doc alone yields 0 cycles
        for idx, doc in enumerate((doc1, doc2, doc3_loop), 1):
            svc = StructMemService(":memory:", mechanism_pack="project-decisions")
            try:
                ingest_contract_entities(svc.store, f"single-{idx}", doc)
                topo = analyze_entity_topology(svc.store)
                self.assertEqual(topo["cycles"], [], f"Single doc {idx} must not fabricate a cycle")
            finally:
                svc.close()

        # Connected 3-doc graph inside one Relate .rl file detects the cross-document cycle
        with tempfile.TemporaryDirectory() as tmp:
            rl_path = os.path.join(tmp, "cross.rl")
            svc = StructMemService(rl_path, user_id="auditor-1", mechanism_pack="project-decisions")
            try:
                ingest_contract_entities(svc.store, "doc1-supply", doc1)
                ingest_contract_entities(svc.store, "doc2-sub", doc2)
                ingest_contract_entities(svc.store, "doc3-sweep", doc3_loop)
                # Idempotent re-ingest must not duplicate edges or cycles
                ingest_contract_entities(svc.store, "doc3-sweep", doc3_loop)
                topo = analyze_entity_topology(svc.store)
                self.assertEqual(len(topo["cycles"]), 1)
                cyc = topo["cycles"][0]
                self.assertTrue(cyc["cross_document"])
                self.assertEqual(cyc["hops"], 3)
                self.assertEqual(cyc["kind"], "circular_outsourcing_cash_loop")
                self.assertEqual(len(cyc["steps"]), 3)
                self.assertTrue(all(step["quote"] for step in cyc["steps"]))
            finally:
                svc.close()

            # Reopen .rl from disk: persistence & user_id isolation
            svc_reopen = StructMemService(rl_path, user_id="auditor-1", mechanism_pack=None)
            try:
                self.assertEqual(len(analyze_entity_topology(svc_reopen.store)["cycles"]), 1)
            finally:
                svc_reopen.close()
            svc_other = StructMemService(rl_path, user_id="auditor-2", mechanism_pack=None)
            try:
                self.assertEqual(analyze_entity_topology(svc_other.store)["cycles"], [])
            finally:
                svc_other.close()

        # Counterfactual: replacing Doc 3 cash sweep with ring-fenced escrow drops cycles 1 -> 0
        svc_cf = StructMemService(":memory:", mechanism_pack="project-decisions")
        try:
            ingest_contract_entities(svc_cf.store, "doc1-supply", doc1)
            ingest_contract_entities(svc_cf.store, "doc2-sub", doc2)
            ingest_contract_entities(svc_cf.store, "doc3-safe", doc3_safe)
            self.assertEqual(analyze_entity_topology(svc_cf.store)["cycles"], [])
        finally:
            svc_cf.close()

    def test_back_and_forth_subcontracting_loop_en_and_zh(self):
        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        text = (
            "Alpha Systems Ltd subcontracts firmware delivery to Beta Works LLC.\n"
            "Beta Works LLC subcontracts firmware delivery to Gamma Lab Inc.\n"
            "Gamma Lab Inc subcontracts firmware delivery to Alpha Systems Ltd."
        )
        ingest_contract_entities(svc.store, "sub-loop-en", text)
        topo = analyze_entity_topology(svc.store)
        self.assertEqual(len(topo["cycles"]), 1)
        self.assertEqual(topo["cycles"][0]["kind"], "circular_subcontract_loop")
        self.assertEqual(topo["cycles"][0]["hops"], 3)

        svc_zh = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc_zh.close)
        zh = (
            "华东建设有限公司将机电工程转包给中科机电有限公司。\n"
            "中科机电有限公司将机电工程分包给兴达劳务有限公司。\n"
            "兴达劳务有限公司将机电工程转包给华东建设有限公司。"
        )
        ingest_contract_entities(svc_zh.store, "sub-loop-zh", zh)
        topo_zh = analyze_entity_topology(svc_zh.store)
        self.assertEqual(len(topo_zh["cycles"]), 1)
        self.assertEqual(topo_zh["cycles"][0]["kind"], "circular_subcontract_loop")

    def test_mechanism_feedback_cycle_detection(self):
        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        # Close a 2-hop mechanism feedback cycle B37a -> B17b -> B37a in test store
        svc.store._rows(
            "MATCH (a:Mechanism {id:'B17b'}), (b:Mechanism {id:'B37a'}) "
            "CREATE (a)-[:EVOLVES_TO {condition_id:'shell_loops_back', trigger:'Shell recycles advances into new split contracts'}]->(b)"
        )
        quote_a = "Nominal obligor lacks payout signing control."
        quote_b = "Shell recycles advances into new split contracts."
        query = f"{quote_a} {quote_b}"
        evidence = {
            "nominal_counterparty_controls_nothing": {"status": "confirmed", "quote": quote_a},
            "shell_loops_back": {"status": "confirmed", "quote": quote_b},
        }
        first_edges = check_edges(svc.store.evolution_neighbors("B37a", None), query, evidence)
        loops = detect_mechanism_cycles(svc.store, "B37a", first_edges, query, evidence, max_depth=3)
        self.assertEqual(len(loops), 1)
        self.assertEqual(loops[0]["mechanism_ids"], ["B37a", "B17b", "B37a"])
        self.assertEqual(loops[0]["hops"], 2)


class MultiStreamScopedPruningAndSecurityGuardTests(unittest.TestCase):
    CONTRACT_TEXT = (
        "Payment recipient: E Dispatch Sub Ltd\n"
        "Delivery party: Subsidiary B Ltd\n"
        "Refund obligor: Subsidiary B Ltd\n"
        "C1: March $12,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D1.\n"
        "C2: March $12,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D2.\n"
        "C3: April $8,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D1.\n"
        "Evidence 1: For C1 only, Subsidiary B Ltd holds direct bank signing authority and account mandate over C1 refunds.\n"
        "Evidence 2: For C2, E Dispatch Sub Ltd holds exclusive control over the payout account and Subsidiary B Ltd cannot sign.\n"
        "Evidence 3: Authorization applies to either C1 or C2 without specifying which payment."
    )

    LLM_STREAMS = [
        {
            "stream_id": "C1",
            "label": "C1 March $12,000 to D1",
            "stream_kind": "goods_or_service_payment",
            "payment_recipient": "E Dispatch Sub Ltd",
            "refund_obligor": "Subsidiary B Ltd",
            "beneficiary_side": "vendor",  # Simulated LLM hallucinated vendor side on non-security labor quote!
            "is_template": True,           # Simulated LLM hallucinated template flag!
            "quotes": ["C1: March $12,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D1."],
        },
        {
            "stream_id": "C2",
            "label": "C2 March $12,000 to D2",
            "stream_kind": "goods_or_service_payment",
            "payment_recipient": "E Dispatch Sub Ltd",
            "refund_obligor": "Subsidiary B Ltd",
            "beneficiary_side": "vendor",
            "quotes": ["C2: March $12,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D2."],
        },
        {
            "stream_id": "C3",
            "label": "C3 April $8,000 to D1",
            "stream_kind": "goods_or_service_payment",
            "payment_recipient": "E Dispatch Sub Ltd",
            "refund_obligor": "Subsidiary B Ltd",
            "beneficiary_side": "vendor",
            "quotes": ["C3: April $8,000 paid by Subsidiary B Ltd via E Dispatch Sub Ltd to Branch D1."],
        },
    ]

    def test_ungrounded_vendor_beneficiary_never_triggers_security_warning(self):
        facts = {
            "payment": {"value": "E Dispatch Sub Ltd", "quote": "Payment recipient: E Dispatch Sub Ltd"},
            "refund": {"value": "Subsidiary B Ltd", "quote": "Refund obligor: Subsidiary B Ltd"},
            "delivery": {"value": "Subsidiary B Ltd", "quote": "Delivery party: Subsidiary B Ltd"},
            "backstop": {"value": "", "state": "missing", "quote": ""},
        }
        streams, warnings = extract_payment_streams(
            self.CONTRACT_TEXT, facts, {}, llm_streams=self.LLM_STREAMS, top_assessment="transferred"
        )
        self.assertEqual(len(streams), 3)
        warning_kinds = {w.get("code") or w.get("kind") for w in warnings}
        self.assertNotIn("reversed_security_beneficiary", warning_kinds)
        self.assertNotIn("blank_security_template", warning_kinds)
        for s in streams:
            self.assertNotIn("reversed_security_beneficiary", s["findings"])
            self.assertNotIn("blank_security_template", s["findings"])

    def test_refuting_c1_does_not_prune_c2_or_c3(self):
        from structmem.evolution import check_edges_by_stream

        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        edges = svc.store.query_mechanism_context("B37a", max_next_hops=None)["evolves_to"]
        cid = "nominal_counterparty_controls_nothing"

        # Case A: Refute C1 ONLY -> C1 refuted, C2 & C3 stay open, aggregate stays PENDING (NOT contract-level pruned!)
        res_a = check_edges_by_stream(
            edges,
            self.LLM_STREAMS,
            self.CONTRACT_TEXT,
            {cid: {"stream_id": "C1", "status": "refuted", "quote": "Evidence 1: For C1 only, Subsidiary B Ltd holds direct bank signing authority and account mandate over C1 refunds."}},
        )
        r_a = res_a["edge_rollups"][cid]
        self.assertEqual(r_a["aggregate_status"], PENDING)
        self.assertEqual(r_a["pruned_streams"], ["C1"])
        self.assertEqual(r_a["open_streams"], ["C2", "C3"])

        # Case B: Refute C1 + Confirm C2 -> ZERO false reviewer_conflict!
        res_b = check_edges_by_stream(
            edges,
            self.LLM_STREAMS,
            self.CONTRACT_TEXT,
            {
                cid: {
                    "observations": [
                        {"stream_id": "C1", "status": "refuted", "quote": "Evidence 1: For C1 only, Subsidiary B Ltd holds direct bank signing authority and account mandate over C1 refunds."},
                        {"stream_id": "C2", "status": "confirmed", "quote": "Evidence 2: For C2, E Dispatch Sub Ltd holds exclusive control over the payout account and Subsidiary B Ltd cannot sign."},
                    ]
                }
            },
        )
        r_b = res_b["edge_rollups"][cid]
        self.assertEqual(r_b["aggregate_status"], CONFIRMED)
        self.assertEqual(r_b["by_stream"]["C1"]["trigger_status"], REFUTED)
        self.assertEqual(r_b["by_stream"]["C2"]["trigger_status"], CONFIRMED)
        self.assertEqual(r_b["by_stream"]["C3"]["trigger_status"], PENDING)

        # Case C: Ambiguous "either C1 or C2" -> ZERO streams pruned, demands scope clarification!
        res_c = check_edges_by_stream(
            edges,
            self.LLM_STREAMS,
            self.CONTRACT_TEXT,
            {cid: {"status": "refuted", "quote": "Evidence 3: Authorization applies to either C1 or C2 without specifying which payment."}},
        )
        r_c = res_c["edge_rollups"][cid]
        self.assertEqual(r_c["aggregate_status"], PENDING)
        self.assertEqual(r_c["pruned_streams"], [])
        self.assertEqual(r_c["open_streams"], ["C1", "C2", "C3"])
        self.assertEqual(r_c["by_stream"]["C1"]["acceptance_verdict"], "scope_clarification_required")

        # Case D: Opposing evidence on the SAME stream C1 DOES trigger reviewer_conflict
        res_d = check_edges_by_stream(
            edges,
            self.LLM_STREAMS,
            self.CONTRACT_TEXT,
            {
                cid: {
                    "observations": [
                        {"stream_id": "C1", "status": "refuted", "quote": "Evidence 1: For C1 only, Subsidiary B Ltd holds direct bank signing authority and account mandate over C1 refunds."},
                        {"stream_id": "C1", "status": "confirmed", "quote": "Evidence 2: For C2, E Dispatch Sub Ltd holds exclusive control over the payout account and Subsidiary B Ltd cannot sign."},
                    ]
                }
            },
        )
        r_d = res_d["edge_rollups"][cid]
        self.assertEqual(r_d["aggregate_status"], REVIEWER_CONFLICT)
        self.assertEqual(r_d["by_stream"]["C1"]["trigger_status"], REVIEWER_CONFLICT)
        self.assertEqual(r_d["by_stream"]["C2"]["trigger_status"], PENDING)


class OrthogonalWorkbenchAndHttpTests(unittest.TestCase):
    def test_separate_and_composite_rl_roundtrip_and_axis_y_swap(self):
        svc_pd = StructMemService(":memory:", mechanism_pack="project-decisions")
        svc_an = StructMemService(":memory:", mechanism_pack="analogy-smokescreen")
        self.addCleanup(svc_pd.close)
        self.addCleanup(svc_an.close)

        wb = StateFlowWorkbench()
        proj = wb.project_onto_rules(svc_pd.store)
        b17b_cells = {c["unit_id"]: c["state"] for c in proj["cells"] if c["rule_to"] == "B17b"}
        self.assertEqual(b17b_cells, {"C1": "REFUTED", "C2": "OPEN", "C3": "OPEN"})
        self.assertTrue(proj["sphere_overlay"]["satellites"])
        self.assertIn("B17b", proj["sphere_overlay"]["mechanism_badges"])

        # Export all 3 binary .rl files and verify each reopens cleanly in Neo4j Relate
        flow_bytes = wb.export_flow_rl_bytes()
        rules_bytes = wb.export_rules_rl_bytes(svc_pd.store)
        prod_bytes = wb.export_product_rl_bytes(svc_pd.store)

        with tempfile.TemporaryDirectory() as tmp:
            rules_path = Path(tmp) / "exported_rules.rl"
            prod_path = Path(tmp) / "exported_product.rl"
            rules_path.write_bytes(rules_bytes)
            prod_path.write_bytes(prod_bytes)

            # Exported rules.rl must open cleanly directly in StructMemService!
            reopened_rules = StructMemService(str(rules_path), mechanism_pack=None)
            try:
                self.assertEqual(reopened_rules.store.pack["id"], "project-decisions")
                self.assertGreaterEqual(len(reopened_rules.store.list_mechanisms()), 10)
            finally:
                reopened_rules.close()

            # Exported product.rl must contain ProductState + PRODUCT_TRANSITION + Mechanism
            with closing(relate.connect(str(prod_path), read_only=True)) as conn:
                ps = conn.execute("MATCH (p:ProductState) RETURN count(p) AS n").fetchall()[0]["n"]
                pt = conn.execute("MATCH ()-[r:PRODUCT_TRANSITION]->() RETURN count(r) AS n").fetchall()[0]["n"]
                mechs = conn.execute("MATCH (m:Mechanism) RETURN count(m) AS n").fetchall()[0]["n"]
                self.assertEqual(ps, 6)
                self.assertGreaterEqual(pt, 1)
                self.assertGreaterEqual(mechs, 10)

        # Re-import all 3 binary .rl files
        wb2 = StateFlowWorkbench()
        self.assertEqual(wb2.import_rl_bytes(flow_bytes, "flow.rl")["imported_role"], "state_flow")
        self.assertEqual(wb2.import_rl_bytes(prod_bytes, "product.rl")["imported_role"], "orthogonal_product")
        self.assertEqual(wb2.import_rl_bytes(rules_bytes, "rules.rl")["imported_role"], "mechanism_rules")

        # Swap Axis Y from project-decisions to analogy-smokescreen on the exact same flow.rl
        proj_an = wb.project_onto_rules(svc_an.store)
        self.assertEqual(proj_an["rules_pack"]["id"], "analogy-smokescreen")
        self.assertGreater(len(proj_an["cells"]), 0)

    def test_workbench_http_endpoints_and_live_rl_import_export(self):
        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        handler = make_handler(svc)

        def call(method: str, path: str, body: bytes = b"", headers: dict[str, str] | None = None):
            hdrs = {"Host": "localhost", "Connection": "close", "Content-Length": str(len(body))}
            if headers:
                hdrs.update(headers)
            raw_hdr = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs.items()) + "\r\n"
            wire = _Wire(raw_hdr.encode("utf-8") + body)
            handler(wire, ("127.0.0.1", 0), None)
            head, payload = bytes(wire.response).split(b"\r\n\r\n", 1)
            status = int(head.split()[1])
            return status, head, payload

        # 1. HTML includes workbench + sphere linkage controls
        st, _, html = call("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"State .rl Workbench", html)
        self.assertIn(b"Project onto 3D Sphere", html)

        # 2. Default workbench projection
        st, _, raw = call("GET", "/workbench/state")
        self.assertEqual(st, 200)
        proj = json.loads(raw)
        self.assertEqual(proj["summary"]["refuted_cells"], 1)
        self.assertEqual(proj["summary"]["open_cells"], 5)

        self.assertIn(b"wbBoundsForm", html)
        check = {"start": "B", "target": "D2", "steps": ["PAYS", "PAYS"],
                 "uncertain_edge_ids": ["e2", "e5"]}
        st, _, raw = call("POST", "/workbench/path_bounds", json.dumps(check).encode())
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["residual_edge_ids"], ["e5"])
        for invalid in (dict(check, complete="false"), dict(check, target="missing"), {}):
            st, _, raw = call("POST", "/workbench/path_bounds", json.dumps(invalid).encode())
            self.assertEqual(st, 400)
            self.assertIn("error", json.loads(raw))

        # 3. Switch to 3-doc cross-loop & toggle counterfactual edge OFF
        st, _, raw = call("POST", "/workbench/preset", json.dumps({"preset": "cross-loop"}).encode())
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["summary"]["cycle_count"], 1)
        st, _, raw = call("POST", "/workbench/edge", json.dumps({"action": "toggle", "id": "e3", "enabled": False}).encode())
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["summary"]["cycle_count"], 0)

        # 4. Export separate flow.rl, rules.rl, and composite product.rl over HTTP
        st_f, _, flow_rl = call("GET", "/workbench/export/flow.rl")
        st_r, _, rules_rl = call("GET", "/workbench/export/rules.rl")
        st_p, _, prod_rl = call("GET", "/workbench/export/product.rl")
        self.assertEqual((st_f, st_r, st_p), (200, 200, 200))
        self.assertTrue(len(flow_rl) > 1000 and len(rules_rl) > 1000 and len(prod_rl) > 1000)

        # 5. Live-import exported flow.rl & rules.rl back via HTTP!
        st, _, raw = call(
            "POST",
            "/workbench/import_rl",
            flow_rl,
            {"Content-Type": "application/octet-stream", "X-Filename": "roundtrip-flow.rl"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["import"]["imported_role"], "state_flow")

        st, _, raw = call(
            "POST",
            "/workbench/import_rl",
            rules_rl,
            {"Content-Type": "application/octet-stream", "X-Filename": "custom-rules.rl"},
        )
        self.assertEqual(st, 200)
        imp = json.loads(raw)
        self.assertEqual(imp["import"]["imported_role"], "mechanism_rules")
        self.assertIsNotNone(imp["registered_pack"])
        self.assertEqual(imp["registered_pack"]["filename"], "custom-rules.rl")

        # 6. Shared-Entity Broadcast Propagation vs Local Isolation + Counterfactual Cut
        st, _, raw = call("POST", "/workbench/preset", json.dumps({"preset": "multistream"}).encode())
        self.assertEqual(st, 200)
        p0 = json.loads(raw)
        self.assertEqual(p0["entity_reachability"]["D1"], ["C1", "C3"])
        self.assertEqual(p0["entity_reachability"]["D2"], ["C2"])
        self.assertEqual(p0["entity_reachability"]["A"], ["C1", "C2", "C3"])

        # Broadcast on D1 while C1 has local refutation -> C1=CONFLICT, C2=OPEN (untouched!), C3=CONFIRMED
        st, _, raw = call(
            "POST",
            "/workbench/evidence",
            json.dumps({
                "unit_id": "D1",
                "condition_id": "nominal_counterparty_controls_nothing",
                "status": "confirmed",
                "scope_mode": "entity_broadcast",
                "quote": "Branch D1 payout accounts are controlled outside Subsidiary B.",
            }).encode(),
        )
        self.assertEqual(st, 200)
        p_d1 = json.loads(raw)
        b17b_d1 = {c["unit_id"]: (c["state"], c["propagated_from"]) for c in p_d1["cells"] if c["rule_to"] == "B17b"}
        self.assertEqual(b17b_d1, {
            "C1": ("CONFLICT", ["D1"]),
            "C2": ("OPEN", []),
            "C3": ("CONFIRMED", ["D1"]),
        })
        self.assertTrue(any(t["kind"] == "entity_broadcast" for t in p_d1["product_transitions"]))

        # Clear, broadcast on shared intermediary E (hits all 3), then cut C1's edges -> C1 drops back to OPEN!
        call("POST", "/workbench/evidence", json.dumps({"action": "clear"}).encode())
        st, _, raw = call(
            "POST",
            "/workbench/evidence",
            json.dumps({
                "unit_id": "E",
                "condition_id": "nominal_counterparty_controls_nothing",
                "status": "confirmed",
                "scope_mode": "entity_broadcast",
                "quote": "Intermediary E bank account is frozen across all dispatch batches.",
            }).encode(),
        )
        self.assertEqual(st, 200)
        b17b_e = {c["unit_id"]: c["state"] for c in json.loads(raw)["cells"] if c["rule_to"] == "B17b"}
        self.assertEqual(b17b_e, {"C1": "CONFIRMED", "C2": "CONFIRMED", "C3": "CONFIRMED"})

        call("POST", "/workbench/edge", json.dumps({"action": "toggle", "id": "e2", "enabled": False}).encode())
        st, _, raw = call("POST", "/workbench/edge", json.dumps({"action": "toggle", "id": "e3", "enabled": False}).encode())
        self.assertEqual(st, 200)
        b17b_cut = {c["unit_id"]: c["state"] for c in json.loads(raw)["cells"] if c["rule_to"] == "B17b"}
        self.assertEqual(b17b_cut, {"C1": "OPEN", "C2": "CONFIRMED", "C3": "CONFIRMED"})

        # 7. Real SEC Azul/ATR contract -> review -> Send directly to State .rl Workbench!
        st, _, azul_raw = call("GET", "/review_prepayment/example?case=azul")
        self.assertEqual(st, 200)
        azul_text = azul_raw.decode("utf-8")
        st, _, raw = call("POST", "/workbench/from_review", json.dumps({"text": azul_text}).encode())
        self.assertEqual(st, 200)
        p_azul = json.loads(raw)
        self.assertGreaterEqual(len(p_azul["units"]), 2)
        anchors = {u["anchor_mechanism"] for u in p_azul["units"]}
        self.assertIn("B46", anchors)
        self.assertIn("B37a", anchors)


if __name__ == "__main__":
    unittest.main()
