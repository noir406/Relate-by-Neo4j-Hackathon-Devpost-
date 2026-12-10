# -*- coding: utf-8 -*-
"""Tests for the zero-dependency stdio MCP server, multi-doc raw text -> flow.rl, and 3-arm orthogonal benchmark."""
from __future__ import annotations

from contextlib import closing
import io
import json
from pathlib import Path
import tempfile
import unittest

import relate

import eval_orthogonal_benchmark
from server import make_handler
from structmem.api import StructMemService
from structmem_mcp import StructMemMCPServer


class _Wire:
    def __init__(self, request: bytes):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *_):
        return self.request

    def sendall(self, data: bytes):
        self.response.extend(data)


class MCPServerAndBenchmarkTests(unittest.TestCase):
    def test_mcp_stdio_jsonrpc_end_to_end(self):
        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        mcp = StructMemMCPServer(svc)

        with tempfile.TemporaryDirectory() as tmp:
            export_path = str(Path(tmp) / "mcp_product.rl")
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "review_contract_prepayment",
                        "arguments": {
                            "text": "Payment recipient: Holdings Ltd\nDelivery party: Ops Ltd\nRefund obligor: Ops Ltd",
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "workbench_load_documents",
                        "arguments": {
                            "documents": [
                                {"doc_id": "d1", "text": "Apex Holdings Ltd shall pay $1,000,000 advance to Prime Co."},
                                {"doc_id": "d2", "text": "Prime Co subcontracts delivery to Shell Ops LLC."},
                                {"doc_id": "d3", "text": "Shell Ops LLC sweeps all cash receipts to Apex Holdings Ltd."},
                            ],
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "workbench_project_orthogonal",
                        "arguments": {"preset": "multistream"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {
                        "name": "workbench_apply_evidence",
                        "arguments": {
                            "action": "add_evidence",
                            "unit_id": "D1",
                            "condition_id": "nominal_counterparty_controls_nothing",
                            "status": "confirmed",
                            "scope_mode": "entity_broadcast",
                            "quote": "Branch D1 payout accounts are controlled outside Subsidiary B.",
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "workbench_export_rl",
                        "arguments": {"kind": "product", "output_path": export_path},
                    },
                },
            ]

            inp = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
            out = io.StringIO()
            mcp.serve_stdio(stdin=inp, stdout=out)

            responses = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
            by_id = {r["id"]: r for r in responses}
            self.assertEqual(len(responses), 7)  # notification returns no response
            self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "structmem-relate-mcp")
            tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
            self.assertIn("workbench_export_rl", tool_names)
            self.assertIn("workbench_load_documents", tool_names)

            # Contract review tool
            self.assertFalse(by_id[3]["result"]["isError"])
            self.assertEqual(by_id[3]["result"]["structuredContent"]["assessment"], "transferred")

            # Raw 3-doc load -> native Cypher *2..6 cycle detected!
            proj_docs = by_id[4]["result"]["structuredContent"]
            self.assertEqual(len(proj_docs["topology"]["cycles"]), 1)
            self.assertTrue(proj_docs["topology"]["cycles"][0]["cross_document"])

            # Shared entity D1 broadcast via MCP -> C1=CONFLICT, C2=OPEN, C3=CONFIRMED
            proj_bcast = by_id[6]["result"]["structuredContent"]
            b17b = {c["unit_id"]: c["state"] for c in proj_bcast["cells"] if c["rule_to"] == "B17b"}
            self.assertEqual(b17b, {"C1": "CONFLICT", "C2": "OPEN", "C3": "CONFIRMED"})

            # Exported binary .rl file reopens cleanly in Neo4j Relate
            exp = by_id[7]["result"]["structuredContent"]
            self.assertGreater(exp["bytes"], 1000)
            with closing(relate.connect(export_path, read_only=True)) as conn:
                ps = conn.execute("MATCH (p:ProductState) RETURN count(p) AS n").fetchall()[0]["n"]
                self.assertEqual(ps, 6)

    def test_http_from_documents_and_figure8_preset(self):
        svc = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc.close)
        handler = make_handler(svc)

        def post(path: str, payload: dict):
            body = json.dumps(payload).encode("utf-8")
            hdr = f"POST {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: {len(body)}\r\n\r\n"
            wire = _Wire(hdr.encode() + body)
            handler(wire, ("127.0.0.1", 0), None)
            head, raw = bytes(wire.response).split(b"\r\n\r\n", 1)
            return int(head.split()[1]), json.loads(raw)

        st, proj = post(
            "/workbench/from_documents",
            {
                "documents": [
                    {"doc_id": "d1", "text": "Apex Holdings Ltd shall pay $500,000 advance to Prime Co."},
                    {"doc_id": "d2", "text": "Prime Co subcontracts delivery to Shell Ops LLC."},
                    {"doc_id": "d3", "text": "Shell Ops LLC sweeps all cash receipts to Apex Holdings Ltd."},
                ]
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(proj["summary"]["cycle_count"], 1)
        self.assertTrue(proj["topology"]["cycles"][0]["cross_document"])

        st, f8 = post("/workbench/preset", {"preset": "figure8"})
        self.assertEqual(st, 200)
        self.assertEqual(f8["summary"]["cycle_count"], 2)

    def test_three_arm_orthogonal_structural_benchmark(self):
        res = eval_orthogonal_benchmark.run_benchmark()
        self.assertEqual(res["summary"]["flat_contract_rules"]["passed"], 2)
        self.assertEqual(res["summary"]["flat_independent_rows"]["passed"], 4)
        self.assertEqual(res["summary"]["relate_orthogonal_graph"]["passed"], 12)
        self.assertEqual(res["summary"]["relate_orthogonal_graph"]["total"], 12)

    def test_graph_manifest_and_l0_to_l3_graceful_degradation(self):
        from structmem.orthogonal import StateFlowWorkbench

        svc_pd = StructMemService(":memory:", mechanism_pack="project-decisions")
        svc_an = StructMemService(":memory:", mechanism_pack="analogy-smokescreen")
        self.addCleanup(svc_pd.close)
        self.addCleanup(svc_an.close)

        # 1. Verify :GraphManifest is written cleanly inside flow.rl, rules.rl, and product.rl
        wb = StateFlowWorkbench()
        with tempfile.TemporaryDirectory() as tmp:
            for name, raw, expected_role in (
                ("flow.rl", wb.export_flow_rl_bytes(), "state_flow"),
                ("rules.rl", wb.export_rules_rl_bytes(svc_pd.store), "mechanism_rules"),
                ("product.rl", wb.export_product_rl_bytes(svc_pd.store), "orthogonal_product"),
            ):
                p = Path(tmp) / name
                p.write_bytes(raw)
                with closing(relate.connect(str(p), read_only=True)) as conn:
                    rows = conn.execute(
                        "MATCH (g:GraphManifest) RETURN g.schema_version AS sv, g.role AS role"
                    ).fetchall()
                    self.assertEqual(len(rows), 1, name)
                    self.assertEqual(rows[0]["sv"], "1.0")
                    self.assertEqual(rows[0]["role"], expected_role)

        # 2. L3_EXACT on matching pack vs L2_PARTIAL_FALLBACK with Top-3 unverified proposals on mismatched pack
        wb.load_preset("cross-loop")
        p_exact = wb.project_onto_rules(svc_pd.store)
        self.assertEqual(p_exact["compatibility"]["level"], "L3_EXACT")
        self.assertEqual(p_exact["compatibility"]["unmapped_anchors"], [])

        p_l2 = wb.project_onto_rules(svc_an.store)
        self.assertEqual(p_l2["compatibility"]["level"], "L2_PARTIAL_FALLBACK")
        self.assertTrue(any(u["requested_anchor"] == "B38" for u in p_l2["compatibility"]["unmapped_anchors"]))
        self.assertTrue(p_l2["compatibility"]["proposed_mappings"])
        self.assertEqual(p_l2["compatibility"]["proposed_mappings"][0]["candidates"][0]["status"], "unverified_proposal")

        # 3. L1_TOPOLOGY_ONLY: Alien external Neo4j Relate .rl (microservice CALLS cycle + drifted manifest!)
        with tempfile.TemporaryDirectory() as tmp:
            alien_path = Path(tmp) / "alien_services.rl"
            with closing(relate.connect(str(alien_path))) as conn:
                conn.execute("CREATE (:GraphManifest {schema_version: '9.9', role: 'state_flow', name: 'Microservices'})")
                conn.execute(
                    "CREATE (a:Service {name:'auth'}), (b:Service {name:'billing'}), (l:Service {name:'ledger'}) "
                    "CREATE (a)-[:CALLS]->(b)-[:CALLS]->(l)-[:CALLS]->(a)"
                )
            alien_bytes = alien_path.read_bytes()

        wb_ext = StateFlowWorkbench()
        imp = wb_ext.import_rl_bytes(alien_bytes, "alien_services.rl")
        self.assertEqual(imp["imported_role"], "generic_external_graph")
        self.assertEqual(imp["compatibility_level"], "L1_TOPOLOGY_ONLY")
        self.assertEqual(imp["unrecognized_labels"], ["Service"])
        self.assertEqual(imp["unrecognized_edge_types"], ["CALLS"])
        self.assertTrue(len(imp["manifest_warnings"]) >= 2)  # schema_version 9.9 + drift warning

        p_l1 = wb_ext.project_onto_rules(svc_pd.store)
        self.assertEqual(p_l1["compatibility"]["level"], "L1_TOPOLOGY_ONLY")
        self.assertEqual(len(p_l1["topology"]["cycles"]), 1)
        self.assertEqual(p_l1["topology"]["cycles"][0]["hops"], 3)
        self.assertTrue(p_l1["compatibility"]["hub_nodes"])
        self.assertTrue(p_l1["compatibility"]["cycle_breaking_edges"])

        # 4. Unrecognized raw-text signal radar ("written in contract, but offline extractor missed it")
        wb_txt = StateFlowWorkbench()
        wb_txt.load_from_documents([
            {"doc_id": "odd-1", "text": "Notwithstanding clause 9, an informal cash sweep mechanism operates on Fridays."},
        ])
        p_txt = wb_txt.project_onto_rules(svc_pd.store)
        self.assertEqual(len(p_txt["compatibility"]["unmapped_text_spans"]), 1)
        self.assertIn("cash sweep", p_txt["compatibility"]["unmapped_text_spans"][0]["quote"])

    def test_transpose_rules_rl_onto_axis_x(self):
        from structmem.orthogonal import StateFlowWorkbench

        svc_pd = StructMemService(":memory:", mechanism_pack="project-decisions")
        svc_an = StructMemService(":memory:", mechanism_pack="analogy-smokescreen")
        self.addCleanup(svc_pd.close)
        self.addCleanup(svc_an.close)

        # Export analogy-smokescreen as a standard rules.rl
        rules_bytes = StateFlowWorkbench.export_rules_rl_bytes(svc_an.store)

        # Default mount -> Axis Y ('mechanism_rules')
        wb = StateFlowWorkbench()
        imp_default = wb.import_rl_bytes(rules_bytes, "analogy.rl")
        self.assertEqual(imp_default["imported_role"], "mechanism_rules")

        # Dual/Transpose mount (force_axis='x') -> Axis X ('transposed_rules_to_flow') projected onto project-decisions!
        imp_x = wb.import_rl_bytes(rules_bytes, "analogy.rl", force_axis="x")
        self.assertEqual(imp_x["imported_role"], "transposed_rules_to_flow")
        self.assertGreaterEqual(imp_x["node_count"], 20)
        self.assertGreaterEqual(imp_x["edge_count"], 10)

        proj = wb.project_onto_rules(svc_pd.store)
        # Shared anchors (e.g., B37a, B17b, B72) match exact; unique anchors flag L2_PARTIAL_FALLBACK with proposals!
        self.assertEqual(proj["compatibility"]["level"], "L2_PARTIAL_FALLBACK")
        exact_units = {u["unit_id"] for u in proj["units"] if u["anchor_match"] == "exact"}
        fallback_units = {u["unit_id"] for u in proj["units"] if u["anchor_match"] == "fallback"}
        self.assertTrue({"B37a", "B17b"} <= exact_units)
        self.assertGreater(len(fallback_units), 0)
        self.assertTrue(proj["compatibility"]["proposed_mappings"])

        # Symmetric reverse direction: mount a flow.rl onto Axis Y via HTTP X-Force-Axis: y!
        flow_bytes = StateFlowWorkbench().export_flow_rl_bytes()
        handler = make_handler(svc_pd)
        hdr = (
            "POST /workbench/import_rl HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n"
            f"Content-Type: application/octet-stream\r\nX-Filename: case_flow.rl\r\nX-Force-Axis: y\r\n"
            f"Content-Length: {len(flow_bytes)}\r\n\r\n"
        )
        wire = _Wire(hdr.encode("utf-8") + flow_bytes)
        handler(wire, ("127.0.0.1", 0), None)
        head, raw = bytes(wire.response).split(b"\r\n\r\n", 1)
        self.assertEqual(int(head.split()[1]), 200)
        res_y = json.loads(raw)
        self.assertEqual(res_y["import"]["imported_role"], "transposed_flow_to_rules")
        self.assertIsNotNone(res_y["registered_pack"])
        self.assertGreaterEqual(res_y["import"]["mechanism_count"], 8)


if __name__ == "__main__":
    unittest.main()
