"""Exercise the read-only path query and the automatic topology shortcut."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import relate

from structmem.orthogonal import StateFlowWorkbench
from structmem.reachability import acyclic_upper_bound, path_bounds
from structmem_mcp import StructMemMCPServer, TOOL_SPECS


class WorkbenchBoundsTests(unittest.TestCase):
    def setUp(self):
        self.wb = StateFlowWorkbench()
        self.query = dict(start="B", target="D2", steps=["PAYS", "PAYS"])

    def test_shared_intermediary_and_retraction(self):
        before = self.wb.snapshot()
        result = self.wb.path_bounds(**self.query, uncertain_edge_ids=["e2", "e5"])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["residual_edge_ids"], ["e5"])
        self.assertEqual(self.wb.path_bounds(**self.query)["witness"], ["e4", "e5"])
        self.assertEqual(self.wb.path_bounds(**self.query, stream_id="C1")["status"], "UNKNOWN")
        scoped = self.wb.path_bounds(**self.query, stream_id="C1", complete=True)
        self.assertEqual(scoped["status"], "UNREACHABLE")
        self.assertEqual(self.wb.snapshot(), before)
        self.wb.toggle_edge("e5", False)
        self.assertEqual(self.wb.path_bounds(**self.query, complete=True)["status"], "UNREACHABLE")
        self.wb.toggle_edge("e5", True)
        self.assertEqual(self.wb.path_bounds(**self.query)["status"], "REACHABLE")

    def test_no_splicing_at_intermediary_even_with_no_stream_filter(self):
        self.wb.toggle_edge("e4", False)
        self.assertEqual(self.wb.path_bounds(**self.query, complete=True)["status"], "UNREACHABLE")
        result = self.wb.path_bounds(start="B", target="D1", steps=self.query["steps"],
                                     uncertain_edge_ids=["e2"])
        self.assertEqual(result["witness"], ["e6", "e7"])

    def test_invalid_inputs_and_budget_never_certify_absence(self):
        for change in ({"complete": "false"}, {"start": "typo"}, {"steps": [""]},
                       {"steps": ["PAYS"] * 33}, {"uncertain_edge_ids": "e5"}):
            with self.assertRaises(ValueError):
                self.wb.path_bounds(**{**self.query, **change})
        edges = self.wb.snapshot()["edges"]
        with self.assertRaises(ValueError):
            path_bounds(edges + edges[:1], **self.query)
        with patch("structmem.reachability.MAX_VISITS", 1), self.assertRaises(ValueError):
            self.wb.path_bounds(**self.query, complete=True)

    def test_shared_intermediary_requires_only_matching_stream_visits(self):
        edges = []
        for i in range(1000):
            edges.extend([
                {"id": f"a{i}", "from": "B", "to": "E", "type": "PAYS", "stream_id": str(i)},
                {"id": f"b{i}", "from": "E", "to": f"D{i}", "type": "PAYS", "stream_id": str(i)},
            ])
        with patch("structmem.reachability.MAX_VISITS", len(edges)):
            result = path_bounds(edges, **self.query, uncertain_edge_ids=["a2", "b999"])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["residual_edge_ids"], ["a2"])

    def test_mcp_returns_the_same_result_without_full_projection(self):
        self.assertIn("workbench_path_bounds", [t["name"] for t in TOOL_SPECS])
        mcp = StructMemMCPServer(None, workbench=self.wb)
        args = dict(self.query, uncertain_edge_ids=["e5"])
        with patch.object(self.wb, "project_onto_rules", side_effect=AssertionError):
            response = mcp.handle_message({
                "id": 1, "jsonrpc": "2.0", "method": "tools/call",
                "params": {"name": "workbench_path_bounds", "arguments": args}
            })
        self.assertEqual(response["result"]["structuredContent"], self.wb.path_bounds(**args))

    def test_external_rl_retains_streams_and_disabled_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "foreign.rl"
            with closing(relate.connect(str(path))) as conn:
                conn.execute("CREATE (:Firm {id:'B'})-[:PAYS {stream_id:'C1'}]->"
                             "(:Firm {id:'E'})-[:PAYS {stream_id:'C2'}]->(:Firm {id:'D2'})")
                conn.execute("MATCH (a:Firm {id:'B'}), (b:Firm {id:'E'}) "
                             "CREATE (a)-[:PAYS {stream_id:'C2', enabled:false}]->(b)")
            self.wb.import_rl_bytes(path.read_bytes())
        self.assertEqual(self.wb.path_bounds(**self.query, complete=True)["status"], "UNREACHABLE")
        self.assertEqual(self.wb.path_bounds(start="E", target="D2", steps=["PAYS"],
                                             stream_id="C2")["status"], "REACHABLE")

    def test_dag_shortcut_preserves_native_topology_and_falls_back_on_cycles(self):
        for preset in ("multistream", "subcontract-fsm", "cross-loop", "blank"):
            with self.subTest(preset=preset):
                self.wb.load_preset(preset)
                with patch("structmem.orthogonal.acyclic_upper_bound", return_value=False):
                    reference = self.wb.analyze_topology_in_relate()
                self.assertEqual(self.wb.analyze_topology_in_relate(), reference)
        self.wb.load_preset("multistream")
        arcs = [(e["from"], e["to"]) for e in self.wb.snapshot()["edges"]]
        self.assertTrue(acyclic_upper_bound(arcs))
        self.assertFalse(acyclic_upper_bound(arcs + [("D2", "B")]))
        self.wb.upsert_edge({"id": "back", "from": "D2", "to": "B",
                             "type": "CUSTOM_RETURN", "stream_id": "C3"})
        self.assertTrue(self.wb.analyze_topology_in_relate()["cycles"])
        self.wb.toggle_edge("back", False)
        self.assertFalse(self.wb.analyze_topology_in_relate()["cycles"])
