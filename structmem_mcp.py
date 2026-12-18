# -*- coding: utf-8 -*-
"""Zero-dependency Model Context Protocol (MCP) stdio server for StructMem on Neo4j Relate.

Exposes StructMem's headless Neo4j Relate (.rl) engine to any MCP-compatible AI agent
(Claude, Codex, Antigravity, custom agent loops) over JSON-RPC 2.0 stdio with zero
third-party dependencies beyond `relate-db`.

Run:
    python structmem_mcp.py --db :memory: --pack project-decisions
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Any

from structmem.api import StructMemService
from structmem.entity_graph import analyze_entity_topology, ingest_contract_entities
from structmem.llm_client import OpenAICompatClient, load_dotenv
from structmem.orthogonal import StateFlowWorkbench
from structmem.reachability import MAX_STEPS
from structmem.prepayment import review_prepayment

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "structmem-relate-mcp", "version": "1.0.0"}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "review_contract_prepayment",
        "description": (
            "Review a contract excerpt against the embedded Neo4j Relate (.rl) mechanism graph. "
            "Returns verbatim-grounded facts, PaymentStream subgraphs, structural warnings, "
            "and directed evolution checks."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Contract clauses to review."},
                "condition_evidence": {
                    "type": "object",
                    "description": "Optional per-edge / per-stream reviewer observations with verbatim quotes.",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "ingest_contract_entities",
        "description": (
            "Extract verbatim-grounded inter-entity relations (PAYS, SUBCONTRACTS_TO, SWEEPS_CASH_TO, "
            "CONTROLS, OWES_REFUND) from a contract document and persist them idempotently into the Relate .rl graph."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_id": {"type": "string", "description": "Unique document identifier."},
                "text": {"type": "string", "description": "Raw contract text."},
                "title": {"type": "string", "description": "Optional document title."},
            },
            "required": ["doc_id", "text"],
        },
    },
    {
        "name": "detect_cross_contract_cycles",
        "description": (
            "Run native Neo4j Relate Cypher variable-length path queries (*2..6) over ingested documents "
            "to detect cross-contract cash-sweep loops, circular subcontracting, and multi-hop shell chains."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_hops": {"type": "integer", "minimum": 2, "maximum": 6, "default": 6},
            },
        },
    },
    {
        "name": "workbench_load_documents",
        "description": (
            "Extract inter-entity relations from multiple raw contract documents directly into the live "
            "Axis X flow.rl workbench and project orthogonally onto the loaded Axis Y rules.rl pack."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "documents": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "doc_id": {"type": "string"},
                            "text": {"type": "string"},
                        },
                        "required": ["doc_id", "text"],
                    },
                },
                "name": {"type": "string"},
            },
            "required": ["documents"],
        },
    },
    {
        "name": "workbench_project_orthogonal",
        "description": (
            "Project the live Axis X state-transition flow.rl orthogonally onto the Axis Y rules.rl pack. "
            "Optionally loads a built-in preset ('multistream', 'cross-loop', 'subcontract-fsm', 'blank') first."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {
                    "type": "string",
                    "enum": ["multistream", "cross-loop", "subcontract-fsm", "blank"],
                },
            },
        },
    },
    {
        "name": "workbench_path_bounds",
        "description": (
            "Read-only check for a directed walk with the given relation sequence in one stream. "
            "List optional enabled edges by ID. All other enabled edges are treated as certain. "
            "Only set complete when all possible relevant edges are covered. "
            "Returns REACHABLE with witness, UNREACHABLE in a complete scope, or UNKNOWN for review."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["start", "target", "steps"],
            "additionalProperties": False,
            "properties": {
                "start": {"type": "string"},
                "target": {"type": "string"},
                "steps": {"type": "array", "minItems": 1, "maxItems": MAX_STEPS,
                          "items": {"type": "string"}},
                "uncertain_edge_ids": {"type": "array", "items": {"type": "string"}},
                "stream_id": {"type": "string", "default": ""},
                "complete": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "workbench_apply_evidence",
        "description": (
            "Apply a state-transition observation on the orthogonal workbench: either local per-unit isolation "
            "(scope_mode='explicit'), shared-entity topology broadcast along active flow.rl edges "
            "(scope_mode='entity_broadcast'), ambiguous scope check, or toggle an edge for counterfactual testing."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["add_evidence", "clear_evidence", "toggle_edge"],
                    "default": "add_evidence",
                },
                "unit_id": {"type": "string", "description": "Target stream/cycle ID or shared Entity ID."},
                "condition_id": {"type": "string", "description": "Rule condition_id on Axis Y."},
                "status": {"type": "string", "enum": ["confirmed", "refuted"]},
                "quote": {"type": "string", "description": "Verbatim evidence quote."},
                "scope_mode": {"type": "string", "enum": ["explicit", "entity_broadcast", "ambiguous", "unscoped"]},
                "edge_id": {"type": "string", "description": "Edge ID when action='toggle_edge'."},
                "enabled": {"type": "boolean", "description": "Target enabled state when action='toggle_edge'."},
            },
        },
    },
    {
        "name": "workbench_export_rl",
        "description": (
            "Export a real Neo4j Relate binary .rl file: separate Axis X ('flow'), separate Axis Y ('rules'), "
            "or composite orthogonal product ('product' with ProductState and PRODUCT_TRANSITION edges). "
            "Optionally writes directly to output_path and returns byte size + base64 preview."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["flow", "rules", "product"], "default": "product"},
                "output_path": {"type": "string", "description": "Optional local file path to write the .rl file."},
                "include_base64": {"type": "boolean", "default": False},
            },
        },
    },
]


class StructMemMCPServer:
    """Headless JSON-RPC 2.0 MCP server backed by embedded Neo4j Relate."""

    def __init__(
        self,
        service: StructMemService,
        workbench: StateFlowWorkbench | None = None,
        llm: OpenAICompatClient | None = None,
    ) -> None:
        self.service = service
        self.workbench = workbench if workbench is not None else StateFlowWorkbench()
        self.llm = llm

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        if name == "review_contract_prepayment":
            text = str(args.get("text") or "").strip()
            if not text:
                raise ValueError("'text' is required.")
            return review_prepayment(
                self.service.store,
                text,
                llm=self.llm,
                condition_evidence=args.get("condition_evidence"),
            )
        if name == "ingest_contract_entities":
            doc_id = str(args.get("doc_id") or "").strip()
            text = str(args.get("text") or "").strip()
            if not doc_id or not text:
                raise ValueError("'doc_id' and 'text' are required.")
            return ingest_contract_entities(
                self.service.store,
                doc_id,
                text,
                title=str(args.get("title") or ""),
                llm=self.llm,
            )
        if name == "detect_cross_contract_cycles":
            max_hops = int(args.get("max_hops", 6))
            return analyze_entity_topology(self.service.store, max_hops=max_hops)
        if name == "workbench_load_documents":
            docs = args.get("documents")
            if not isinstance(docs, list) or not docs:
                raise ValueError("'documents' must be a non-empty list of {doc_id, text}.")
            self.workbench.load_from_documents(
                docs,
                name=str(args.get("name") or "Multi-Document Extracted flow.rl"),
                llm=self.llm,
            )
            return self.workbench.project_onto_rules(self.service.store)
        if name == "workbench_project_orthogonal":
            if args.get("preset"):
                self.workbench.load_preset(str(args["preset"]))
            return self.workbench.project_onto_rules(self.service.store)
        if name == "workbench_path_bounds":
            return self.workbench.path_bounds(**args)
        if name == "workbench_apply_evidence":
            action = str(args.get("action") or "add_evidence")
            if action == "clear_evidence":
                self.workbench.clear_evidence()
            elif action == "toggle_edge":
                self.workbench.toggle_edge(str(args.get("edge_id") or ""), args.get("enabled"))
            else:
                self.workbench.add_evidence({
                    "unit_id": args.get("unit_id", ""),
                    "condition_id": args.get("condition_id", ""),
                    "status": args.get("status", ""),
                    "quote": args.get("quote", ""),
                    "scope_mode": args.get("scope_mode") or ("explicit" if args.get("unit_id") else "unscoped"),
                })
            return self.workbench.project_onto_rules(self.service.store)
        if name == "workbench_export_rl":
            kind = str(args.get("kind") or "product").lower()
            if kind == "flow":
                raw = self.workbench.export_flow_rl_bytes()
            elif kind == "rules":
                raw = self.workbench.export_rules_rl_bytes(self.service.store)
            elif kind == "product":
                raw = self.workbench.export_product_rl_bytes(self.service.store)
            else:
                raise ValueError(f"Unknown export kind: {kind}")
            out: dict[str, Any] = {"kind": kind, "bytes": len(raw)}
            if args.get("output_path"):
                dest = Path(str(args["output_path"]))
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                out["output_path"] = str(dest)
            if args.get("include_base64"):
                out["base64"] = base64.b64encode(raw).decode("ascii")
            return out
        raise KeyError(f"Unknown MCP tool: {name}")

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if method == "notifications/initialized":
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SPECS}}
        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") or {}
            try:
                result = self.call_tool(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                        "structuredContent": result,
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                        "isError": True,
                    },
                }
        if req_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve_stdio(self, stdin=None, stdout=None) -> None:
        inp = stdin or sys.stdin
        out = stdout or sys.stdout
        for line in inp:
            raw = line.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError as exc:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            else:
                resp = self.handle_message(msg) if isinstance(msg, dict) else None
            if resp is not None:
                out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                out.flush()


def main() -> None:
    root = Path(__file__).resolve().parent
    load_dotenv(str(root / ".env"))
    ap = argparse.ArgumentParser(description="StructMem on Neo4j Relate stdio MCP Server")
    ap.add_argument("--db", default=":memory:", help="Path to .rl database file (default :memory:)")
    ap.add_argument("--pack", default="project-decisions", help="Mechanism pack ID or JSON path")
    ap.add_argument("--user", default="mcp-agent", help="Isolated user_id inside .rl")
    ap.add_argument("--use-llm", action="store_true", help="Enable BYOK LLM from .env")
    args = ap.parse_args()

    llm = OpenAICompatClient(cache_dir=str(root / ".cache")) if args.use_llm else None
    svc = StructMemService(db_path=args.db, user_id=args.user, mechanism_pack=args.pack, llm=llm)
    try:
        StructMemMCPServer(svc, llm=llm).serve_stdio()
    finally:
        svc.close()


if __name__ == "__main__":
    main()
