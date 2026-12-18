"""Conservative existence checks on a normalized Axis X graph.

A walk follows the exact relation sequence and may revisit a node. The only
history that changes its possible continuations is the first bound stream.
"""
from __future__ import annotations

from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from typing import Any, Iterable

State = tuple[str, str]  # vertex and bound stream; "" is still unbound
Index = dict[tuple[str, str], dict[str, list[tuple[str, str]]]]
MAX_STEPS = 32
MAX_VISITS = 500_000


def acyclic_upper_bound(arcs: Iterable[tuple[str, str]]) -> bool:
    """True certifies no directed cycle in *any* subgraph of these arcs."""
    order = TopologicalSorter()
    for src, dst in arcs:
        order.add(dst, src)
    try:
        order.prepare()
    except CycleError:
        return False
    return True


def _search(index: Index, start: State, target: str, steps: list[str],
            optional: set[str], *, optimistic: bool) -> tuple[list[str], set[str]]:
    # One representative prefix per state is enough for an existence witness.
    # For the upper bound retain incoming transitions, not every possible path.
    frontier = {start: []}
    layers = []
    visits = 0
    for kind in steps:
        reached = {}
        transitions = []
        for state, prefix in frontier.items():
            src, stream = state
            lanes = index.get((src, kind), {})
            # At a shared intermediary, avoid scanning every other stream
            # once per incoming payment. Unscoped edges remain available.
            for lane in (("", stream) if stream else lanes):
                for eid, dst in lanes.get(lane, ()):
                    visits += 1
                    if visits > MAX_VISITS:
                        raise ValueError("Path search budget exceeded. Narrow the steps or stream.")
                    if not optimistic and eid in optional:
                        continue
                    successor = (dst, stream or lane)
                    if successor not in reached:
                        reached[successor] = prefix + [eid]
                    if optimistic:
                        transitions.append((state, successor, eid))
        if not reached:
            return [], set()
        if optimistic:
            layers.append(transitions)
        frontier = reached

    witness = next((p for (v, _), p in frontier.items() if v == target), [])
    residual = set()
    if optimistic and witness:
        # A transition is relevant exactly when it has both a matching prefix
        # and a matching suffix. Include ties and parallel edges.
        live = {s for s in frontier if s[0] == target}
        for transitions in reversed(layers):
            parents = set()
            for src, dst, eid in transitions:
                if dst in live:
                    parents.add(src)
                    if eid in optional:
                        residual.add(eid)
            live = parents
    return witness, residual


def path_bounds(
    edges: Iterable[dict[str, Any]], *, start: str, target: str, steps: list[str],
    uncertain_edge_ids: Iterable[str] = (), stream_id: str = "", complete: bool = False,
) -> dict[str, Any]:
    """Bound a fixed walk over known and optional enabled edges.

    Every admissible interpretation must contain the certain edges. Only set
    complete when the supplied upper graph covers all relevant possibilities.
    UNKNOWN never asserts that a walk combining optional edges is realizable.
    """
    def valid(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    if not valid(start) or not valid(target) or not isinstance(stream_id, str):
        raise ValueError("Expected start and target IDs and a string stream_id.")
    if type(complete) is not bool:
        raise ValueError("complete must be a boolean.")
    if not isinstance(steps, (list, tuple)) or not 1 <= len(steps) <= MAX_STEPS or not all(map(valid, steps)):
        raise ValueError(f"Provide 1 to {MAX_STEPS} ordered relationship types.")
    if not isinstance(uncertain_edge_ids, (list, tuple, set, frozenset)) or not all(map(valid, uncertain_edge_ids)):
        raise ValueError("uncertain_edge_ids must be a collection of edge IDs.")
    optional = set(uncertain_edge_ids)
    wanted = set(steps)
    index: Index = defaultdict(lambda: defaultdict(list))
    seen = set()
    relevant_optional = False
    for edge in edges:
        if not isinstance(edge, dict) or not all(valid(edge.get(k)) for k in ("id", "from", "to", "type")):
            raise ValueError("Edges need id, from, to and type.")
        eid, lane = edge["id"], edge.get("stream_id", "")
        if eid in seen or not isinstance(lane, str) or type(edge.get("enabled", True)) is not bool:
            raise ValueError("Duplicate edge ID, invalid stream_id or non-boolean enabled.")
        seen.add(eid)
        if not edge.get("enabled", True) or edge["type"] not in wanted:
            continue
        if stream_id and lane and lane != stream_id:
            continue
        index[edge["from"], edge["type"]][lane].append((eid, edge["to"]))
        relevant_optional |= eid in optional
    if optional - seen:
        raise ValueError(f"Unknown uncertain edge ID: {min(optional - seen)}")

    initial = (start, stream_id)
    witness, _ = _search(index, initial, target, steps, optional, optimistic=False)
    residual: set[str] = set()
    if witness:
        status, reason = "REACHABLE", "A path exists using only certain edges."
    else:
        if relevant_optional:
            _, residual = _search(index, initial, target, steps, optional, optimistic=True)
        if residual:
            status, reason = "UNKNOWN", "Only possible paths remain. Review the listed edges together."
        elif not complete:
            status, reason = "UNKNOWN", "No recorded path. Coverage is incomplete."
        else:
            status, reason = "UNREACHABLE", "No path even with all optional edges in this complete scope."
    return dict(status=status, lower=bool(witness), upper=status != "UNREACHABLE",
                witness=witness, residual_edge_ids=sorted(residual), reason=reason,
                complete=complete)
