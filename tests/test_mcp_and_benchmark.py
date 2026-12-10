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

    def test_schema_driven_custom_edges_and_sparse_dual_transpose(self) -> None:
        from contextlib import closing
        import relate
        from structmem.orthogonal import StateFlowWorkbench

        svc_pd = StructMemService(":memory:", mechanism_pack="project-decisions")
        self.addCleanup(svc_pd.close)

        # 1. Custom edge types via upsert_edge() + domain-neutral ui_schema on external .rl
        with tempfile.TemporaryDirectory() as tmp:
            ext_path = Path(tmp) / "svc.rl"
            with closing(relate.connect(str(ext_path))) as conn:
                conn.execute("CREATE (a:Service {name:'api'}), (b:Service {name:'db'}) CREATE (a)-[:CALLS]->(b)")
            wb = StateFlowWorkbench()
            wb.import_rl_bytes(ext_path.read_bytes(), "svc.rl")
            wb.upsert_edge({"from": "db", "to": "api", "type": "DEPENDS_ON", "quote": "db triggers webhook"})
            proj = wb.project_onto_rules(svc_pd.store)
            self.assertEqual(proj["ui_schema"]["node_field_1"], "Attr 1")
            self.assertIn("CALLS", proj["ui_schema"]["relation_types"])
            self.assertIn("DEPENDS_ON", proj["ui_schema"]["relation_types"])
            self.assertEqual(len(proj["topology"]["cycles"]), 1)

            # Verify ui_schema_json round-trips cleanly inside exported flow.rl
            rt_path = Path(tmp) / "rt_flow.rl"
            rt_path.write_bytes(wb.export_flow_rl_bytes())
            with closing(relate.connect(str(rt_path), read_only=True)) as conn:
                gm = conn.execute("MATCH (g:GraphManifest) RETURN g.ui_schema_json AS ui").fetchall()
                self.assertEqual(len(gm), 1)
                self.assertIn("DEPENDS_ON", gm[0]["ui"])

        # 2. Sparse bidirectional transpose: small flow.rl -> Axis Y (with reverse_anchors_json)
        #    ⊗ larger rules.rl -> Axis X (exact hits + cycle kept; >6 unmapped fallback hidden on 3D sphere!)
        wb_case = StateFlowWorkbench({
            "name": "Two-Chain Case",
            "nodes": [
                {"id": "HubE", "label": "Hub E", "kind": "Entity", "anchor_mechanism": "B21"},
                {"id": "OpA", "label": "Op A", "kind": "Entity", "anchor_mechanism": "B38"},
                {"id": "Chain_1", "label": "Chain 1", "kind": "Stream", "anchor_mechanism": "B21"},
                {"id": "Chain_2", "label": "Chain 2", "kind": "Stream", "anchor_mechanism": "B38"},
            ],
            "edges": [
                {"id": "e1", "from": "HubE", "to": "OpA", "type": "PAYS", "stream_id": "Chain_1", "quote": "Chain 1 transfer"},
                {"id": "e2", "from": "OpA", "to": "HubE", "type": "SWEEPS_CASH_TO", "stream_id": "Chain_2", "quote": "Chain 2 sweep"},
            ],
            "evidence": [],
        })
        dual_y_bytes, meta = StateFlowWorkbench.transpose_to_rules_rl_bytes(
            wb_case.export_flow_rl_bytes(), "two_chain_case.rl"
        )
        self.assertTrue(meta["transposed"])
        self.assertEqual(meta["mechanism_count"], 4)

        with tempfile.TemporaryDirectory() as tmp:
            y_path = Path(tmp) / "dual_y.rl"
            y_path.write_bytes(dual_y_bytes)
            svc_dual_y = StructMemService(str(y_path), mechanism_pack=None)
            self.addCleanup(svc_dual_y.close)

            # Build a 12-mechanism rules.rl (2 matching B21/B38 + 10 unmatched M1..M10 with a cycle M1<->M2)
            big_x_path = Path(tmp) / "big_rules.rl"
            with closing(relate.connect(str(big_x_path))) as conn:
                conn.execute("CREATE (:MechanismPack {id: 'big-rules', version: '1.0'})")
                for mid in ["B21", "B38", *[f"M{i}" for i in range(1, 11)]]:
                    conn.execute(
                        "CREATE (:Mechanism {id: $id, name: $id, summary: 'mech', domain_id: 'D1', domain_name: 'Dom', "
                        "required_evidence_json: '[]', route_groups_json: '[]', assessor: ''})",
                        {"id": mid},
                    )
                conn.execute(
                    "MATCH (a:Mechanism {id:'M1'}), (b:Mechanism {id:'M2'}) "
                    "CREATE (a)-[:EVOLVES_TO {prob:0.8, condition_id:'c1', trigger:'loop1'}]->(b) "
                    "CREATE (b)-[:EVOLVES_TO {prob:0.8, condition_id:'c2', trigger:'loop2'}]->(a)"
                )

            wb_rev = StateFlowWorkbench()
            imp_x = wb_rev.import_rl_bytes(big_x_path.read_bytes(), "big_rules.rl", force_axis="x")
            self.assertEqual(imp_x["imported_role"], "transposed_rules_to_flow")
            self.assertTrue(imp_x["transposed"])

            proj_rev = wb_rev.project_onto_rules(svc_dual_y.store)
            self.assertEqual(proj_rev["compatibility"]["exact_anchor_count"], 3)  # B21, B38, + B38-anchored cycle
            self.assertEqual(proj_rev["summary"]["cycle_count"], 1)
            ov = proj_rev["sphere_overlay"]
            self.assertEqual(ov["exact_satellite_count"], 3)
            self.assertEqual(ov["hidden_fallback_count"], 10)
            sat_map = {s["id"]: (s["anchor_mechanism"], s["anchor_match"]) for s in ov["satellites"]}
            self.assertEqual(sat_map["B21"], ("Chain_1", "exact"))
            self.assertEqual(sat_map["B38"], ("Chain_2", "exact"))
            self.assertEqual(len(ov["satellites"]), 3)  # 2 exact mechanisms + 1 real cycle, 0 clutter!
            # Badges & cells must NOT be polluted by the 10 out-of-scope fallback nodes!
            self.assertTrue(all(c["anchor_match"] == "exact" for c in proj_rev["cells"]))
            self.assertEqual(ov["mechanism_badges"]["Chain_1"]["open"], 2)  # only B21's 2 outgoing Chain_1 edges!


if __name__ == "__main__":
    unittest.main()
