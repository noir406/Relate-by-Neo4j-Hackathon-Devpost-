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


if __name__ == "__main__":
    unittest.main()
