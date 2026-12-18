# -*- coding: utf-8 -*-
"""Orthogonal State-Transition (.rl) Engine for StructMem on Neo4j Relate.

Separates two orthogonal graph axes into independent portable `.rl` files:
  - Axis X (`flow.rl`): live-authored or contract-extracted instance / funding-flow /
    state-transition graph (`Entity`, `PaymentStream`, `StateNode`, typed edges,
    counterfactual edge toggles, and per-stream evidence transitions).
  - Axis Y (`rules.rl`): domain mechanism & evolution-rule pack (`Mechanism`,
    `EVOLVES_TO`, `CONFUSABLE_WITH`), never mutated by single-case evidence.

Orthogonal projection (`Flow.rl ⊗ Rules.rl`) computes an independent state machine
for every `(InstanceUnit × RuleEdge)` cell, detects cross-contract entity cycles via
native Relate Cypher `*2..6`, derives composite multi-hop product transitions
(`PRODUCT_TRANSITION`), exports separate (`flow.rl`, `rules.rl`) or composite
(`product.rl`) Neo4j Relate files, imports `.rl` files back live, and emits a 3D
sphere fiber-bundle overlay (`sphere_overlay`) for bidirectional UI linkage.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

import relate

from structmem.entity_graph import extract_entity_relations
from structmem.reachability import acyclic_upper_bound, path_bounds as bound_path
from structmem.evolution import (
    CONFIRMED,
    PENDING,
    REFUTED,
    REVIEWER_CONFLICT,
    _AMBIGUOUS_SCOPE,
    check_edges,
)
from structmem.store import RelateMemoryStore
from structmem.vectors import tokenize_stems

MANIFEST_SCHEMA_VERSION = "1.0"
FLOW_EDGE_TYPES = frozenset({
    "PAYS",
    "SUBCONTRACTS_TO",
    "SWEEPS_CASH_TO",
    "CONTROLS",
    "OWES_REFUND",
    "TRANSITIONS_TO",
})
CYCLE_EDGE_TYPES = frozenset({"PAYS", "SUBCONTRACTS_TO", "SWEEPS_CASH_TO"})
NODE_KINDS = frozenset({"Entity", "Stream", "State"})
EVIDENCE_STATUSES = frozenset({"confirmed", "refuted"})

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:/\-]{1,80}$")
_CUSTOM_REL_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,40}$")
_UNRECOGNIZED_SIGNAL_RE = re.compile(
    r"(?:\b(?:subcontract\w*|outsource\w*|cash\s+sweep|sweep\w*|pool(?:ing)?|escrow|refund\w*|guarantee|letter\s+of\s+credit|standby|assign\w*|affiliate)\b|"
    r"转包|分包|外包|归集|回流|资金池|保函|退款|信用证|代收|关联方)",
    re.I,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_id(value: str, fallback: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return fallback
    cleaned = re.sub(r"[^A-Za-z0-9_.:/\-]", "_", raw)[:80]
    return cleaned or fallback


def _canonical_cycle(nodes: list[str]) -> tuple[str, ...]:
    core = nodes[:-1] if len(nodes) > 1 and nodes[0] == nodes[-1] else list(nodes)
    if not core:
        return ()
    best = min(range(len(core)), key=lambda i: core[i:] + core[:i])
    return tuple(core[best:] + core[:best])


def _is_elementary(nodes: list[str]) -> bool:
    if len(nodes) < 3 or nodes[0] != nodes[-1]:
        return False
    core = nodes[:-1]
    return len(set(core)) == len(core)


def _default_ui_schema(
    graph_role: str,
    edge_types: list[str] | set[str] | tuple[str, ...] = (),
    custom_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Schema-driven UI field metadata stored in :GraphManifest so external .rl graphs stay domain-neutral."""
    is_generic = graph_role in ("generic_external_graph", "transposed_rules_to_flow")
    if is_generic:
        schema: dict[str, Any] = {
            "node_id_placeholder": "[Node ID]",
            "node_field_1": "Attr 1",
            "node_field_1_placeholder": "[Attr 1]",
            "node_field_2": "Attr 2",
            "node_field_2_placeholder": "[Attr 2]",
            "relation_placeholder": "[Relation]",
            "doc_label": "Source ID",
            "doc_placeholder": "[Source ID]",
            "stream_label": "Group / Lane",
            "stream_placeholder": "[Group / Lane]",
            "quote_label": "Edge Note / Trigger",
            "quote_placeholder": "[Edge Note / Trigger]",
        }
    else:
        schema = {
            "node_id_placeholder": "[Node ID, e.g. C4]",
            "node_field_1": "Amount",
            "node_field_1_placeholder": "[Amount, e.g. $12,000]",
            "node_field_2": "Period",
            "node_field_2_placeholder": "[Period, e.g. May]",
            "relation_placeholder": "[Relation, e.g. PAYS]",
            "doc_label": "Doc ID",
            "doc_placeholder": "[Doc ID]",
            "stream_label": "Stream ID",
            "stream_placeholder": "[Stream ID, e.g. C1]",
            "quote_label": "Verbatim Quote",
            "quote_placeholder": "[Verbatim Quote / Trigger]",
        }
    if isinstance(custom_schema, dict):
        for k in list(schema.keys()):
            val = custom_schema.get(k)
            if isinstance(val, str) and val.strip():
                schema[k] = val.strip()[:60]
    custom_rel_list = sorted({
        str(t).strip().upper()
        for t in edge_types
        if isinstance(t, str) and _CUSTOM_REL_RE.match(str(t).strip().upper()) and str(t).strip().upper() != "DISABLED_FLOW_EDGE"
    })
    std_rels = ["PAYS", "SUBCONTRACTS_TO", "SWEEPS_CASH_TO", "CONTROLS", "OWES_REFUND", "TRANSITIONS_TO"]
    if is_generic:
        ordered = list(dict.fromkeys([*custom_rel_list, *std_rels]))
    else:
        ordered = list(dict.fromkeys([*std_rels, *custom_rel_list]))
    if isinstance(custom_schema, dict) and isinstance(custom_schema.get("relation_types"), list):
        extra_custom = [
            str(t).strip().upper()
            for t in custom_schema["relation_types"]
            if isinstance(t, str) and _CUSTOM_REL_RE.match(str(t).strip().upper()) and str(t).strip().upper() != "DISABLED_FLOW_EDGE"
        ]
        ordered = list(dict.fromkeys([*extra_custom, *ordered]))
    schema["relation_types"] = ordered
    return schema


# ---------------------------------------------------------------------------
# Built-in presets for live authoring & immediate verification
# ---------------------------------------------------------------------------

def preset_multistream_dispatch() -> dict[str, Any]:
    """Exact A -> B -> C1/C2/C3 -> E -> D1/D2 multi-stream case (no false cross-stream pruning)."""
    return {
        "name": "Multi-Stream Dispatch (C1 / C2 / C3)",
        "description": (
            "Group A subsidiary B pays three labor-dispatch streams (C1 $12k Mar -> D1, "
            "C2 $12k Mar -> D2, C3 $8k Apr -> D1) via intermediary E. "
            "Refuting B17b on C1 must prune ONLY (C1, B17b) while keeping C2 and C3 open."
        ),
        "nodes": [
            {"id": "A", "label": "Group A (Parent)", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "B", "label": "Subsidiary B (Payer)", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "E", "label": "Intermediary E (Dispatch Sub)", "kind": "Entity", "anchor_mechanism": "B17b"},
            {"id": "D1", "label": "Branch D1 (Ultimate Payee)", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "D2", "label": "Branch D2 (Ultimate Payee)", "kind": "Entity", "anchor_mechanism": "B37a"},
            {
                "id": "C1",
                "label": "C1 · Mar $12,000 → E → D1",
                "kind": "Stream",
                "amount": "$12,000",
                "period": "Mar",
                "anchor_mechanism": "B37a",
                "route": "B → E → D1",
            },
            {
                "id": "C2",
                "label": "C2 · Mar $12,000 → E → D2",
                "kind": "Stream",
                "amount": "$12,000",
                "period": "Mar",
                "anchor_mechanism": "B37a",
                "route": "B → E → D2",
            },
            {
                "id": "C3",
                "label": "C3 · Apr $8,000 → E → D1",
                "kind": "Stream",
                "amount": "$8,000",
                "period": "Apr",
                "anchor_mechanism": "B37a",
                "route": "B → E → D1",
            },
        ],
        "edges": [
            {"id": "e1", "from": "A", "to": "B", "type": "CONTROLS", "doc_id": "msa-01", "quote": "B is a wholly owned subsidiary of Group A.", "enabled": True},
            {"id": "e2", "from": "B", "to": "E", "type": "PAYS", "stream_id": "C1", "doc_id": "batch-mar-1", "quote": "C1 ($12,000, Mar) paid by B through E dispatch sub to D1.", "enabled": True},
            {"id": "e3", "from": "E", "to": "D1", "type": "PAYS", "stream_id": "C1", "doc_id": "batch-mar-1", "quote": "E forwards C1 ($12,000, Mar) to D1.", "enabled": True},
            {"id": "e4", "from": "B", "to": "E", "type": "PAYS", "stream_id": "C2", "doc_id": "batch-mar-2", "quote": "C2 ($12,000, Mar) paid by B through E dispatch sub to D2.", "enabled": True},
            {"id": "e5", "from": "E", "to": "D2", "type": "PAYS", "stream_id": "C2", "doc_id": "batch-mar-2", "quote": "E forwards C2 ($12,000, Mar) to D2.", "enabled": True},
            {"id": "e6", "from": "B", "to": "E", "type": "PAYS", "stream_id": "C3", "doc_id": "batch-apr-1", "quote": "C3 ($8,000, Apr) paid by B through E dispatch sub to D1.", "enabled": True},
            {"id": "e7", "from": "E", "to": "D1", "type": "PAYS", "stream_id": "C3", "doc_id": "batch-apr-1", "quote": "E forwards C3 ($8,000, Apr) to D1.", "enabled": True},
        ],
        "evidence": [
            {
                "id": "ev-c1-refute",
                "unit_id": "C1",
                "condition_id": "nominal_counterparty_controls_nothing",
                "criterion_id": "",
                "status": "refuted",
                "quote": "For C1 only, Subsidiary B holds direct signatory authority and account mandate over the C1 refund escrow.",
                "scope_mode": "explicit",
            },
        ],
    }


def preset_cross_contract_loop() -> dict[str, Any]:
    """3-document cross-contract subcontracting & cash-sweep cycle (toggle Doc3 to test counterfactual)."""
    return {
        "name": "3-Doc Cross-Contract Cash-Sweep Loop",
        "description": (
            "Doc 1: Buyer pays Prime Contractor. Doc 2: Prime subcontracts to Field Sub. "
            "Doc 3: Treasury agreement sweeps Field Sub receipts back into Buyer Holdings. "
            "Toggle edge e3 (SWEEPS_CASH_TO) OFF to watch Relate Cypher *2..6 drop cycles from 1 to 0."
        ),
        "nodes": [
            {"id": "BuyerHoldings", "label": "Buyer Holdings Ltd", "kind": "Entity", "anchor_mechanism": "B38"},
            {"id": "PrimeCo", "label": "Prime Contractor Co", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "FieldSub", "label": "Field Subcontractor LLC", "kind": "Entity", "anchor_mechanism": "B17b"},
            {
                "id": "S1",
                "label": "S1 · Supply Advance ($2.4M)",
                "kind": "Stream",
                "amount": "$2,400,000",
                "period": "Q1",
                "anchor_mechanism": "B37a",
                "route": "BuyerHoldings → PrimeCo → FieldSub → BuyerHoldings",
            },
        ],
        "edges": [
            {
                "id": "e1",
                "from": "BuyerHoldings",
                "to": "PrimeCo",
                "type": "PAYS",
                "stream_id": "S1",
                "doc_id": "doc1-supply",
                "quote": "Buyer Holdings Ltd shall pay $2,400,000 advance to Prime Contractor Co.",
                "enabled": True,
            },
            {
                "id": "e2",
                "from": "PrimeCo",
                "to": "FieldSub",
                "type": "SUBCONTRACTS_TO",
                "stream_id": "S1",
                "doc_id": "doc2-subcontract",
                "quote": "Prime Contractor Co subcontracts 100% of field delivery to Field Subcontractor LLC.",
                "enabled": True,
            },
            {
                "id": "e3",
                "from": "FieldSub",
                "to": "BuyerHoldings",
                "type": "SWEEPS_CASH_TO",
                "stream_id": "S1",
                "doc_id": "doc3-treasury-sweep",
                "quote": "All receivables collected by Field Subcontractor LLC are swept daily into Buyer Holdings Ltd master treasury.",
                "enabled": True,
            },
        ],
        "evidence": [],
    }


def preset_back_and_forth_outsourcing() -> dict[str, Any]:
    """Back-and-forth subcontracting loop + finite-state workflow transition chain."""
    return {
        "name": "Back-and-Forth Subcontracting & State Transitions",
        "description": (
            "Circular subcontracting A -> B -> C -> A paired with an explicit payment-escrow "
            "state machine (ADVANCE_PAID -> SUBCONTRACTED -> CASH_SWEPT -> RECOVERY_BLOCKED)."
        ),
        "nodes": [
            {"id": "Alpha", "label": "Alpha Corp", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "Beta", "label": "Beta Ops", "kind": "Entity", "anchor_mechanism": "B17b"},
            {"id": "Gamma", "label": "Gamma Shell", "kind": "Entity", "anchor_mechanism": "B38"},
            {"id": "ST_PAID", "label": "State: Advance Paid", "kind": "State", "anchor_mechanism": "B37a"},
            {"id": "ST_SUB", "label": "State: Re-Subcontracted", "kind": "State", "anchor_mechanism": "B17b"},
            {"id": "ST_LOOP", "label": "State: Circular Liability", "kind": "State", "anchor_mechanism": "B38"},
        ],
        "edges": [
            {"id": "s1", "from": "Alpha", "to": "Beta", "type": "SUBCONTRACTS_TO", "doc_id": "sub-1", "quote": "Alpha subcontracts core module delivery to Beta Ops.", "enabled": True},
            {"id": "s2", "from": "Beta", "to": "Gamma", "type": "SUBCONTRACTS_TO", "doc_id": "sub-2", "quote": "Beta Ops re-subcontracts module work to Gamma Shell.", "enabled": True},
            {"id": "s3", "from": "Gamma", "to": "Alpha", "type": "SUBCONTRACTS_TO", "doc_id": "sub-3", "quote": "Gamma Shell outsources verification back to Alpha Corp.", "enabled": True},
            {"id": "t1", "from": "ST_PAID", "to": "ST_SUB", "type": "TRANSITIONS_TO", "doc_id": "fsm", "quote": "Advance released before subcontractor lock-in.", "enabled": True},
            {"id": "t2", "from": "ST_SUB", "to": "ST_LOOP", "type": "TRANSITIONS_TO", "doc_id": "fsm", "quote": "Circular subcontract closes back onto Alpha.", "enabled": True},
        ],
        "evidence": [],
    }


