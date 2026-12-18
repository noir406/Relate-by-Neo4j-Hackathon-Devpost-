"""Check bounded reachability against explicit worlds and concrete walks."""
from itertools import permutations, product
import unittest

from structmem.reachability import path_bounds


def edge(eid, src, dst, kind="X", stream="", enabled=True):
    return {"id": eid, "from": src, "to": dst, "type": kind,
            "stream_id": stream, "enabled": enabled}


def walks(edges, node, target, steps, stream):
    """Enumerate edge sequences directly, keeping the first nonempty stream."""
    if not steps:
        if node == target:
            yield ()
        return
    for e in edges:
        if not e["enabled"] or e["from"] != node or e["type"] != steps[0]:
            continue
        if stream and e["stream_id"] and stream != e["stream_id"]:
            continue
        for tail in walks(edges, e["to"], target, steps[1:], stream or e["stream_id"]):
            yield (e["id"],) + tail


class ReachabilityBoundsTests(unittest.TestCase):
    def check_worlds(self, edges, uncertain, steps, stream="", complete=True):
        # Choose each edge once per world, even when a walk traverses it twice.
        worlds = []
        for bits in product((False, True), repeat=len(uncertain)):
            absent = {eid for eid, keep in zip(uncertain, bits) if not keep}
            kept = [e for e in edges if e["id"] not in absent]
            worlds.append(set(walks(kept, "A", "C", steps, stream)))
        lower = all(worlds)
        upper = any(worlds) or not complete
        status = "REACHABLE" if lower else "UNKNOWN" if upper else "UNREACHABLE"
        result = path_bounds(edges, start="A", target="C", steps=steps,
                             uncertain_edge_ids=uncertain, stream_id=stream, complete=complete)
        self.assertIs(result["lower"], lower)
        self.assertIs(result["upper"], upper)
        self.assertEqual(result["status"], status)
        if lower:
            self.assertIn(tuple(result["witness"]), set.intersection(*worlds))
        else:
            self.assertFalse(result["witness"])
        relevant = {eid for paths in worlds for path in paths for eid in path if eid in uncertain}
        self.assertCountEqual(result["residual_edge_ids"], relevant if lower != upper else [])
        return result

    def test_all_three_vertex_graphs(self):
        # Every directed edge is absent, certain, or optional (3**6 inputs).
        pool = [edge(a + b, a, b) for a, b in permutations("ABC", 2)]
        for states in product(range(3), repeat=len(pool)):
            edges = [e for e, s in zip(pool, states) if s]
            optional = [e["id"] for e, s in zip(pool, states) if s == 2]
            for depth in (2, 3):
                with self.subTest(states=states, depth=depth):
                    self.check_worlds(edges, optional, ["X"] * depth)

    def test_all_witnesses_including_parallel_edges_but_no_dead_ends(self):
        edges = [
            edge("a", "A", "B"), edge("b", "A", "B"), edge("c", "B", "C", "Y"),
            edge("d", "A", "D"), edge("e", "D", "C", "Y"),
            edge("dead", "A", "E"), edge("wrong", "E", "C"),
            edge("reversed", "C", "E", "Y"), edge("off", "E", "C", "Y", enabled=False),
            edge("no_prefix", "F", "C", "Y"),
        ]
        optional = ["a", "b", "c", "e", "dead", "wrong", "reversed", "no_prefix"]
        self.check_worlds(edges, optional, ["X", "Y"])
        self.check_worlds(edges, ["b", "e"], ["X", "Y"])

    def test_repeated_edge_is_one_uncertainty(self):
        edges = [edge("ab", "A", "B"), edge("ba", "B", "A"), edge("bc", "B", "C", "Y")]
        self.check_worlds(edges, ["ab"], ["X", "X", "X", "Y"])
        self.check_worlds(edges, [], ["X", "X", "X", "Y"])

    def test_shared_middle_does_not_erase_stream_identity(self):
        edges = [edge("left", "A", "B", stream="s1"), edge("shared", "B", "D"),
                 edge("right", "D", "C", stream="s2")]
        self.check_worlds(edges, [], ["X"] * 3)
        edges.append(edge("alternative", "A", "B", stream="s2"))
        for stream in ("", "s1", "s2", "s3"):
            self.check_worlds(edges, ["alternative", "left"], ["X"] * 3, stream)
            self.check_worlds(edges, [], ["X"] * 3, stream)

    def test_incomplete_coverage_never_certifies_absence(self):
        edges = [edge("ab", "A", "B"), edge("cb", "C", "B")]
        result = path_bounds(edges, start="A", target="C", steps=["X", "X"])
        self.assertEqual(result["status"], "UNKNOWN")
        self.check_worlds(edges, [], ["X", "X"], complete=False)
        self.check_worlds(edges, [], ["X", "X"], complete=True)
        edges.append(edge("bc", "B", "C"))
        self.check_worlds(edges, [], ["X", "X"], complete=False)

    def test_invalid_query_cannot_become_a_negative_answer(self):
        edges = [edge("ab", "A", "B"), edge("bc", "B", "C")]
        for steps, ids in [([], []), (["X", "X"], ["missing"])]:
            with self.assertRaises(ValueError):
                path_bounds(edges, start="A", target="C", steps=steps,
                            uncertain_edge_ids=ids, complete=True)