def preset_figure8_dual_loop() -> dict[str, Any]:
    """Overlapping figure-8 dual cycles sharing hub Beta: tests independent cycle pruning vs hub broadcast."""
    return {
        "name": "Figure-8 Dual-Loop Overlap (Shared Hub Beta)",
        "description": (
            "Two overlapping elementary cycles sharing hub Beta: "
            "Left loop (Alpha -> Beta -> Gamma -> Alpha circular subcontract) and "
            "Right loop (Beta -> Delta -> Epsilon -> Beta cash-sweep). "
            "Native Relate Cypher splits them into 2 orthogonal cycle rows; "
            "pruning one loop never prunes the other, while hub Beta broadcast propagates to BOTH."
        ),
        "nodes": [
            {"id": "Alpha", "label": "Alpha Corp", "kind": "Entity", "anchor_mechanism": "B37a"},
            {"id": "Beta", "label": "Beta Hub Ops", "kind": "Entity", "anchor_mechanism": "B38"},
            {"id": "Gamma", "label": "Gamma Shell", "kind": "Entity", "anchor_mechanism": "B17b"},
            {"id": "Delta", "label": "Delta Sub", "kind": "Entity", "anchor_mechanism": "B17b"},
            {"id": "Epsilon", "label": "Epsilon Clearing", "kind": "Entity", "anchor_mechanism": "B38"},
        ],
        "edges": [
            {"id": "f1", "from": "Alpha", "to": "Beta", "type": "SUBCONTRACTS_TO", "doc_id": "loop1-a", "quote": "Alpha Corp subcontracts module assembly to Beta Hub Ops.", "enabled": True},
            {"id": "f2", "from": "Beta", "to": "Gamma", "type": "SUBCONTRACTS_TO", "doc_id": "loop1-b", "quote": "Beta Hub Ops subcontracts module assembly to Gamma Shell.", "enabled": True},
            {"id": "f3", "from": "Gamma", "to": "Alpha", "type": "SUBCONTRACTS_TO", "doc_id": "loop1-c", "quote": "Gamma Shell subcontracts QA back to Alpha Corp.", "enabled": True},
            {"id": "f4", "from": "Beta", "to": "Delta", "type": "SUBCONTRACTS_TO", "doc_id": "loop2-a", "quote": "Beta Hub Ops subcontracts field delivery to Delta Sub.", "enabled": True},
            {"id": "f5", "from": "Delta", "to": "Epsilon", "type": "PAYS", "doc_id": "loop2-b", "quote": "Delta Sub pays settlement advances to Epsilon Clearing.", "enabled": True},
            {"id": "f6", "from": "Epsilon", "to": "Beta", "type": "SWEEPS_CASH_TO", "doc_id": "loop2-c", "quote": "Epsilon Clearing sweeps cash receipts back to Beta Hub Ops.", "enabled": True},
        ],
        "evidence": [],
    }


def preset_blank() -> dict[str, Any]:
    return {
        "name": "Blank State-Transition Graph",
        "description": "Start from scratch: add Entity, Stream, or State nodes and directed transitions.",
        "nodes": [],
        "edges": [],
        "evidence": [],
    }


PRESETS: dict[str, Any] = {
    "multistream": preset_multistream_dispatch,
    "cross-loop": preset_cross_contract_loop,
    "subcontract-fsm": preset_back_and_forth_outsourcing,
    "figure8": preset_figure8_dual_loop,
    "blank": preset_blank,
}


# ---------------------------------------------------------------------------
# Axis X: Live State-Transition Graph backed by a real Relate `.rl` database
# ---------------------------------------------------------------------------

class StateFlowWorkbench:
    """In-memory or file-backed Neo4j Relate State-Transition Graph (Axis X)."""

    def __init__(self, initial: dict[str, Any] | None = None):
        raw = preset_multistream_dispatch() if initial is None else initial
        self._state: dict[str, Any] = self._normalize_state(raw)

    @staticmethod
    def _normalize_state(raw: dict[str, Any]) -> dict[str, Any]:
        nodes: list[dict[str, Any]] = []
        seen_nodes: set[str] = set()
        for idx, n in enumerate(raw.get("nodes") or [], 1):
            if not isinstance(n, dict):
                continue
            nid = _clean_id(n.get("id", ""), f"N{idx}")
            if nid in seen_nodes:
                continue
            seen_nodes.add(nid)
            kind = str(n.get("kind") or "Entity").strip()
            if kind not in NODE_KINDS:
                kind = "Entity"
            nodes.append({
                "id": nid,
                "label": str(n.get("label") or nid).strip(),
                "kind": kind,
                "amount": str(n.get("amount") or "").strip(),
                "period": str(n.get("period") or "").strip(),
                "route": str(n.get("route") or "").strip(),
                "anchor_mechanism": str(n.get("anchor_mechanism") or "B37a").strip() or "B37a",
            })

        edges: list[dict[str, Any]] = []
        seen_edges: set[str] = set()
        custom_edge_types: set[str] = set()
        for idx, e in enumerate(raw.get("edges") or [], 1):
            if not isinstance(e, dict):
                continue
            src = _clean_id(e.get("from", ""), "")
            dst = _clean_id(e.get("to", ""), "")
            if not src or not dst or src not in seen_nodes or dst not in seen_nodes:
                continue
            etype_raw = re.sub(r"[^A-Za-z0-9_]", "_", str(e.get("type") or "PAYS").strip().upper())
            if etype_raw in FLOW_EDGE_TYPES:
                etype = etype_raw
            elif _CUSTOM_REL_RE.match(etype_raw) and etype_raw != "DISABLED_FLOW_EDGE":
                etype = etype_raw
                custom_edge_types.add(etype)
            else:
                etype = "PAYS"
            eid = _clean_id(e.get("id", ""), f"e{idx}")
            while eid in seen_edges:
                eid = f"{eid}_{idx}"
            seen_edges.add(eid)
            edges.append({
                "id": eid,
                "from": src,
                "to": dst,
                "type": etype,
                "stream_id": str(e.get("stream_id") or "").strip(),
                "doc_id": str(e.get("doc_id") or "live").strip(),
                "quote": str(e.get("quote") or "").strip(),
                "enabled": bool(e.get("enabled", True)),
            })

        evidence: list[dict[str, Any]] = []
        seen_ev: set[str] = set()
        for idx, ev in enumerate(raw.get("evidence") or [], 1):
            if not isinstance(ev, dict):
                continue
            cid = str(ev.get("condition_id") or "").strip()
            status = str(ev.get("status") or "").strip().lower()
            if not cid or status not in EVIDENCE_STATUSES:
                continue
            ev_id = _clean_id(ev.get("id", ""), f"ev{idx}")
            while ev_id in seen_ev:
                ev_id = f"{ev_id}_{idx}"
            seen_ev.add(ev_id)
            evidence.append({
                "id": ev_id,
                "unit_id": str(ev.get("unit_id") or "").strip(),
                "condition_id": cid,
                "criterion_id": str(ev.get("criterion_id") or "").strip(),
                "status": status,
                "quote": str(ev.get("quote") or "").strip(),
                "scope_mode": str(ev.get("scope_mode") or ("explicit" if ev.get("unit_id") else "unscoped")).strip(),
            })

        unrec_edges = sorted(set(raw.get("unrecognized_edge_types") or ()) | custom_edge_types)
        role = str(raw.get("graph_role") or "state_flow").strip()
        raw_ui_schema = raw.get("ui_schema") if isinstance(raw.get("ui_schema"), dict) else None
        return {
            "name": str(raw.get("name") or "Live State-Transition Graph").strip(),
            "description": str(raw.get("description") or "").strip(),
            "graph_role": role,
            "updated_at": str(raw.get("updated_at") or _utc_now()),
            "nodes": nodes,
            "edges": edges,
            "evidence": evidence,
            "unrecognized_labels": sorted(set(str(x) for x in (raw.get("unrecognized_labels") or ()) if x)),
            "unrecognized_edge_types": unrec_edges,
            "manifest_warnings": list(raw.get("manifest_warnings") or []),
            "unmapped_text_spans": list(raw.get("unmapped_text_spans") or []),
            "ui_schema": _default_ui_schema(role, unrec_edges, raw_ui_schema),
        }

    def snapshot(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._state))

    def path_bounds(
        self, *, start: str, target: str, steps: list[str],
        uncertain_edge_ids: list[str] | tuple[str, ...] = (),
        stream_id: str = "", complete: bool = False,
    ) -> dict[str, Any]:
        """Check the current normalized flow without projecting or changing it."""
        state = self._state
        nodes = {n["id"] for n in state["nodes"]}
        if not all(isinstance(v, str) and v in nodes for v in (start, target)):
            raise ValueError("Select existing start and target node IDs.")
        return bound_path(state["edges"], start=start, target=target, steps=steps,
                          uncertain_edge_ids=uncertain_edge_ids,
                          stream_id=stream_id, complete=complete)

    def load_preset(self, preset_id: str) -> dict[str, Any]:
        if preset_id not in PRESETS:
            raise ValueError(f"Unknown preset: {preset_id}")
        self._state = self._normalize_state(PRESETS[preset_id]())
        return self.snapshot()

    def load_state(self, state: dict[str, Any]) -> dict[str, Any]:
        self._state = self._normalize_state(state)
        return self.snapshot()

    def load_from_contract_review(self, review: dict[str, Any], contract_text: str = "") -> dict[str, Any]:
        """Convert a contract review result (`review_prepayment`) directly into a live Axis X `flow.rl` graph."""
        facts = review.get("facts") or {}
        streams_in = review.get("payment_streams") or []
        assessment = str(review.get("assessment") or "insufficient")
        match_title = str((review.get("match") or {}).get("title") or assessment)

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        entity_id_by_name: dict[str, str] = {}

        def _ensure_entity(raw_name: str, default_anchor: str = "B37a") -> str:
            label = str(raw_name or "").strip()
            if not label:
                return ""
            key = label.casefold()
            if key in entity_id_by_name:
                return entity_id_by_name[key]
            # Build readable compact node ID (<= 22 chars)
            tokens = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{1,6}", label)
            base = "_".join(tokens[:3])[:22] or f"E{len(entity_id_by_name) + 1}"
            eid = _clean_id(base, f"E{len(entity_id_by_name) + 1}")
            existing = {n["id"] for n in nodes}
            suffix = 2
            while eid in existing:
                eid = f"{base[:18]}_{suffix}"
                suffix += 1
            entity_id_by_name[key] = eid
            nodes.append({
                "id": eid,
                "label": label,
                "kind": "Entity",
                "anchor_mechanism": default_anchor,
            })
            return eid

        buyer_id = _ensure_entity("Buyer / Payer", "B37a")
        payee_fact = (facts.get("payment") or {}).get("value", "")
        refund_fact = (facts.get("refund") or {}).get("value", "")
        delivery_fact = (facts.get("delivery") or {}).get("value", "")
        if payee_fact:
            _ensure_entity(payee_fact, "B37a")
        if refund_fact:
            _ensure_entity(refund_fact, "B17b")
        if delivery_fact:
            _ensure_entity(delivery_fact, "B37a")

        edge_idx = 0
        seen_edge_keys: set[tuple[str, str, str, str]] = set()

        def _add_edge(src: str, dst: str, etype: str, stream_id: str, doc_id: str, quote: str) -> None:
            nonlocal edge_idx
            if not src or not dst or src == dst:
                return
            key = (src, dst, etype, stream_id)
            if key in seen_edge_keys:
                return
            seen_edge_keys.add(key)
            edge_idx += 1
            edges.append({
                "id": f"r{edge_idx}",
                "from": src,
                "to": dst,
                "type": etype,
                "stream_id": stream_id,
                "doc_id": doc_id,
                "quote": quote or f"{src} -[{etype}]-> {dst}",
                "enabled": True,
            })

        if streams_in:
            for idx, st in enumerate(streams_in, 1):
                sid = _clean_id(st.get("stream_ref") or st.get("stream_id") or f"S{idx}", f"S{idx}")
                if any(n["id"] == sid for n in nodes):
                    sid = f"S{idx}"
                anchor = str(st.get("target_mechanism") or "B37a").strip() or "B37a"
                if anchor == "B17b":
                    anchor = "B37a"  # Anchor at B37a so B37a -> B17b rule column evaluates cleanly
                payee = _ensure_entity(st.get("payment_recipient") or payee_fact, "B37a")
                obligor = _ensure_entity(st.get("refund_obligor") or refund_fact, "B17b")
                executor = _ensure_entity(st.get("refund_executor") or "", "B17b")
                sec_ben = _ensure_entity(st.get("security_beneficiary") or "", "B46")
                route_parts = [p for p in (buyer_id, payee, executor, obligor, sec_ben) if p]
                route = " → ".join(dict.fromkeys(route_parts))
                findings = st.get("findings") or []
                label = str(st.get("label") or f"{sid} · {st.get('stream_kind') or 'Payment stream'}")
                if findings:
                    label = f"{label} [{', '.join(findings)}]"
                nodes.append({
                    "id": sid,
                    "label": label,
                    "kind": "Stream",
                    "amount": "",
                    "period": str(st.get("stream_assessment") or assessment),
                    "route": route,
                    "anchor_mechanism": anchor,
                })
                q = (st.get("quotes") or [""])[0]
                if payee:
                    _add_edge(buyer_id, payee, "PAYS", sid, "contract-review", q)
                if executor and obligor and executor != obligor:
                    _add_edge(obligor, executor, "CONTROLS", sid, "contract-review", q)
                    _add_edge(executor, buyer_id, "OWES_REFUND", sid, "contract-review", q)
                elif obligor:
                    _add_edge(obligor, buyer_id, "OWES_REFUND", sid, "contract-review", q)
                if sec_ben:
                    _add_edge(buyer_id, sec_ben, "CONTROLS", sid, "contract-review", q)
        else:
            sid = "S1"
            payee = _ensure_entity(payee_fact, "B37a")
            obligor = _ensure_entity(refund_fact, "B17b")
            nodes.append({
                "id": sid,
                "label": f"S1 · Primary Contract Payment ({assessment})",
                "kind": "Stream",
                "period": assessment,
                "route": " → ".join(dict.fromkeys(p for p in (buyer_id, payee, obligor) if p)),
                "anchor_mechanism": "B37a",
            })
            if payee:
                _add_edge(buyer_id, payee, "PAYS", sid, "contract-review", (facts.get("payment") or {}).get("quote", ""))
            if obligor:
                _add_edge(obligor, buyer_id, "OWES_REFUND", sid, "contract-review", (facts.get("refund") or {}).get("quote", ""))

        # Pull any additional inter-entity relations (SUBCONTRACTS_TO / SWEEPS_CASH_TO / CONTROLS) from contract text
        if contract_text and contract_text.strip():
            for rel in extract_entity_relations(contract_text):
                src = _ensure_entity(rel["source"], "B37a")
                dst = _ensure_entity(rel["target"], "B17b")
                _add_edge(src, dst, rel["rel"], "", "contract-text", rel["quote"])

        warn_codes = [w.get("code") or w.get("kind") for w in (review.get("structural_warnings") or []) if w.get("code") or w.get("kind")]
        desc = (
            f"Imported from Contract Review ({assessment}: {match_title}) · "
            f"{sum(1 for n in nodes if n['kind'] == 'Stream')} stream(s)"
            + (f" · warnings: {', '.join(warn_codes)}" if warn_codes else "")
        )
        return self.load_state({
            "name": f"Contract Review → flow.rl ({assessment})",
            "description": desc,
            "nodes": nodes,
            "edges": edges,
            "evidence": [],
        })

    def load_from_documents(
        self,
        documents: list[dict[str, Any]],
        *,
        name: str = "Multi-Document Extracted flow.rl",
        llm: Any = None,
    ) -> dict[str, Any]:
        """Extract inter-entity relations from multiple raw contract texts directly into Axis X `flow.rl`."""
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        entity_id_by_key: dict[str, str] = {}
        seen_edge_keys: set[tuple[str, str, str, str]] = set()

        def _ensure_entity(raw_key: str, raw_label: str) -> str:
            key = (raw_key or raw_label).strip().casefold()
            if not key:
                return ""
            if key in entity_id_by_key:
                return entity_id_by_key[key]
            tokens = re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{1,6}", raw_label)
            base = "_".join(tokens[:3])[:22] or f"E{len(entity_id_by_key) + 1}"
            eid = _clean_id(base, f"E{len(entity_id_by_key) + 1}")
            existing = {n["id"] for n in nodes}
            suffix = 2
            while eid in existing:
                eid = f"{base[:18]}_{suffix}"
                suffix += 1
            entity_id_by_key[key] = eid
            nodes.append({
                "id": eid,
                "label": raw_label.strip() or eid,
                "kind": "Entity",
                "anchor_mechanism": "B37a",
            })
            return eid

        doc_ids: list[str] = []
        unmapped_spans: list[dict[str, str]] = []
        for idx, doc in enumerate(documents, 1):
            if not isinstance(doc, dict):
                continue
            doc_id = str(doc.get("doc_id") or f"doc-{idx}").strip()
            text = str(doc.get("text") or "").strip()
            if not text:
                continue
            doc_ids.append(doc_id)
            extracted_quotes: list[str] = []
            for rel in extract_entity_relations(text, llm=llm):
                src = _ensure_entity(rel["source_key"], rel["source"])
                dst = _ensure_entity(rel["target_key"], rel["target"])
                if not src or not dst or src == dst:
                    continue
                ek = (src, dst, rel["rel"], doc_id)
                if ek in seen_edge_keys:
                    continue
                seen_edge_keys.add(ek)
                extracted_quotes.append(rel["quote"])
                edges.append({
                    "id": f"d{len(edges) + 1}",
                    "from": src,
                    "to": dst,
                    "type": rel["rel"],
                    "stream_id": "",
                    "doc_id": doc_id,
                    "quote": rel["quote"],
                    "enabled": True,
                })
            # Unrecognized-signal radar: flag high-signal sentences that were written in text but parsed into 0 edges
            for seg in re.split(r"[\n。！？;；]+|(?<=[.!?])\s+", text):
                clause = seg.strip()
                if len(clause) < 12 or not _UNRECOGNIZED_SIGNAL_RE.search(clause):
                    continue
                if any(clause in q or q in clause for q in extracted_quotes):
                    continue
                unmapped_spans.append({
                    "doc_id": doc_id,
                    "quote": clause[:220],
                    "reason": "Contains high-risk domain wording but no directed relation edge was extracted; review or add edge manually / enable BYOK LLM.",
                })

        return self.load_state({
            "name": name,
            "description": (
                f"Auto-extracted from {len(doc_ids)} raw contract document(s) ({', '.join(doc_ids)}): "
                f"{len(nodes)} entities, {len(edges)} directed relations."
            ),
            "nodes": nodes,
            "edges": edges,
            "evidence": [],
            "unmapped_text_spans": unmapped_spans,
        })

    def upsert_node(self, payload: dict[str, Any]) -> dict[str, Any]:
        nid = _clean_id(payload.get("id", ""), "")
        if not nid:
            raise ValueError("Node id is required.")
        kind = str(payload.get("kind") or "Entity").strip()
        if kind not in NODE_KINDS:
            raise ValueError(f"Unsupported node kind: {kind}")
        node = {
            "id": nid,
            "label": str(payload.get("label") or nid).strip(),
            "kind": kind,
            "amount": str(payload.get("amount") or "").strip(),
            "period": str(payload.get("period") or "").strip(),
            "route": str(payload.get("route") or "").strip(),
            "anchor_mechanism": str(payload.get("anchor_mechanism") or "B37a").strip() or "B37a",
        }
        nodes = [n for n in self._state["nodes"] if n["id"] != nid]
        nodes.append(node)
        self._state["nodes"] = nodes
        self._state["updated_at"] = _utc_now()
        return node

    def delete_node(self, node_id: str) -> bool:
        before = len(self._state["nodes"])
        self._state["nodes"] = [n for n in self._state["nodes"] if n["id"] != node_id]
        self._state["edges"] = [e for e in self._state["edges"] if e["from"] != node_id and e["to"] != node_id]
        self._state["evidence"] = [ev for ev in self._state["evidence"] if ev["unit_id"] != node_id]
        self._state["updated_at"] = _utc_now()
        return len(self._state["nodes"]) < before

    def upsert_edge(self, payload: dict[str, Any]) -> dict[str, Any]:
        src = _clean_id(payload.get("from", ""), "")
        dst = _clean_id(payload.get("to", ""), "")
        node_ids = {n["id"] for n in self._state["nodes"]}
        if src not in node_ids or dst not in node_ids:
            raise ValueError("Both 'from' and 'to' must reference existing nodes.")
        raw_type = str(payload.get("type") or "").strip()
        if not raw_type or (raw_type.startswith("[") and raw_type.endswith("]")):
            raise ValueError("Relation type is required (pick from list or enter an uppercase name, e.g. PAYS, CALLS, LINKS_TO).")
        etype = re.sub(r"[^A-Za-z0-9_]", "_", raw_type.upper())
        if etype not in FLOW_EDGE_TYPES:
            if not _CUSTOM_REL_RE.match(etype) or etype == "DISABLED_FLOW_EDGE":
                raise ValueError(
                    f"Unsupported edge type: {etype} (use uppercase letters/digits/underscores, e.g. PAYS or CALLS)."
                )
            unrec = sorted(set(self._state.get("unrecognized_edge_types") or ()) | {etype})
            self._state["unrecognized_edge_types"] = unrec
            self._state["ui_schema"] = _default_ui_schema(
                self._state.get("graph_role") or "state_flow",
                unrec,
                self._state.get("ui_schema"),
            )
        eid = _clean_id(payload.get("id", ""), f"e{len(self._state['edges']) + 1}")
        edge = {
            "id": eid,
            "from": src,
            "to": dst,
            "type": etype,
            "stream_id": str(payload.get("stream_id") or "").strip(),
            "doc_id": str(payload.get("doc_id") or "live").strip(),
            "quote": str(payload.get("quote") or f"{src} -[{etype}]-> {dst}").strip(),
            "enabled": bool(payload.get("enabled", True)),
        }
        edges = [e for e in self._state["edges"] if e["id"] != eid]
        edges.append(edge)
        self._state["edges"] = edges
        self._state["updated_at"] = _utc_now()
        return edge

    def toggle_edge(self, edge_id: str, enabled: bool | None = None) -> dict[str, Any]:
        for edge in self._state["edges"]:
            if edge["id"] == edge_id:
                edge["enabled"] = (not edge["enabled"]) if enabled is None else bool(enabled)
                self._state["updated_at"] = _utc_now()
                return dict(edge)
        raise ValueError(f"Unknown edge id: {edge_id}")

    def delete_edge(self, edge_id: str) -> bool:
        before = len(self._state["edges"])
        self._state["edges"] = [e for e in self._state["edges"] if e["id"] != edge_id]
        self._state["updated_at"] = _utc_now()
        return len(self._state["edges"]) < before

    def add_evidence(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = str(payload.get("condition_id") or "").strip()
        status = str(payload.get("status") or "").strip().lower()
        quote = str(payload.get("quote") or "").strip()
        if not cid:
            raise ValueError("condition_id is required.")
        if status not in EVIDENCE_STATUSES:
            raise ValueError("status must be 'confirmed' or 'refuted'.")
        if not quote:
            raise ValueError("quote is required.")
        unit_id = str(payload.get("unit_id") or "").strip()
        ev = {
            "id": _clean_id(payload.get("id", ""), f"ev{len(self._state['evidence']) + 1}"),
            "unit_id": unit_id,
            "condition_id": cid,
            "criterion_id": str(payload.get("criterion_id") or "").strip(),
            "status": status,
            "quote": quote,
            "scope_mode": str(payload.get("scope_mode") or ("explicit" if unit_id else "unscoped")).strip(),
        }
        self._state["evidence"].append(ev)
        self._state["updated_at"] = _utc_now()
        return ev

    def delete_evidence(self, ev_id: str) -> bool:
        before = len(self._state["evidence"])
        self._state["evidence"] = [e for e in self._state["evidence"] if e["id"] != ev_id]
        self._state["updated_at"] = _utc_now()
        return len(self._state["evidence"]) < before

    def clear_evidence(self) -> None:
        self._state["evidence"] = []
        self._state["updated_at"] = _utc_now()

    # -----------------------------------------------------------------------
    # Native Neo4j Relate persistence & Cypher topology analysis
    # -----------------------------------------------------------------------

    def write_flow_db(self, db_path: str) -> None:
        """Materialize Axis X state-transition graph + GraphManifest into a real Neo4j Relate `.rl` database."""
        anchors = sorted({n["anchor_mechanism"] for n in self._state["nodes"] if n.get("anchor_mechanism")})
        custom_rels = sorted(set(self._state.get("unrecognized_edge_types") or ()))
        cycle_rels = sorted(CYCLE_EDGE_TYPES | {"TRANSITIONS_TO"} | set(custom_rels))
        role = self._state.get("graph_role") or "state_flow"
        ui_schema = _default_ui_schema(role, custom_rels, self._state.get("ui_schema"))
        with closing(relate.connect(db_path)) as conn:
            conn.execute(
                """
                CREATE (:GraphManifest {
                    id: 'manifest',
                    schema_version: $sv,
                    role: $role,
                    domain: 'flow_instance',
                    name: $name,
                    capabilities_json: $caps,
                    cycle_edge_types_json: $cycle_rels,
                    broadcast_edge_types_json: $bcast_rels,
                    provides_anchors_json: $anchors,
                    ui_schema_json: $ui_schema,
                    updated_at: $updated_at
                })
                """,
                {
                    "sv": MANIFEST_SCHEMA_VERSION,
                    "role": role,
                    "name": self._state["name"],
                    "caps": json.dumps(["cycle_topology", "entity_controls_broadcast", "stream_scoped_state", "counterfactual_edge_cut"]),
                    "cycle_rels": json.dumps(cycle_rels),
                    "bcast_rels": json.dumps(["CONTROLS"]),
                    "anchors": json.dumps(anchors),
                    "ui_schema": json.dumps(ui_schema, ensure_ascii=False),
                    "updated_at": self._state["updated_at"],
                },
            )
            conn.execute(
                """
                CREATE (:FlowMeta {
                    id: 'meta',
                    graph_role: $role,
                    name: $name,
                    description: $description,
                    updated_at: $updated_at
                })
                """,
                {
                    "role": role,
                    "name": self._state["name"],
                    "description": self._state["description"],
                    "updated_at": self._state["updated_at"],
                },
            )
            for node in self._state["nodes"]:
                label = "Entity" if node["kind"] == "Entity" else ("PaymentStream" if node["kind"] == "Stream" else "StateNode")
                conn.execute(
                    f"""
                    CREATE (:{label}:FlowNode {{
                        id: $id,
                        label: $label,
                        kind: $kind,
                        amount: $amount,
                        period: $period,
                        route: $route,
                        anchor_mechanism: $anchor
                    }})
                    """,
                    {
                        "id": node["id"],
                        "label": node["label"],
                        "kind": node["kind"],
                        "amount": node["amount"],
                        "period": node["period"],
                        "route": node["route"],
                        "anchor": node["anchor_mechanism"],
                    },
                )
            for edge in self._state["edges"]:
                rel_type = edge["type"] if edge["enabled"] else "DISABLED_FLOW_EDGE"
                conn.execute(
                    f"""
                    MATCH (a:FlowNode {{id: $src}}), (b:FlowNode {{id: $dst}})
                    CREATE (a)-[:{rel_type} {{
                        id: $id,
                        orig_type: $orig_type,
                        stream_id: $stream_id,
                        doc_id: $doc_id,
                        quote: $quote,
                        enabled: $enabled
                    }}]->(b)
                    """,
                    {
                        "src": edge["from"],
                        "dst": edge["to"],
                        "id": edge["id"],
                        "orig_type": edge["type"],
                        "stream_id": edge["stream_id"],
                        "doc_id": edge["doc_id"],
                        "quote": edge["quote"],
                        "enabled": 1 if edge["enabled"] else 0,
                    },
                )
            for ev in self._state["evidence"]:
                conn.execute(
                    """
                    CREATE (:EvidenceEvent {
                        id: $id,
                        unit_id: $unit_id,
                        condition_id: $condition_id,
                        criterion_id: $criterion_id,
                        status: $status,
                        quote: $quote,
                        scope_mode: $scope_mode
                    })
                    """,
                    ev,
                )
                if ev["unit_id"]:
                    conn.execute(
                        """
                        MATCH (n:FlowNode {id: $uid}), (e:EvidenceEvent {id: $eid})
                        CREATE (n)-[:HAS_EVIDENCE]->(e)
                        """,
                        {"uid": ev["unit_id"], "eid": ev["id"]},
                    )

    def analyze_topology_in_relate(self, max_hops: int = 6) -> dict[str, Any]:
        """Run native Relate Cypher variable-length path queries on Axis X."""
        hops = max(2, min(int(max_hops), 6))
        with closing(relate.connect(":memory:")) as conn:
            # Materialize in-memory Relate graph for pure native Cypher evaluation
            active_arcs = []
            for node in self._state["nodes"]:
                label = "Entity" if node["kind"] == "Entity" else ("PaymentStream" if node["kind"] == "Stream" else "StateNode")
                conn.execute(
                    f"CREATE (:{label}:FlowNode {{id: $id, label: $label, kind: $kind}})",
                    {"id": node["id"], "label": node["label"], "kind": node["kind"]},
                )
            for edge in self._state["edges"]:
                if not edge["enabled"]:
                    continue
                active_arcs.append((edge["from"], edge["to"]))
                conn.execute(
                    f"""
                    MATCH (a:FlowNode {{id: $src}}), (b:FlowNode {{id: $dst}})
                    CREATE (a)-[:{edge['type']} {{
                        id: $id, stream_id: $stream_id, doc_id: $doc_id, quote: $quote
                    }}]->(b)
                    """,
                    {
                        "src": edge["from"],
                        "dst": edge["to"],
                        "id": edge["id"],
                        "stream_id": edge["stream_id"],
                        "doc_id": edge["doc_id"],
                        "quote": edge["quote"],
                    },
                )

            # 1. Native Relate Cypher cycle detection (*2..hops) — includes custom/alien edge types too!
            active_custom = sorted({
                e["type"] for e in self._state["edges"]
                if e["enabled"] and e["type"] not in FLOW_EDGE_TYPES and _CUSTOM_REL_RE.match(e["type"])
            })
            cycle_rel_expr = "|".join([*sorted(CYCLE_EDGE_TYPES | {"TRANSITIONS_TO"}), *active_custom])
            # Even across streams and custom types, a DAG cannot contain a
            # matching cycle. Any possible cycle still goes through Cypher.
            cycle_rows = [] if acyclic_upper_bound(active_arcs) else conn.execute(
                f"""
                MATCH p = (a:FlowNode)-[:{cycle_rel_expr}*2..{hops}]->(a)
                RETURN [n IN nodes(p) | n.id] AS nodes,
                       [n IN nodes(p) | n.label] AS labels,
                       [r IN relationships(p) | type(r)] AS edge_types,
                       [r IN relationships(p) | r.doc_id] AS doc_ids,
                       [r IN relationships(p) | r.quote] AS quotes,
                       length(p) AS hops
                """
            ).fetchall()

            cycles: list[dict[str, Any]] = []
            seen_cycles: set[tuple[str, ...]] = set()
            for r in cycle_rows:
                nodes = list(r["nodes"])
                if not _is_elementary(nodes):
                    continue
                sig = _canonical_cycle(nodes)
                if sig in seen_cycles:
                    continue
                seen_cycles.add(sig)
                etypes = list(r["edge_types"])
                docs = [d for d in r["doc_ids"] if d]
                if "SWEEPS_CASH_TO" in etypes:
                    ckind = "circular_outsourcing_cash_loop"
                elif set(etypes) == {"SUBCONTRACTS_TO"}:
                    ckind = "back_and_forth_subcontracting_loop"
                elif set(etypes) == {"TRANSITIONS_TO"}:
                    ckind = "state_transition_cycle"
                else:
                    ckind = "circular_flow_loop"
                cycles.append({
                    "id": f"CYCLE:{'->'.join(sig)}",
                    "kind": ckind,
                    "nodes": nodes,
                    "labels": list(r["labels"]),
                    "edge_types": etypes,
                    "doc_ids": list(dict.fromkeys(docs)),
                    "cross_document": len(set(docs)) > 1,
                    "hops": int(r["hops"]),
                    "quotes": [q for q in r["quotes"] if q],
                })

            # 2. Multi-hop subcontracting chains
            sub_rows = conn.execute(
                f"""
                MATCH p = (a:Entity)-[:SUBCONTRACTS_TO*2..{hops}]->(b:Entity)
                WHERE a.id <> b.id
                RETURN [n IN nodes(p) | n.id] AS nodes,
                       [r IN relationships(p) | r.doc_id] AS doc_ids,
                       length(p) AS depth
                """
            ).fetchall()
            sub_chains: list[dict[str, Any]] = []
            seen_sub: set[tuple[str, ...]] = set()
            for r in sub_rows:
                nodes = list(r["nodes"])
                if len(set(nodes)) != len(nodes):
                    continue
                key = tuple(nodes)
                if key in seen_sub:
                    continue
                seen_sub.add(key)
                sub_chains.append({
                    "nodes": nodes,
                    "depth": int(r["depth"]),
                    "doc_ids": list(dict.fromkeys(d for d in r["doc_ids"] if d)),
                })

            # 3. Finite-state transition chains
            fsm_rows = conn.execute(
                f"""
                MATCH p = (a:StateNode)-[:TRANSITIONS_TO*1..{hops}]->(b:StateNode)
                RETURN [n IN nodes(p) | n.id] AS nodes,
                       [r IN relationships(p) | r.quote] AS quotes,
                       length(p) AS hops
                """
            ).fetchall()
            state_chains = [
                {"nodes": list(r["nodes"]), "quotes": list(r["quotes"]), "hops": int(r["hops"])}
                for r in fsm_rows
                if len(set(r["nodes"])) == len(r["nodes"])
            ]

            # 4. Native Relate Cypher transitive CONTROLS hierarchy for shared-entity evidence broadcast
            ctrl_rows = conn.execute(
                """
                MATCH (p:Entity)-[:CONTROLS*1..4]->(c:Entity)
                WHERE p.id <> c.id
                RETURN DISTINCT p.id AS parent, c.id AS child
                """
            ).fetchall()
            controlled_by: dict[str, set[str]] = {}
            for r in ctrl_rows:
                controlled_by.setdefault(r["child"], set()).add(r["parent"])

        # Compute live Entity -> impacted Units reachability map over currently ENABLED edges
        entity_ids = [n["id"] for n in self._state["nodes"] if n["kind"] == "Entity"]
        entity_reach: dict[str, list[str]] = {eid: [] for eid in entity_ids}
        entity_reach_sets: dict[str, set[str]] = {eid: set() for eid in entity_ids}
        for edge in self._state["edges"]:
            if not edge["enabled"]:
                continue
            sid = edge.get("stream_id") or ""
            if not sid:
                continue
            for endpoint in (edge["from"], edge["to"]):
                if endpoint in entity_reach_sets:
                    entity_reach_sets[endpoint].add(sid)
                    for parent in controlled_by.get(endpoint, ()):
                        if parent in entity_reach_sets:
                            entity_reach_sets[parent].add(sid)
        for cyc in cycles:
            for node_id in cyc["nodes"]:
                if node_id in entity_reach_sets:
                    entity_reach_sets[node_id].add(cyc["id"])
                    for parent in controlled_by.get(node_id, ()):
                        if parent in entity_reach_sets:
                            entity_reach_sets[parent].add(cyc["id"])
        for eid in entity_ids:
            entity_reach[eid] = sorted(entity_reach_sets[eid])

        # Pure-topology L1 diagnostics (hubs & minimum cycle-breaking edge suggestions — work with ZERO business rules!)
        in_deg: dict[str, int] = {}
        out_deg: dict[str, int] = {}
        for edge in self._state["edges"]:
            if not edge["enabled"]:
                continue
            out_deg[edge["from"]] = out_deg.get(edge["from"], 0) + 1
            in_deg[edge["to"]] = in_deg.get(edge["to"], 0) + 1
        hub_nodes = sorted(
            [
                {
                    "id": n["id"],
                    "label": n["label"],
                    "in_degree": in_deg.get(n["id"], 0),
                    "out_degree": out_deg.get(n["id"], 0),
                    "total_degree": in_deg.get(n["id"], 0) + out_deg.get(n["id"], 0),
                }
                for n in self._state["nodes"]
                if (in_deg.get(n["id"], 0) + out_deg.get(n["id"], 0)) > 0
            ],
            key=lambda x: (-x["total_degree"], x["id"]),
        )[:5]

        cycle_edge_hits: dict[str, int] = {}
        for cyc in cycles:
            pairs = {(cyc["nodes"][i], cyc["nodes"][i + 1]) for i in range(len(cyc["nodes"]) - 1)}
            for edge in self._state["edges"]:
                if edge["enabled"] and (edge["from"], edge["to"]) in pairs:
                    cycle_edge_hits[edge["id"]] = cycle_edge_hits.get(edge["id"], 0) + 1
        edge_by_id = {e["id"]: e for e in self._state["edges"]}
        cycle_breaking_edges = [
            {
                "edge_id": eid,
                "from": edge_by_id[eid]["from"],
                "to": edge_by_id[eid]["to"],
                "type": edge_by_id[eid]["type"],
                "breaks_cycles": hits,
            }
            for eid, hits in sorted(cycle_edge_hits.items(), key=lambda kv: (-kv[1], kv[0]))
        ][:5]

        return {
            "cycles": cycles,
            "subcontract_chains": sub_chains,
            "state_chains": state_chains,
            "entity_reachability": entity_reach,
            "hub_nodes": hub_nodes,
            "cycle_breaking_edges": cycle_breaking_edges,
            "active_edge_count": sum(1 for e in self._state["edges"] if e["enabled"]),
            "disabled_edge_count": sum(1 for e in self._state["edges"] if not e["enabled"]),
        }

    # -----------------------------------------------------------------------
    # Orthogonal Projection: Flow.rl ⊗ Rules.rl
    # -----------------------------------------------------------------------

    def project_onto_rules(self, rules_store: RelateMemoryStore) -> dict[str, Any]:
        """Compute the Orthogonal Product Graph (`Axis X flow.rl ⊗ Axis Y rules.rl`)."""
        topo = self.analyze_topology_in_relate()
        mechanisms = rules_store.list_mechanisms()
        mech_ids = {m["id"] for m in mechanisms}
        mech_map = {m["id"]: m for m in mechanisms}

        # Pull all Y-axis EVOLVES_TO rules cleanly (never mutating rules_store)
        raw_edges = rules_store._rows(
            """
            MATCH (a:Mechanism)-[r:EVOLVES_TO]->(b:Mechanism)
            RETURN a.id AS from_id, b.id AS to_id, r.condition_id AS condition_id,
                   r.trigger AS trigger, r.evidence_note AS evidence_note,
                   r.contract_json AS contract_json
            ORDER BY a.id, b.id
            """
        )
        rules_by_from: dict[str, list[dict[str, Any]]] = {}
        all_rules: list[dict[str, Any]] = []
        for row in raw_edges:
            contract = json.loads(row["contract_json"]) if row.get("contract_json") else {}
            rule = {
                "from_id": row["from_id"],
                "to_id": row["to_id"],
                "condition_id": row["condition_id"] or f"{row['from_id']}_to_{row['to_id']}",
                "trigger": row["trigger"] or "",
                "evidence_note": row["evidence_note"] or "",
                "contract": contract,
            }
            all_rules.append(rule)
            rules_by_from.setdefault(rule["from_id"], []).append(rule)

        # Pick default anchor mechanism that actually exists in the loaded Y-axis rules.rl
        default_anchor = "B37a" if "B37a" in mech_ids else (all_rules[0]["from_id"] if all_rules else (mechanisms[0]["id"] if mechanisms else ""))
        loop_anchor = "B38" if "B38" in mech_ids else default_anchor

        # Read optional reverse_anchors_json on Axis Y mechanisms (populated when a flow.rl is transposed onto Axis Y)
        raw_rev = rules_store._rows("MATCH (m:Mechanism) RETURN m.id AS id, properties(m) AS props")
        reverse_anchor_map: dict[str, str] = {}
        for row in sorted(
            raw_rev,
            key=lambda r: (
                0
                if any(
                    k in str((r.get("props") or {}).get("domain_name", ""))
                    for k in ("Stream", "State")
                )
                else 1,
                str(r.get("id") or ""),
            ),
        ):
            props = row.get("props") or {}
            ra_raw = props.get("reverse_anchors_json")
            if not ra_raw:
                continue
            try:
                ra_list = json.loads(ra_raw) if isinstance(ra_raw, str) else list(ra_raw)
            except Exception:
                ra_list = []
            for tok in ra_list:
                t = str(tok or "").strip()
                if t and t not in reverse_anchor_map:
                    reverse_anchor_map[t] = row["id"]

        # Build Axis X Instance Units (Streams + Detected Cycles + Explicit State Nodes)
        units: list[dict[str, Any]] = []
        unmapped_anchors: list[dict[str, Any]] = []
        stream_nodes = [n for n in self._state["nodes"] if n["kind"] == "Stream"]
        state_nodes = [n for n in self._state["nodes"] if n["kind"] == "State"]
        is_generic_external = (self._state.get("graph_role") == "generic_external_graph")

        def _bind_anchor(requested: str, fallback: str, uid: str, label: str) -> tuple[str, str]:
            req = (requested or "").strip()
            if not is_generic_external and req:
                if req in mech_ids:
                    return req, "exact"
                if req in reverse_anchor_map and reverse_anchor_map[req] in mech_ids:
                    return reverse_anchor_map[req], "exact"
            if req:
                unmapped_anchors.append({"unit_id": uid, "label": label, "requested_anchor": req})
            return fallback, "fallback"

        for s in stream_nodes:
            anchor, amode = _bind_anchor(s["anchor_mechanism"], default_anchor, s["id"], s["label"])
            units.append({
                "unit_id": s["id"],
                "label": s["label"],
                "unit_kind": "Stream",
                "anchor_mechanism": anchor,
                "requested_anchor": s["anchor_mechanism"],
                "anchor_match": amode,
                "amount": s["amount"],
                "period": s["period"],
                "route": s["route"],
            })
        for cyc in topo["cycles"]:
            req_loop = "" if is_generic_external else "B38"
            anchor, amode = _bind_anchor(req_loop, loop_anchor, cyc["id"], f"Loop: {' -> '.join(cyc['nodes'])}")
            units.append({
                "unit_id": cyc["id"],
                "label": f"Loop ({cyc['hops']} hops): {' → '.join(cyc['nodes'])}",
                "unit_kind": "Cycle",
                "anchor_mechanism": anchor,
                "requested_anchor": req_loop,
                "anchor_match": amode,
                "cross_document": cyc["cross_document"],
                "cycle_kind": cyc["kind"],
                "route": " → ".join(cyc["nodes"]),
                "quotes": cyc["quotes"],
            })
        for st in state_nodes:
            anchor, amode = _bind_anchor(st["anchor_mechanism"], default_anchor, st["id"], st["label"])
            units.append({
                "unit_id": st["id"],
                "label": st["label"],
                "unit_kind": "State",
                "anchor_mechanism": anchor,
                "requested_anchor": st["anchor_mechanism"],
                "anchor_match": amode,
                "route": "",
            })
        if not units and self._state["nodes"]:
            first = self._state["nodes"][0]
            anchor, amode = _bind_anchor(first["anchor_mechanism"], default_anchor, first["id"], first["label"])
            units.append({
                "unit_id": first["id"],
                "label": first["label"],
                "unit_kind": first["kind"],
                "anchor_mechanism": anchor,
                "requested_anchor": first["anchor_mechanism"],
                "anchor_match": amode,
                "route": "",
            })

        # L2 semantic Top-3 candidate mechanism proposals for any unmapped anchors (never auto-asserted!)
        mech_tokens = {
            m["id"]: set(tokenize_stems(f"{m['id']} {m.get('name', '')} {m.get('summary', '')}"))
            for m in mechanisms
        }
        proposed_mappings: list[dict[str, Any]] = []
        if unmapped_anchors or is_generic_external:
            targets_to_propose = unmapped_anchors or [
                {"unit_id": u["unit_id"], "label": u["label"], "requested_anchor": u.get("requested_anchor", "")}
                for u in units[:3]
            ]
            for item in targets_to_propose:
                q_toks = set(tokenize_stems(f"{item['label']} {item['requested_anchor']} {self._state['description']}"))
                scored = []
                for m in mechanisms:
                    mt = mech_tokens.get(m["id"]) or set()
                    overlap = len(q_toks & mt)
                    denom = max(1, len(q_toks | mt))
                    score = round(overlap / denom, 4)
                    scored.append((score, m["id"], m.get("name", m["id"])))
                scored.sort(key=lambda x: (-x[0], x[1]))
                proposed_mappings.append({
                    "unit_id": item["unit_id"],
                    "requested_anchor": item["requested_anchor"] or "(none)",
                    "candidates": [
                        {"mechanism_id": mid, "name": mname, "score": sc, "status": "unverified_proposal"}
                        for sc, mid, mname in scored[:3]
                    ],
                })

        # Sparse-support filter: when a large graph (>6 unmapped nodes) projects onto a smaller Axis Y AND
        # has real exact matches, keep all exact + Cycle units in cells/badges and omit out-of-scope fallback
        # units from cells/badges (while still reporting every single one in compatibility.unmapped_anchors!).
        # For small-graph mismatches (<=6 unmapped, or 0 exact matches), keep all fallback cells so mismatch
        # diagnostics & dashed '?' satellites remain 100% visible.
        exact_or_cycle_units = [u for u in units if u.get("anchor_match") == "exact" or u.get("unit_kind") == "Cycle"]
        fallback_non_cycle_units = [u for u in units if u.get("anchor_match") != "exact" and u.get("unit_kind") != "Cycle"]
        sparse_omit_fallback = bool(exact_or_cycle_units) and len(fallback_non_cycle_units) > 6
        eval_units = exact_or_cycle_units if sparse_omit_fallback else units

        # Select candidate Y-axis rules relevant to the active anchors (keep clean & focused)
        active_anchors = list(dict.fromkeys(u["anchor_mechanism"] for u in eval_units if u["anchor_mechanism"]))
        candidate_rules: list[dict[str, Any]] = []
        seen_cids: set[str] = set()
        for anc in active_anchors:
            for r in rules_by_from.get(anc, []):
                if r["condition_id"] not in seen_cids:
                    seen_cids.add(r["condition_id"])
                    candidate_rules.append(r)
        if not candidate_rules:
            candidate_rules = all_rules[:6]

        # Build synthetic text corpus from all enabled edges + evidence quotes so check_edges verbatim check works cleanly
        corpus_parts = [self._state["name"], self._state["description"]]
        corpus_parts.extend(e["quote"] for e in self._state["edges"] if e["enabled"] and e["quote"])
        corpus_parts.extend(ev["quote"] for ev in self._state["evidence"] if ev["quote"])
        corpus_text = "\n".join(corpus_parts)

        unit_ids = [u["unit_id"] for u in eval_units]
        unit_id_map = {uid.casefold(): uid for uid in unit_ids}
        entity_reach: dict[str, list[str]] = topo.get("entity_reachability") or {}
        entity_id_map = {eid.casefold(): eid for eid in entity_reach}

        # Evaluate each orthogonal cell (Unit × Rule) independently, PLUS shared-entity broadcast along active edges!
        cells: list[dict[str, Any]] = []
        product_transitions: list[dict[str, Any]] = []
        mechanism_badges: dict[str, dict[str, Any]] = {}

        def _bump_badge(mech_id: str, state: str) -> None:
            if not mech_id:
                return
            b = mechanism_badges.setdefault(mech_id, {
                "mechanism_id": mech_id,
                "open": 0,
                "confirmed": 0,
                "refuted": 0,
                "conflict": 0,
                "ambiguous": 0,
                "cycle_alerts": 0,
            })
            if state == "CYCLE_ALERT":
                b["cycle_alerts"] += 1
            elif state == "CONFIRMED":
                b["confirmed"] += 1
            elif state == "REFUTED":
                b["refuted"] += 1
            elif state == "CONFLICT":
                b["conflict"] += 1
            elif state == "SCOPE_AMBIGUOUS":
                b["ambiguous"] += 1
            else:
                b["open"] += 1

        for unit in eval_units:
            uid = unit["unit_id"]
            # Filter rules whose from_id matches this unit's anchor (or fallback to all candidate_rules)
            unit_rules = [r for r in candidate_rules if r["from_id"] == unit["anchor_mechanism"]] or candidate_rules
            for rule in unit_rules:
                cid = rule["condition_id"]
                matched_obs: list[dict[str, Any]] = []
                ambiguous_quotes: list[str] = []
                propagated_from: list[dict[str, Any]] = []

                for ev in self._state["evidence"]:
                    if ev["condition_id"] != cid:
                        continue
                    q = ev["quote"]
                    if _AMBIGUOUS_SCOPE.search(q) or ev.get("scope_mode") == "ambiguous":
                        ambiguous_quotes.append(q)
                        continue
                    target_u = ev.get("unit_id", "").strip()
                    # 1. Shared-entity topology broadcast (coupled rows sharing Entity node / CONTROLS parent)
                    if target_u and target_u.casefold() in entity_id_map and (
                        ev.get("scope_mode") == "entity_broadcast" or target_u.casefold() not in unit_id_map
                    ):
                        canonical_ent = entity_id_map[target_u.casefold()]
                        if uid in entity_reach.get(canonical_ent, ()):
                            matched_obs.append({
                                "criterion_id": ev["criterion_id"],
                                "status": ev["status"],
                                "quote": q,
                            })
                            propagated_from.append({
                                "entity_id": canonical_ent,
                                "status": ev["status"],
                                "quote": q,
                            })
                        continue
                    # 2. Local per-unit orthogonal isolation (affects ONLY this single unit row)
                    if target_u and target_u.casefold() in unit_id_map:
                        if unit_id_map[target_u.casefold()] == uid:
                            matched_obs.append({
                                "criterion_id": ev["criterion_id"],
                                "status": ev["status"],
                                "quote": q,
                            })
                        continue
                    # 3. Unscoped: bind ONLY if quote uniquely names this single unit
                    mentioned = [u_id for u_id in unit_ids if re.search(rf"(?<!\w){re.escape(u_id)}(?!\w)", q, re.I)]
                    if len(mentioned) == 1 and mentioned[0] == uid:
                        matched_obs.append({
                            "criterion_id": ev["criterion_id"],
                            "status": ev["status"],
                            "quote": q,
                        })
                    elif len(mentioned) != 1:
                        ambiguous_quotes.append(q)

                # Evaluate through the exact StructMem evolution contract
                edge_row = {
                    "to_id": rule["to_id"],
                    "condition_id": cid,
                    "trigger": rule["trigger"],
                    "evidence_note": rule["evidence_note"],
                    "contract": rule["contract"],
                }
                scoped_ev = {cid: {"observations": matched_obs}} if matched_obs else {}
                [checked] = check_edges([edge_row], corpus_text, scoped_ev)

                prop_entities = list(dict.fromkeys(p["entity_id"] for p in propagated_from))

                # Derive orthogonal product state
                if unit["unit_kind"] == "Cycle" and not matched_obs:
                    state = "CYCLE_ALERT"
                    verdict = "cross_contract_cycle_detected"
                    reason = (
                        f"Native Relate Cypher *2..6 detected {unit['cycle_kind']} ({unit['route']}); "
                        f"projected onto {rule['from_id']} → {rule['to_id']}."
                    )
                elif checked["trigger_status"] == REVIEWER_CONFLICT:
                    state = "CONFLICT"
                    verdict = checked["acceptance_verdict"]
                    if prop_entities:
                        reason = (
                            f"Conflict on ({uid} ⊗ {rule['to_id']}): local observation conflicts with "
                            f"entity-level broadcast propagated from {', '.join(prop_entities)}."
                        )
                    else:
                        reason = checked["acceptance_reason"]
                elif checked["trigger_status"] == REFUTED:
                    state = "REFUTED"
                    verdict = checked["acceptance_verdict"]
                    if prop_entities:
                        reason = (
                            f"Entity-level refutation broadcast from {', '.join(prop_entities)} "
                            f"along active flow.rl edges to ({uid} ⊗ {rule['to_id']})."
                        )
                    else:
                        reason = f"Scoped refutation pruned ONLY ({uid} ⊗ {rule['to_id']}); sibling units stay unaffected."
                elif checked["trigger_status"] == CONFIRMED:
                    state = "CONFIRMED"
                    verdict = checked["acceptance_verdict"]
                    if prop_entities:
                        reason = (
                            f"Entity-level confirmation broadcast from shared node {', '.join(prop_entities)} "
                            f"along active flow.rl edges to ({uid} ⊗ {rule['to_id']})."
                        )
                    else:
                        reason = checked["acceptance_reason"]
                elif ambiguous_quotes and not matched_obs:
                    state = "SCOPE_AMBIGUOUS"
                    verdict = "scope_clarification_required"
                    reason = (
                        f"Evidence does not uniquely bind to {uid}; pruning blocked until scope is clarified."
                    )
                else:
                    state = "OPEN"
                    verdict = checked["acceptance_verdict"]
                    reason = checked["acceptance_reason"]

                cell_id = f"{uid}⊗{rule['from_id']}->{rule['to_id']}"
                cell = {
                    "id": cell_id,
                    "unit_id": uid,
                    "unit_label": unit["label"],
                    "unit_kind": unit["unit_kind"],
                    "rule_from": rule["from_id"],
                    "rule_to": rule["to_id"],
                    "condition_id": cid,
                    "trigger": rule["trigger"],
                    "state": state,
                    "trigger_status": checked["trigger_status"],
                    "verdict": verdict,
                    "reason": reason,
                    "anchor_match": unit.get("anchor_match", "exact"),
                    "requested_anchor": unit.get("requested_anchor", ""),
                    "propagated_from": prop_entities,
                    "quotes": checked["source_quotes"] or ambiguous_quotes or unit.get("quotes", []),
                    "conflict_quotes": checked["conflict_quotes"],
                }
                cells.append(cell)
                _bump_badge(rule["from_id"], state)
                _bump_badge(rule["to_id"], state)

                # Record intra-cell state transition (OPEN -> state) & entity-broadcast transitions
                if propagated_from:
                    for p_info in propagated_from:
                        product_transitions.append({
                            "id": f"pt:bcast:{p_info['entity_id']}:{cell_id}",
                            "kind": "entity_broadcast",
                            "unit_id": uid,
                            "from_node": f"Entity:{p_info['entity_id']}[BROADCAST:{p_info['status'].upper()}]",
                            "to_node": f"{uid}⊗{rule['to_id']}[{state}]",
                            "from_cell": cell_id,
                            "to_cell": cell_id,
                            "from_state": "OPEN",
                            "to_state": state,
                            "rule_edge": f"{rule['from_id']} → {rule['to_id']}",
                            "condition_id": cid,
                            "quote": p_info["quote"],
                        })
                elif state != "OPEN":
                    product_transitions.append({
                        "id": f"pt:{cell_id}",
                        "kind": "evidence_transition" if state in ("CONFIRMED", "REFUTED", "CONFLICT", "SCOPE_AMBIGUOUS") else "cycle_projection",
                        "unit_id": uid,
                        "from_node": f"{uid}⊗{rule['from_id']}[OPEN]",
                        "to_node": f"{uid}⊗{rule['to_id']}[{state}]",
                        "from_cell": cell_id,
                        "to_cell": cell_id,
                        "from_state": "OPEN",
                        "to_state": state,
                        "rule_edge": f"{rule['from_id']} → {rule['to_id']}",
                        "condition_id": cid,
                        "quote": (cell["quotes"] or [""])[0],
                    })

                # Derive composite 2nd-hop product transition ONLY when this cell is CONFIRMED or CYCLE_ALERT!
                if state in ("CONFIRMED", "CYCLE_ALERT"):
                    for next_rule in rules_by_from.get(rule["to_id"], []):
                        if next_rule["to_id"] == rule["from_id"]:
                            continue
                        next_cell_id = f"{uid}⊗{next_rule['from_id']}->{next_rule['to_id']}"
                        product_transitions.append({
                            "id": f"pt:hop2:{uid}:{rule['to_id']}->{next_rule['to_id']}",
                            "kind": "composite_second_hop",
                            "unit_id": uid,
                            "from_node": f"{uid}⊗{rule['to_id']}[{state}]",
                            "to_node": f"{uid}⊗{next_rule['to_id']}[ACTIVATED]",
                            "from_cell": cell_id,
                            "to_cell": next_cell_id,
                            "from_state": state,
                            "to_state": "ACTIVATED",
                            "rule_edge": f"{next_rule['from_id']} → {next_rule['to_id']}",
                            "condition_id": next_rule["condition_id"],
                            "quote": f"Activated exclusively on {uid} because ({uid} ⊗ {rule['to_id']}) reached {state}.",
                        })

        # Also add explicit FSM state transitions projected orthogonally onto their anchored mechanisms
        node_map = {n["id"]: n for n in self._state["nodes"]}
        for edge in self._state["edges"]:
            if not edge["enabled"] or edge["type"] != "TRANSITIONS_TO":
                continue
            src_n = node_map.get(edge["from"], {})
            dst_n = node_map.get(edge["to"], {})
            src_m = src_n.get("anchor_mechanism") if src_n.get("anchor_mechanism") in mech_ids else default_anchor
            dst_m = dst_n.get("anchor_mechanism") if dst_n.get("anchor_mechanism") in mech_ids else default_anchor
            product_transitions.append({
                "id": f"pt:fsm:{edge['id']}",
                "kind": "fsm_transition",
                "unit_id": edge["from"],
                "from_node": f"{edge['from']}⊗{src_m}",
                "to_node": f"{edge['to']}⊗{dst_m}",
                "from_cell": f"{edge['from']}⊗{src_m}",
                "to_cell": f"{edge['to']}⊗{dst_m}",
                "from_state": edge["from"],
                "to_state": edge["to"],
                "rule_edge": f"{src_m} → {dst_m}",
                "condition_id": edge["id"],
                "quote": edge["quote"],
            })

        # Compute badge severity & 3D Sphere Fiber-Bundle Overlay
        for mech_id, b in mechanism_badges.items():
            if b["cycle_alerts"] or b["confirmed"]:
                b["severity"] = "high"
            elif b["conflict"] or b["ambiguous"]:
                b["severity"] = "warn"
            elif b["open"]:
                b["severity"] = "open"
            else:
                b["severity"] = "safe"
            parts = []
            if b["cycle_alerts"]:
                parts.append(f"{b['cycle_alerts']}⟳")
            if b["confirmed"]:
                parts.append(f"{b['confirmed']}!")
            if b["conflict"]:
                parts.append(f"{b['conflict']}⚡")
            if b["ambiguous"]:
                parts.append(f"{b['ambiguous']}?")
            if b["open"]:
                parts.append(f"{b['open']}○")
            if b["refuted"]:
                parts.append(f"{b['refuted']}✗")
            b["tag"] = " ".join(parts)

        # Build orbital satellites on the 3D sphere (r = 1.18 above anchored mechanism)
        # Sparse 3D projection: ALWAYS render all exact-match + Cycle satellites; cap crowded unmapped fallback
        # satellites (> 6 per anchor) so asymmetric large-onto-small transposes never clutter the 3D sphere!
        by_anchor: dict[str, list[dict[str, Any]]] = {}
        for u in units:
            by_anchor.setdefault(u["anchor_mechanism"], []).append(u)

        satellites: list[dict[str, Any]] = []
        fiber_edges: list[dict[str, Any]] = []
        hidden_fallback_count = 0
        exact_satellite_count = 0
        fallback_satellite_count = 0
        for anc, group in by_anchor.items():
            if anc not in mech_ids:
                continue
            priority_group = [u for u in group if u.get("anchor_match") == "exact" or u.get("unit_kind") == "Cycle"]
            fallback_group = [u for u in group if u.get("anchor_match") != "exact" and u.get("unit_kind") != "Cycle"]
            if len(fallback_group) > 6:
                hidden_fallback_count += len(fallback_group)
                visible_group = priority_group
            else:
                visible_group = [*priority_group, *fallback_group]
            for idx, u in enumerate(visible_group):
                if u.get("anchor_match") == "exact":
                    exact_satellite_count += 1
                else:
                    fallback_satellite_count += 1
                u_cells = [c for c in cells if c["unit_id"] == u["unit_id"]]
                states = {c["state"] for c in u_cells}
                if "CYCLE_ALERT" in states:
                    u_state = "CYCLE_ALERT"
                elif "CONFLICT" in states:
                    u_state = "CONFLICT"
                elif "CONFIRMED" in states:
                    u_state = "CONFIRMED"
                elif "SCOPE_AMBIGUOUS" in states:
                    u_state = "SCOPE_AMBIGUOUS"
                elif states and states == {"REFUTED"}:
                    u_state = "REFUTED"
                else:
                    u_state = "OPEN"
                satellites.append({
                    "id": u["unit_id"],
                    "label": u["label"],
                    "kind": u["unit_kind"],
                    "anchor_mechanism": anc,
                    "requested_anchor": u.get("requested_anchor", ""),
                    "anchor_match": u.get("anchor_match", "exact"),
                    "state": u_state,
                    "orbit_index": idx,
                    "orbit_total": len(visible_group),
                    "route": u.get("route", ""),
                    "cells": [
                        {"rule": f"{c['rule_from']} → {c['rule_to']}", "state": c["state"], "verdict": c["verdict"], "reason": c["reason"]}
                        for c in u_cells
                    ],
                })
                # Radial fiber projection line (Satellite ⊥ Anchor Mechanism)
                fiber_edges.append({
                    "kind": "orthogonal_projection",
                    "from_satellite": u["unit_id"],
                    "to_mechanism": anc,
                    "state": u_state,
                })
                # Geodesic orbital arc from Satellite to each target Rule Mechanism
                for c in u_cells:
                    if c["rule_to"] in mech_ids:
                        fiber_edges.append({
                            "kind": "product_rule_arc",
                            "from_satellite": u["unit_id"],
                            "to_mechanism": c["rule_to"],
                            "state": c["state"],
                            "label": f"{u['unit_id']} ⊗ {c['rule_to']} [{c['state']}]",
                        })

        # Derive explicit L0–L3 compatibility level (never hide mismatches!)
        if not self._state["nodes"]:
            compat_level = "L0_EMPTY"
        elif is_generic_external or not mechanisms:
            compat_level = "L1_TOPOLOGY_ONLY"
        elif unmapped_anchors:
            compat_level = "L2_PARTIAL_FALLBACK"
        else:
            compat_level = "L3_EXACT"

        compatibility = {
            "level": compat_level,
            "manifest_role": self._state.get("graph_role") or "state_flow",
            "exact_anchor_count": sum(1 for u in units if u.get("anchor_match") == "exact"),
            "unmapped_anchors": unmapped_anchors,
            "proposed_mappings": proposed_mappings,
            "unrecognized_edge_types": list(self._state.get("unrecognized_edge_types") or []),
            "unrecognized_labels": list(self._state.get("unrecognized_labels") or []),
            "manifest_warnings": list(self._state.get("manifest_warnings") or []),
            "unmapped_text_spans": list(self._state.get("unmapped_text_spans") or []),
            "hub_nodes": topo.get("hub_nodes") or [],
            "cycle_breaking_edges": topo.get("cycle_breaking_edges") or [],
        }

        ui_schema = _default_ui_schema(
            self._state.get("graph_role") or "state_flow",
            [*(self._state.get("unrecognized_edge_types") or ()), *(e["type"] for e in self._state["edges"])],
            self._state.get("ui_schema"),
        )

        return {
            "flow": self.snapshot(),
            "rules_pack": dict(rules_store.pack),
            "ui_schema": ui_schema,
            "topology": topo,
            "entity_reachability": entity_reach,
            "compatibility": compatibility,
            "units": units,
            "rules": [
                {
                    "from_id": r["from_id"],
                    "to_id": r["to_id"],
                    "condition_id": r["condition_id"],
                    "trigger": r["trigger"],
                    "to_name": mech_map.get(r["to_id"], {}).get("name", r["to_id"]),
                }
                for r in candidate_rules
            ],
            "cells": cells,
            "product_transitions": product_transitions,
            "summary": {
                "unit_count": len(units),
                "rule_count": len(candidate_rules),
                "cell_count": len(cells),
                "cycle_count": len(topo["cycles"]),
                "transition_count": len(product_transitions),
                "open_cells": sum(1 for c in cells if c["state"] == "OPEN"),
                "confirmed_cells": sum(1 for c in cells if c["state"] == "CONFIRMED"),
                "refuted_cells": sum(1 for c in cells if c["state"] == "REFUTED"),
                "conflict_cells": sum(1 for c in cells if c["state"] == "CONFLICT"),
                "ambiguous_cells": sum(1 for c in cells if c["state"] == "SCOPE_AMBIGUOUS"),
                "cycle_alert_cells": sum(1 for c in cells if c["state"] == "CYCLE_ALERT"),
            },
            "sphere_overlay": {
                "mechanism_badges": mechanism_badges,
                "satellites": satellites,
                "fiber_edges": fiber_edges,
                "exact_satellite_count": exact_satellite_count,
                "fallback_satellite_count": fallback_satellite_count,
                "hidden_fallback_count": hidden_fallback_count,
            },
        }

    # -----------------------------------------------------------------------
    # Real Binary `.rl` Exports: Separate (`flow.rl`, `rules.rl`) + Orthogonal (`product.rl`)
    # -----------------------------------------------------------------------

    def export_flow_rl_bytes(self) -> bytes:
        """Export Axis X (State-Transition / Flow Graph) as a standalone Neo4j Relate `.rl` file."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "flow.rl")
            self.write_flow_db(path)
            return Path(path).read_bytes()

    @staticmethod
    def _copy_rules_axis(rules_store: RelateMemoryStore, conn: Any, *, graph_role: str = "mechanism_rules") -> None:
        """Copy Axis Y (`GraphManifest`, `MechanismPack`, `Mechanism`, `EVOLVES_TO`, `CONFUSABLE_WITH`, `Axiom`)."""
        pack = rules_store.pack
        mechs = rules_store._rows(
            "MATCH (m:Mechanism) RETURN m.id AS id, m.name AS name, m.summary AS summary, "
            "m.domain_id AS domain_id, m.domain_name AS domain_name, "
            "m.required_evidence_json AS req_json, m.route_groups_json AS route_json, m.assessor AS assessor, "
            "properties(m) AS props"
        )
        axioms = rules_store._rows(
            "MATCH (a:Axiom)-[:VERIFIES]->(m:Mechanism) "
            "RETURN m.id AS mid, a.id AS id, a.rule_version AS rv, a.name AS name, "
            "a.verifier_kind AS vk, a.implemented AS imp, a.lean_def AS ld, a.summary AS summary, a.slots_json AS sj"
        )
        caps = ["evolution_rules", "confusable_boundaries", "evidence_contracts"]
        if axioms:
            caps.append("quantitative_axioms")
        if graph_role == "mechanism_rules":
            conn.execute(
                """
                CREATE (:GraphManifest {
                    id: 'manifest',
                    schema_version: $sv,
                    role: 'mechanism_rules',
                    domain: $pid,
                    name: $pid,
                    capabilities_json: $caps,
                    cycle_edge_types_json: '["EVOLVES_TO"]',
                    broadcast_edge_types_json: '[]',
                    provides_anchors_json: $anchors,
                    updated_at: $updated_at
                })
                """,
                {
                    "sv": MANIFEST_SCHEMA_VERSION,
                    "pid": pack.get("id", "rules"),
                    "caps": json.dumps(caps),
                    "anchors": json.dumps(sorted(m["id"] for m in mechs)),
                    "updated_at": _utc_now(),
                },
            )
        else:
            conn.execute(
                """
                MATCH (gm:GraphManifest {id: 'manifest'})
                SET gm.role = 'orthogonal_product',
                    gm.domain = $pid,
                    gm.capabilities_json = $caps,
                    gm.provides_anchors_json = $anchors
                """,
                {
                    "pid": pack.get("id", "rules"),
                    "caps": json.dumps(["state_flow", "mechanism_rules", "orthogonal_product_states", "composite_product_transitions", *caps]),
                    "anchors": json.dumps(sorted(m["id"] for m in mechs)),
                },
            )
        conn.execute(
            "CREATE (:MechanismPack {id: $pid, version: $ver, graph_role: $role})",
            {"pid": pack.get("id", "rules"), "ver": pack.get("version", "1.0"), "role": graph_role},
        )
        for m in mechs:
            props = m.get("props") or {}
            rev_json = props.get("reverse_anchors_json") or "[]"
            conn.execute(
                """
                CREATE (:Mechanism {
                    id: $id, name: $name, summary: $summary,
                    domain_id: $domain_id, domain_name: $domain_name,
                    required_evidence_json: $req_json,
                    route_groups_json: $route_json,
                    assessor: $assessor,
                    reverse_anchors_json: $rev_json
                })
                """,
                {
                    "id": m["id"],
                    "name": m["name"] or m["id"],
                    "summary": m["summary"] or "",
                    "domain_id": m["domain_id"] or "",
                    "domain_name": m["domain_name"] or "",
                    "req_json": m["req_json"] or "[]",
                    "route_json": m["route_json"] or "[]",
                    "assessor": m["assessor"] or "",
                    "rev_json": rev_json if isinstance(rev_json, str) else json.dumps(rev_json),
                },
            )
        for e in rules_store._rows(
            "MATCH (a:Mechanism)-[r:EVOLVES_TO]->(b:Mechanism) "
            "RETURN a.id AS src, b.id AS dst, r.prob AS prob, r.condition_id AS cid, r.trigger AS trig, "
            "r.evidence_note AS note, r.contract_json AS cj"
        ):
            conn.execute(
                """
                MATCH (a:Mechanism {id: $src}), (b:Mechanism {id: $dst})
                CREATE (a)-[:EVOLVES_TO {
                    prob: $prob, condition_id: $cid, trigger: $trig,
                    evidence_note: $note, contract_json: $cj
                }]->(b)
                """,
                {
                    "src": e["src"],
                    "dst": e["dst"],
                    "prob": e["prob"],
                    "cid": e["cid"] or "",
                    "trig": e["trig"] or "",
                    "note": e["note"] or "",
                    "cj": e["cj"],
                },
            )
        for c in rules_store._rows(
            "MATCH (a:Mechanism)-[r:CONFUSABLE_WITH]->(b:Mechanism) "
            "RETURN a.id AS src, b.id AS dst, r.shared_surface AS surf, "
            "r.source_required_evidence AS sreq, r.target_required_evidence AS treq, "
            "r.separator_question AS sep"
        ):
            conn.execute(
                """
                MATCH (a:Mechanism {id: $src}), (b:Mechanism {id: $dst})
                CREATE (a)-[:CONFUSABLE_WITH {
                    shared_surface: $surf,
                    source_required_evidence: $sreq,
                    target_required_evidence: $treq,
                    separator_question: $sep
                }]->(b)
                """,
                {
                    "src": c["src"],
                    "dst": c["dst"],
                    "surf": c["surf"] or "",
                    "sreq": c["sreq"] or "",
                    "treq": c["treq"] or "",
                    "sep": c["sep"] or "",
                },
            )
        for ax in rules_store._rows(
            "MATCH (a:Axiom)-[:VERIFIES]->(m:Mechanism) "
            "RETURN m.id AS mid, a.id AS id, a.rule_version AS rv, a.name AS name, "
            "a.verifier_kind AS vk, a.implemented AS imp, a.lean_def AS ld, a.summary AS summary, a.slots_json AS sj"
        ):
            conn.execute(
                """
                MATCH (m:Mechanism {id: $mid})
                CREATE (:Axiom {
                    id: $id, rule_version: $rv, name: $name, verifier_kind: $vk,
                    implemented: $imp, lean_def: $ld, summary: $summary, slots_json: $sj
                })-[:VERIFIES]->(m)
                """,
                ax,
            )

    @staticmethod
    def export_rules_rl_bytes(rules_store: RelateMemoryStore) -> bytes:
        """Export Axis Y (Clean Mechanism Rule Pack, zero instance contamination) as a `.rl` file."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rules.rl")
            with closing(relate.connect(path)) as conn:
                StateFlowWorkbench._copy_rules_axis(rules_store, conn, graph_role="mechanism_rules")
            return Path(path).read_bytes()

    def export_product_rl_bytes(self, rules_store: RelateMemoryStore) -> bytes:
        """Export the Orthogonal Product Graph (`Flow.rl ⊗ Rules.rl`) with composite transitions."""
        proj = self.project_onto_rules(rules_store)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "orthogonal_product.rl")
            # Write Axis X first
            self.write_flow_db(path)
            with closing(relate.connect(path)) as conn:
                # Mark as orthogonal product
                conn.execute(
                    "MATCH (m:FlowMeta {id: 'meta'}) SET m.graph_role = 'orthogonal_product', m.rules_pack = $rp",
                    {"rp": rules_store.pack["id"]},
                )
                self._copy_rules_axis(rules_store, conn, graph_role="orthogonal_product")

                # Write Orthogonal Product State nodes & projection links (ON_INSTANCE ⊥ ON_RULE)
                for cell in proj["cells"]:
                    conn.execute(
                        """
                        CREATE (:ProductState {
                            id: $id,
                            unit_id: $unit_id,
                            unit_kind: $unit_kind,
                            rule_from: $rule_from,
                            rule_to: $rule_to,
                            condition_id: $condition_id,
                            state: $state,
                            verdict: $verdict,
                            reason: $reason
                        })
                        """,
                        {
                            "id": cell["id"],
                            "unit_id": cell["unit_id"],
                            "unit_kind": cell["unit_kind"],
                            "rule_from": cell["rule_from"],
                            "rule_to": cell["rule_to"],
                            "condition_id": cell["condition_id"],
                            "state": cell["state"],
                            "verdict": cell["verdict"],
                            "reason": cell["reason"],
                        },
                    )
                    conn.execute(
                        """
                        MATCH (p:ProductState {id: $pid}), (f:FlowNode {id: $uid})
                        CREATE (p)-[:ON_INSTANCE]->(f)
                        """,
                        {"pid": cell["id"], "uid": cell["unit_id"]},
                    )
                    conn.execute(
                        """
                        MATCH (p:ProductState {id: $pid}), (m:Mechanism {id: $mid})
                        CREATE (p)-[:ON_RULE {role: 'target', state: $state}]->(m)
                        """,
                        {"pid": cell["id"], "mid": cell["rule_to"], "state": cell["state"]},
                    )

                # Write Composite Product Transition Edges
                for pt in proj["product_transitions"]:
                    conn.execute(
                        """
                        CREATE (:ProductTransitionNode {
                            id: $id,
                            kind: $kind,
                            unit_id: $unit_id,
                            from_node: $from_node,
                            to_node: $to_node,
                            from_state: $from_state,
                            to_state: $to_state,
                            rule_edge: $rule_edge,
                            condition_id: $condition_id,
                            quote: $quote
                        })
                        """,
                        {
                            "id": pt["id"],
                            "kind": pt["kind"],
                            "unit_id": pt["unit_id"],
                            "from_node": pt["from_node"],
                            "to_node": pt["to_node"],
                            "from_state": pt["from_state"],
                            "to_state": pt["to_state"],
                            "rule_edge": pt["rule_edge"],
                            "condition_id": pt["condition_id"],
                            "quote": pt["quote"],
                        },
                    )
                    conn.execute(
                        """
                        MATCH (a:ProductState {id: $src}), (b:ProductState {id: $dst})
                        CREATE (a)-[:PRODUCT_TRANSITION {
                            id: $id, kind: $kind, from_state: $fs, to_state: $ts, quote: $q
                        }]->(b)
                        """,
                        {
                            "src": pt["from_cell"],
                            "dst": pt["to_cell"],
                            "id": pt["id"],
                            "kind": pt["kind"],
                            "fs": pt["from_state"],
                            "ts": pt["to_state"],
                            "q": pt["quote"],
                        },
                    )
            return Path(path).read_bytes()

    # -----------------------------------------------------------------------
    # Dual Transpose & Live `.rl` Import (supports Axis X <-> Axis Y role swap!)
    # -----------------------------------------------------------------------

    @staticmethod
    def transpose_to_rules_rl_bytes(raw_bytes: bytes, filename: str = "flow.rl") -> tuple[bytes, dict[str, Any]]:
        """Transpose ANY `flow.rl` or external `.rl` into a valid Axis Y `rules.rl` shadow pack.

        Preserves `reverse_anchors_json` on every transposed `:Mechanism` and materializes
        `Stream -[:EVOLVES_TO]-> Entity` incidence edges so sparse reverse projection
        (`BigRules.rl` on Axis X ⊗ `CaseFlow.rl` on Axis Y) hits exact reverse anchors cleanly.
        """
        if not raw_bytes or len(raw_bytes) < 16:
            raise ValueError("Uploaded file is empty or not a valid .rl database.")
        with tempfile.TemporaryDirectory() as tmp:
            src_path = os.path.join(tmp, "source.rl")
            dst_path = os.path.join(tmp, "transposed_rules.rl")
            Path(src_path).write_bytes(raw_bytes)
            with closing(relate.connect(src_path, read_only=True)) as src_conn:
                flow_nodes = src_conn.execute(
                    """
                    MATCH (n:FlowNode)
                    RETURN n.id AS id, n.label AS label, n.kind AS kind,
                           n.route AS route, n.anchor_mechanism AS anchor
                    """
                ).fetchall()
                mech_rows = src_conn.execute("MATCH (m:Mechanism) RETURN count(m) AS n").fetchall()
                mech_count = int(mech_rows[0]["n"]) if mech_rows else 0
                if not flow_nodes and mech_count > 0:
                    pack_rows = src_conn.execute("MATCH (p:MechanismPack) RETURN p.id AS id").fetchall()
                    pid = pack_rows[0]["id"] if pack_rows else Path(filename).stem
                    return raw_bytes, {"pack_id": pid, "mechanism_count": mech_count, "transposed": False}

                mechs_out: list[dict[str, Any]] = []
                edges_out: list[dict[str, Any]] = []
                stream_ids: set[str] = set()
                if flow_nodes:
                    kind_domain = {"Entity": ("D1", "Entity"), "Stream": ("D2", "Stream"), "State": ("D3", "State")}
                    for r in flow_nodes:
                        nid = str(r["id"])
                        kind = str(r["kind"] or "Entity")
                        if kind == "Stream":
                            stream_ids.add(nid)
                        did, dname = kind_domain.get(kind, ("D1", kind))
                        anc = str(r["anchor"] or "").strip()
                        rev_anchors = [anc] if anc else []
                        route_str = str(r["route"] or "").strip()
                        summary = f"Transposed {kind} node from {filename}." + (f" Route: {route_str}" if route_str else "")
                        mechs_out.append({
                            "id": nid,
                            "name": str(r["label"] or nid),
                            "summary": summary,
                            "domain_id": did,
                            "domain_name": dname,
                            "reverse_anchors_json": json.dumps(rev_anchors),
                        })
                    rel_rows = src_conn.execute(
                        """
                        MATCH (a:FlowNode)-[r]->(b:FlowNode)
                        RETURN a.id AS src, b.id AS dst, type(r) AS rel_type,
                               r.stream_id AS stream_id, r.quote AS quote, r.enabled AS enabled
                        """
                    ).fetchall()
                    seen_pairs: set[tuple[str, str]] = set()
                    for idx, r in enumerate(rel_rows, 1):
                        if str(r["rel_type"]) == "DISABLED_FLOW_EDGE" or r["enabled"] == 0:
                            continue
                        s, d = str(r["src"]), str(r["dst"])
                        rel_t = str(r["rel_type"] or "LINKS_TO")
                        q = str(r["quote"] or f"{s} -[{rel_t}]-> {d}")
                        if s != d and (s, d) not in seen_pairs:
                            seen_pairs.add((s, d))
                            edges_out.append({
                                "src": s,
                                "dst": d,
                                "cid": _clean_id(f"dual_{rel_t}_{s}_{d}", f"dual_{idx}"),
                                "trig": f"[{rel_t}] {q}",
                                "note": f"Transposed from {filename} ({rel_t})",
                            })
                        sid = str(r["stream_id"] or "").strip()
                        if sid and sid in stream_ids:
                            for endpoint in (s, d):
                                if sid != endpoint and (sid, endpoint) not in seen_pairs:
                                    seen_pairs.add((sid, endpoint))
                                    edges_out.append({
                                        "src": sid,
                                        "dst": endpoint,
                                        "cid": _clean_id(f"dual_stream_{sid}_{endpoint}", f"dual_s_{idx}"),
                                        "trig": f"[{sid} incidence via {rel_t}] {q}",
                                        "note": f"Stream-to-entity incidence transposed from {filename}",
                                    })
                else:
                    # Generic external .rl graph -> Axis Y MechanismPack
                    all_nodes = src_conn.execute(
                        "MATCH (n) RETURN elementId(n) AS eid, labels(n) AS lbls, properties(n) AS props"
                    ).fetchall()
                    if not all_nodes:
                        raise ValueError("L0_EMPTY: This .rl file contains 0 nodes.")
                    eid_to_nid: dict[str, str] = {}
                    dom_ids: dict[str, str] = {}
                    for idx, row in enumerate(all_nodes, 1):
                        lbls = [str(l) for l in (row["lbls"] or [])]
                        if set(lbls) <= {"GraphManifest", "FlowMeta"}:
                            continue
                        props = dict(row["props"] or {})
                        raw_name = str(props.get("id") or props.get("name") or props.get("title") or props.get("label") or f"N{idx}")
                        nid = _clean_id(raw_name, f"N{idx}")
                        existing = {m["id"] for m in mechs_out}
                        suf = 2
                        while nid in existing:
                            nid = f"{nid[:72]}_{suf}"
                            suf += 1
                        eid_to_nid[str(row["eid"])] = nid
                        dname = lbls[0] if lbls else "Node"
                        did = dom_ids.setdefault(dname, f"D{len(dom_ids) + 1}")
                        mechs_out.append({
                            "id": nid,
                            "name": raw_name,
                            "summary": f"Transposed {dname} node from external {filename}.",
                            "domain_id": did,
                            "domain_name": dname,
                            "reverse_anchors_json": "[]",
                        })
                    all_rels = src_conn.execute(
                        "MATCH (a)-[r]->(b) RETURN elementId(a) AS s, type(r) AS t, elementId(b) AS d, properties(r) AS props"
                    ).fetchall()
                    seen_pairs = set()
                    for idx, row in enumerate(all_rels, 1):
                        s = eid_to_nid.get(str(row["s"]), "")
                        d = eid_to_nid.get(str(row["d"]), "")
                        if not s or not d or s == d or (s, d) in seen_pairs:
                            continue
                        seen_pairs.add((s, d))
                        rt = str(row["t"] or "LINKS_TO")
                        edges_out.append({
                            "src": s,
                            "dst": d,
                            "cid": _clean_id(f"dual_{rt}_{s}_{d}", f"dual_{idx}"),
                            "trig": f"[{rt}] {s} -> {d}",
                            "note": f"Transposed from external {filename}",
                        })

            if not mechs_out:
                raise ValueError("No nodes available to transpose onto Axis Y.")
            pack_id = _clean_id(f"dual-{Path(filename).stem}", "dual-pack")
            with closing(relate.connect(dst_path)) as dst_conn:
                dst_conn.execute(
                    """
                    CREATE (:GraphManifest {
                        id: 'manifest',
                        schema_version: $sv,
                        role: 'mechanism_rules',
                        domain: $pid,
                        name: $pid,
                        capabilities_json: '["evolution_rules","transposed_dual_axis"]',
                        cycle_edge_types_json: '["EVOLVES_TO"]',
                        broadcast_edge_types_json: '[]',
                        provides_anchors_json: $anchors,
                        updated_at: $updated_at
                    })
                    """,
                    {
                        "sv": MANIFEST_SCHEMA_VERSION,
                        "pid": pack_id,
                        "anchors": json.dumps(sorted(m["id"] for m in mechs_out)),
                        "updated_at": _utc_now(),
                    },
                )
                dst_conn.execute(
                    "CREATE (:MechanismPack {id: $pid, version: '1.0-dual', graph_role: 'mechanism_rules'})",
                    {"pid": pack_id},
                )
                for m in mechs_out:
                    dst_conn.execute(
                        """
                        CREATE (:Mechanism {
                            id: $id, name: $name, summary: $summary,
                            domain_id: $domain_id, domain_name: $domain_name,
                            required_evidence_json: '[]',
                            route_groups_json: '[]',
                            assessor: '',
                            reverse_anchors_json: $rev_json
                        })
                        """,
                        {
                            "id": m["id"],
                            "name": m["name"],
                            "summary": m["summary"],
                            "domain_id": m["domain_id"],
                            "domain_name": m["domain_name"],
                            "rev_json": m["reverse_anchors_json"],
                        },
                    )
                for e in edges_out:
                    dst_conn.execute(
                        """
                        MATCH (a:Mechanism {id: $src}), (b:Mechanism {id: $dst})
                        CREATE (a)-[:EVOLVES_TO {
                            prob: 0.7, condition_id: $cid, trigger: $trig,
                            evidence_note: $note, contract_json: $cj
                        }]->(b)
                        """,
                        {
                            "src": e["src"],
                            "dst": e["dst"],
                            "cid": e["cid"],
                            "trig": e["trig"],
                            "note": e["note"],
                            "cj": json.dumps({
                                "confirm_if": e["trig"],
                                "prune_if": f"Transition {e['src']} -> {e['dst']} is absent or severed.",
                                "required_artifact": e["note"],
                            }),
                        },
                    )
            return Path(dst_path).read_bytes(), {
                "pack_id": pack_id,
                "mechanism_count": len(mechs_out),
                "edge_count": len(edges_out),
                "transposed": True,
            }

    def import_rl_bytes(
        self,
        raw_bytes: bytes,
        filename: str = "imported.rl",
        *,
        force_axis: str | None = None,
    ) -> dict[str, Any]:
        """Inspect and load a binary Neo4j Relate `.rl` file (with GraphManifest, L1 fallback & dual transpose)."""
        if not raw_bytes or len(raw_bytes) < 16:
            raise ValueError("Uploaded file is empty or not a valid .rl database.")
        manifest_warnings: list[str] = []
        manifest_info: dict[str, Any] = {}
        manifest_ui_schema: dict[str, Any] | None = None
        unrecognized_labels: set[str] = set()
        unrecognized_edge_types: set[str] = set()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "uploaded.rl")
            Path(path).write_bytes(raw_bytes)
            try:
                with closing(relate.connect(path, read_only=True)) as conn:
                    # 1. Read optional GraphManifest (via properties(g) so newer/older fields never break Cypher)
                    gm_rows = conn.execute(
                        "MATCH (g:GraphManifest) RETURN properties(g) AS props"
                    ).fetchall()
                    if gm_rows:
                        gp = dict(gm_rows[0]["props"] or {})
                        manifest_info = {
                            "schema_version": str(gp.get("schema_version") or ""),
                            "role": str(gp.get("role") or ""),
                            "domain": str(gp.get("domain") or ""),
                            "name": str(gp.get("name") or ""),
                        }
                        if manifest_info["schema_version"] and manifest_info["schema_version"] != MANIFEST_SCHEMA_VERSION:
                            manifest_warnings.append(
                                f"Unrecognized GraphManifest schema_version '{manifest_info['schema_version']}' (expected '{MANIFEST_SCHEMA_VERSION}'); verified via live Cypher."
                            )
                        ui_raw = gp.get("ui_schema_json")
                        if isinstance(ui_raw, str) and ui_raw.strip():
                            try:
                                parsed_ui = json.loads(ui_raw)
                                if isinstance(parsed_ui, dict):
                                    manifest_ui_schema = parsed_ui
                            except Exception:
                                pass

                    flow_nodes = conn.execute(
                        """
                        MATCH (n:FlowNode)
                        RETURN n.id AS id, n.label AS label, n.kind AS kind,
                               n.amount AS amount, n.period AS period,
                               n.route AS route, n.anchor_mechanism AS anchor
                        """
                    ).fetchall()
                    mechs = conn.execute("MATCH (m:Mechanism) RETURN count(m) AS n").fetchall()
                    mech_count = int(mechs[0]["n"]) if mechs else 0
                    products = conn.execute("MATCH (p:ProductState) RETURN count(p) AS n").fetchall()
                    product_count = int(products[0]["n"]) if products else 0

                    # Detect manifest-vs-content drift
                    declared_role = manifest_info.get("role", "")
                    if declared_role == "mechanism_rules" and mech_count == 0:
                        manifest_warnings.append("Manifest declares 'mechanism_rules' but 0 :Mechanism nodes exist in graph.")
                    if declared_role == "state_flow" and not flow_nodes:
                        manifest_warnings.append("Manifest declares 'state_flow' but 0 :FlowNode nodes exist in graph.")

                    if not flow_nodes:
                        if mech_count > 0:
                            if force_axis == "x":
                                # Dual transpose: mount a rules.rl Mechanism graph onto Axis X!
                                m_rows = conn.execute(
                                    """
                                    MATCH (m:Mechanism)
                                    RETURN m.id AS id, m.name AS name, m.summary AS summary,
                                           m.domain_id AS domain_id, m.domain_name AS domain_name
                                    ORDER BY m.id
                                    """
                                ).fetchall()
                                e_rows = conn.execute(
                                    """
                                    MATCH (a:Mechanism)-[r]->(b:Mechanism)
                                    WHERE type(r) IN ['EVOLVES_TO', 'CONFUSABLE_WITH']
                                    RETURN a.id AS src, b.id AS dst, type(r) AS rt,
                                           r.trigger AS trig, r.shared_surface AS surf
                                    """
                                ).fetchall()
                                t_nodes = [
                                    {
                                        "id": str(r["id"]),
                                        "label": f"{r['id']} · {r['name'] or r['id']}",
                                        "kind": "Stream",
                                        "amount": "",
                                        "period": str(r["domain_id"] or ""),
                                        "route": str(r["domain_name"] or ""),
                                        "anchor_mechanism": str(r["id"]),
                                    }
                                    for r in m_rows
                                ]
                                t_edges = []
                                for idx, r in enumerate(e_rows, 1):
                                    rt = str(r["rt"] or "EVOLVES_TO")
                                    unrecognized_edge_types.add(rt)
                                    t_edges.append({
                                        "id": f"tm{idx}",
                                        "from": str(r["src"]),
                                        "to": str(r["dst"]),
                                        "type": rt,
                                        "stream_id": str(r["src"]),
                                        "doc_id": filename,
                                        "quote": str(r["trig"] or r["surf"] or f"{r['src']} -[{rt}]-> {r['dst']}"),
                                        "enabled": True,
                                    })
                                self.load_state({
                                    "name": f"Dual Axis X · {manifest_info.get('name') or Path(filename).stem}",
                                    "description": (
                                        f"Transposed rules.rl ({filename}) onto Axis X: "
                                        f"{len(t_nodes)} mechanism nodes, {len(t_edges)} directed transitions."
                                    ),
                                    "graph_role": "transposed_rules_to_flow",
                                    "nodes": t_nodes,
                                    "edges": t_edges,
                                    "evidence": [],
                                    "unrecognized_edge_types": sorted(unrecognized_edge_types),
                                    "manifest_warnings": manifest_warnings,
                                    "ui_schema": manifest_ui_schema,
                                })
                                return {
                                    "imported_role": "transposed_rules_to_flow",
                                    "transposed": True,
                                    "filename": filename,
                                    "node_count": len(t_nodes),
                                    "edge_count": len(t_edges),
                                    "mechanism_count": mech_count,
                                    "manifest": manifest_info,
                                    "manifest_warnings": manifest_warnings,
                                }
                            return {
                                "imported_role": "mechanism_rules",
                                "filename": filename,
                                "mechanism_count": mech_count,
                                "manifest": manifest_info,
                                "manifest_warnings": manifest_warnings,
                                "message": (
                                    f"Detected a Mechanism Rule Pack ({mech_count} mechanisms). "
                                    "Load it as Axis Y (rules.rl) via the pack loader."
                                ),
                            }
                        # L1 Generic External .rl Introspection: import ANY arbitrary Neo4j Relate graph!
                        all_nodes = conn.execute(
                            "MATCH (n) RETURN elementId(n) AS eid, labels(n) AS lbls, properties(n) AS props"
                        ).fetchall()
                        if not all_nodes:
                            raise ValueError("L0_EMPTY: This .rl file contains 0 nodes.")
                        known_sys = {"GraphManifest", "FlowMeta", "MechanismPack", "Mechanism", "FlowNode", "Entity", "PaymentStream", "StateNode", "EvidenceEvent", "ProductState", "ProductTransitionNode"}
                        eid_to_nid: dict[str, str] = {}
                        nodes = []
                        for idx, row in enumerate(all_nodes, 1):
                            lbls = [str(l) for l in (row["lbls"] or [])]
                            if set(lbls) <= {"GraphManifest", "FlowMeta"}:
                                continue
                            for l in lbls:
                                if l not in known_sys:
                                    unrecognized_labels.add(l)
                            props = dict(row["props"] or {})
                            raw_name = str(props.get("id") or props.get("name") or props.get("title") or props.get("label") or f"N{idx}")
                            nid = _clean_id(raw_name, f"N{idx}")
                            existing = {n["id"] for n in nodes}
                            suf = 2
                            while nid in existing:
                                nid = f"{nid[:72]}_{suf}"
                                suf += 1
                            eid_to_nid[str(row["eid"])] = nid
                            nodes.append({
                                "id": nid,
                                "label": f"{raw_name} ({':'.join(lbls)})" if lbls else raw_name,
                                "kind": "Entity",
                                "amount": "",
                                "period": "",
                                "route": "",
                                "anchor_mechanism": "",
                            })
                        all_rels = conn.execute(
                            "MATCH (a)-[r]->(b) RETURN elementId(a) AS s, type(r) AS t, elementId(b) AS d, properties(r) AS props"
                        ).fetchall()
                        edges = []
                        for idx, row in enumerate(all_rels, 1):
                            src = eid_to_nid.get(str(row["s"]), "")
                            dst = eid_to_nid.get(str(row["d"]), "")
                            if not src or not dst:
                                continue
                            rtype = re.sub(r"[^A-Za-z0-9_]", "_", str(row["t"] or "LINKS_TO").upper())
                            if not _CUSTOM_REL_RE.match(rtype):
                                rtype = "LINKS_TO"
                            if rtype not in FLOW_EDGE_TYPES:
                                unrecognized_edge_types.add(rtype)
                            props = dict(row["props"] or {})
                            stream = props.get("stream_id")
                            enabled = props.get("enabled", True)
                            edges.append({
                                "id": f"ext{idx}",
                                "from": src,
                                "to": dst,
                                "type": rtype,
                                "stream_id": "" if stream is None else str(stream).strip(),
                                "doc_id": filename,
                                "quote": str(props.get("quote") or f"{src} -[{rtype}]-> {dst}"),
                                "enabled": enabled != 0 and str(enabled).strip().lower() not in ("0", "false"),
                            })
                        self.load_state({
                            "name": manifest_info.get("name") or f"External .rl · {Path(filename).stem}",
                            "description": (
                                f"L1 Topology-Only Import from external .rl ({filename}): "
                                f"{len(nodes)} nodes, {len(edges)} edges; preserved custom labels "
                                f"{sorted(unrecognized_labels)} and edge types {sorted(unrecognized_edge_types)}."
                            ),
                            "graph_role": "generic_external_graph",
                            "nodes": nodes,
                            "edges": edges,
                            "evidence": [],
                            "unrecognized_labels": sorted(unrecognized_labels),
                            "unrecognized_edge_types": sorted(unrecognized_edge_types),
                            "manifest_warnings": manifest_warnings,
                            "ui_schema": manifest_ui_schema,
                        })
                        return {
                            "imported_role": "generic_external_graph",
                            "compatibility_level": "L1_TOPOLOGY_ONLY",
                            "filename": filename,
                            "node_count": len(nodes),
                            "edge_count": len(edges),
                            "unrecognized_labels": sorted(unrecognized_labels),
                            "unrecognized_edge_types": sorted(unrecognized_edge_types),
                            "manifest": manifest_info,
                            "manifest_warnings": manifest_warnings,
                        }

                    meta_rows = conn.execute(
                        "MATCH (m:FlowMeta) RETURN m.name AS name, m.description AS description, m.graph_role AS role"
                    ).fetchall()
                    meta = meta_rows[0] if meta_rows else {}

                    nodes = [
                        {
                            "id": r["id"],
                            "label": r["label"] or r["id"],
                            "kind": r["kind"] or "Entity",
                            "amount": r["amount"] or "",
                            "period": r["period"] or "",
                            "route": r["route"] or "",
                            "anchor_mechanism": r["anchor"] or "B37a",
                        }
                        for r in flow_nodes
                    ]

                    # Read ALL relationships between FlowNode nodes (never silently drop custom edge types!)
                    edges = []
                    rel_rows = conn.execute(
                        """
                        MATCH (a:FlowNode)-[r]->(b:FlowNode)
                        RETURN a.id AS src, b.id AS dst, type(r) AS rel_type, r.id AS id,
                               r.orig_type AS orig_type, r.stream_id AS stream_id,
                               r.doc_id AS doc_id, r.quote AS quote, r.enabled AS enabled
                        """
                    ).fetchall()
                    for r in rel_rows:
                        rel = str(r["rel_type"] or "PAYS")
                        is_disabled = (rel == "DISABLED_FLOW_EDGE") or (r["enabled"] == 0)
                        etype = (r["orig_type"] or rel) if rel == "DISABLED_FLOW_EDGE" else rel
                        if etype not in FLOW_EDGE_TYPES:
                            if _CUSTOM_REL_RE.match(etype):
                                unrecognized_edge_types.add(etype)
                            else:
                                etype = "PAYS"
                        edges.append({
                            "id": r["id"] or f"e{len(edges) + 1}",
                            "from": r["src"],
                            "to": r["dst"],
                            "type": etype,
                            "stream_id": r["stream_id"] or "",
                            "doc_id": r["doc_id"] or "imported",
                            "quote": r["quote"] or "",
                            "enabled": not is_disabled,
                        })

                    ev_rows = conn.execute(
                        """
                        MATCH (e:EvidenceEvent)
                        RETURN e.id AS id, e.unit_id AS unit_id, e.condition_id AS condition_id,
                               e.criterion_id AS criterion_id, e.status AS status,
                               e.quote AS quote, e.scope_mode AS scope_mode
                        """
                    ).fetchall()
                    evidence = [
                        {
                            "id": r["id"] or f"ev{idx}",
                            "unit_id": r["unit_id"] or "",
                            "condition_id": r["condition_id"] or "",
                            "criterion_id": r["criterion_id"] or "",
                            "status": r["status"] or "confirmed",
                            "quote": r["quote"] or "",
                            "scope_mode": r["scope_mode"] or "explicit",
                        }
                        for idx, r in enumerate(ev_rows, 1)
                    ]

            except ValueError:
                raise
            except Exception as exc:
                raise ValueError(f"Could not read .rl file: {exc}") from exc

        role = "orthogonal_product" if (product_count > 0 or mech_count > 0) else "state_flow"
        self.load_state({
            "name": meta.get("name") or manifest_info.get("name") or Path(filename).stem,
            "description": meta.get("description") or f"Imported from {filename}",
            "graph_role": meta.get("role") or "state_flow",
            "nodes": nodes,
            "edges": edges,
            "evidence": evidence,
            "unrecognized_edge_types": sorted(unrecognized_edge_types),
            "manifest_warnings": manifest_warnings,
            "ui_schema": manifest_ui_schema,
        })
        return {
            "imported_role": role,
            "filename": filename,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "evidence_count": len(evidence),
            "mechanism_count": mech_count,
            "product_state_count": product_count,
            "unrecognized_edge_types": sorted(unrecognized_edge_types),
            "manifest": manifest_info,
            "manifest_warnings": manifest_warnings,
        }
