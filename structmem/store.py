# -*- coding: utf-8 -*-
"""Embedded Neo4j Relate (.rl) single-file graph store with per-user isolation."""
from __future__ import annotations

import json
import time
from typing import Any

import relate

from .seed import PUBLIC_SEED


class RelateMemoryStore:
    """Single-user local Neo4j Relate (.rl) store using Cypher 25.

    Every user owns an isolated .rl file initialized from the public seed graph.
    Relate connections are thread-affine (DB-API threadsafety = 1); use from owner thread.
    """

    def __init__(self, db_path: str = ":memory:", user_id: str = "default") -> None:
        self.db_path = db_path
        self.user_id = user_id
        self.db = relate.connect(db_path)

    def close(self) -> None:
        self.db.close()

    def _rows(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        res = self.db.execute(cypher, params or {})
        out: list[dict[str, Any]] = []
        for row in res:
            if hasattr(row, "keys"):
                out.append({k: row[k] for k in row.keys()})
            elif isinstance(row, dict):
                out.append(dict(row))
            else:
                out.append({"value": row})
        return out

    def is_seeded(self) -> bool:
        rows = self._rows("MATCH (m:Mechanism) RETURN count(m) AS c")
        return bool(rows and int(rows[0].get("c", 0)) > 0)

    def init_from_seed(
        self,
        seed_doc: dict[str, Any] | None = None,
        include_synthetic_demo: bool = False,
    ) -> dict[str, int]:
        if self.is_seeded():
            return self.stats()

        doc = seed_doc or PUBLIC_SEED
        for m in doc.get("mechanisms", []):
            self.db.execute(
                """
                CREATE (:Mechanism {
                    id: $id,
                    name: $name,
                    summary: $summary,
                    required_evidence_json: $req_json
                })
                """,
                {
                    "id": m["id"],
                    "name": m["name"],
                    "summary": m["summary"],
                    "req_json": json.dumps(m.get("required_evidence", []), ensure_ascii=False),
                },
            )

        for cp in doc.get("confusable_pairs", []):
            self.db.execute(
                """
                MATCH (a:Mechanism {id: $source_id}), (b:Mechanism {id: $target_id})
                CREATE (a)-[:CONFUSABLE_WITH {
                    shared_surface: $shared_surface,
                    source_required_evidence: $source_required_evidence,
                    target_required_evidence: $target_required_evidence,
                    separator_question: $separator_question
                }]->(b)
                """,
                cp,
            )

        for e in doc.get("evolves_to", []):
            if not str(e.get("trigger") or "").strip():
                continue  # Never load empty-trigger noise edges
            self.db.execute(
                """
                MATCH (u:Mechanism {id: $from_id}), (v:Mechanism {id: $to_id})
                CREATE (u)-[:EVOLVES_TO {
                    prob: $prob,
                    trigger: $trigger,
                    evidence_note: $evidence_note
                }]->(v)
                """,
                {
                    "from_id": e["from_id"],
                    "to_id": e["to_id"],
                    "prob": float(e.get("prob", 0.0)),
                    "trigger": e["trigger"],
                    "evidence_note": e.get("evidence_note", ""),
                },
            )

        for ax in doc.get("axioms", []):
            self.db.execute(
                """
                MATCH (m:Mechanism {id: $mechanism_id})
                CREATE (a:Axiom {
                    id: $id,
                    rule_version: $rule_version,
                    name: $name,
                    verifier_kind: $verifier_kind,
                    implemented: $implemented,
                    lean_def: $lean_def,
                    summary: $summary,
                    slots_json: $slots_json
                })-[:VERIFIES]->(m)
                """,
                {
                    "mechanism_id": ax["mechanism_id"],
                    "id": ax["id"],
                    "rule_version": ax["rule_version"],
                    "name": ax["name"],
                    "verifier_kind": ax["verifier_kind"],
                    "implemented": bool(ax.get("implemented", False)),
                    "lean_def": ax["lean_def"],
                    "summary": ax["summary"],
                    "slots_json": json.dumps(ax.get("slots_schema", []), ensure_ascii=False),
                },
            )

        if include_synthetic_demo:
            for pm in doc.get("synthetic_demo_memories", []):
                self.insert_memory(pm)

        self.db.commit()
        return self.stats()

    def stats(self) -> dict[str, int]:
        queries = {
            "mechanisms": "MATCH (n:Mechanism) RETURN count(n) AS c",
            "confusable_edges": "MATCH ()-[r:CONFUSABLE_WITH]->() RETURN count(r) AS c",
            "evolves_edges": "MATCH ()-[r:EVOLVES_TO]->() RETURN count(r) AS c",
            "axioms": "MATCH (n:Axiom) RETURN count(n) AS c",
            "personal_memories": "MATCH (n:PersonalMemory) RETURN count(n) AS c",
            "pending_candidates": "MATCH (n:PendingCandidate) RETURN count(n) AS c",
            "verification_cache": "MATCH (n:VerificationCache) RETURN count(n) AS c",
        }
        return {k: int((self._rows(q) or [{"c": 0}])[0]["c"]) for k, q in queries.items()}

    def get_mechanism(self, mechanism_id: str) -> dict[str, Any] | None:
        rows = self._rows(
            """
            MATCH (m:Mechanism {id: $id})
            RETURN m.id AS id, m.name AS name, m.summary AS summary,
                   m.required_evidence_json AS req_json
            """,
            {"id": mechanism_id},
        )
        if not rows:
            return None
        row = rows[0]
        row["required_evidence"] = json.loads(row.pop("req_json", "[]"))
        return row

    def list_mechanisms(self) -> list[dict[str, Any]]:
        rows = self._rows(
            """
            MATCH (m:Mechanism)
            RETURN m.id AS id, m.name AS name, m.summary AS summary,
                   m.required_evidence_json AS req_json
            ORDER BY m.id
            """
        )
        for r in rows:
            r["required_evidence"] = json.loads(r.pop("req_json", "[]"))
        return rows

    def insert_memory(self, mem: dict[str, Any]) -> dict[str, Any]:
        mem_id = str(mem.get("id") or f"MEM-{int(time.time() * 1000)}")
        created_at = str(mem.get("created_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        rec = {
            "id": mem_id,
            "mechanism_id": str(mem["mechanism_id"]),
            "title": str(mem["title"]).strip(),
            "raw_text": str(mem["raw_text"]).strip(),
            "source": str(mem.get("source") or "user://manual").strip(),
            "fact": str(mem["fact"]).strip(),
            "trigger_condition": str(mem["trigger_condition"]).strip(),
            "outcome_or_verdict": str(mem["outcome_or_verdict"]).strip(),
            "changed_clause": str(mem.get("changed_clause") or "").strip(),
            "domain_tag": str(mem.get("domain_tag") or "general").strip(),
            "evidence_basis": str(mem.get("evidence_basis") or "").strip(),
            "synthetic": bool(mem.get("synthetic", False)),
            "created_at": created_at,
        }
        self.db.execute(
            """
            MATCH (mech:Mechanism {id: $mechanism_id})
            CREATE (p:PersonalMemory {
                id: $id,
                title: $title,
                raw_text: $raw_text,
                source: $source,
                fact: $fact,
                trigger_condition: $trigger_condition,
                outcome_or_verdict: $outcome_or_verdict,
                changed_clause: $changed_clause,
                domain_tag: $domain_tag,
                synthetic: $synthetic,
                created_at: $created_at
            })-[:ANCHORED_TO {evidence_basis: $evidence_basis}]->(mech)
            """,
            rec,
        )
        self.db.commit()
        return rec

    def insert_pending_candidate(self, cand: dict[str, Any]) -> dict[str, Any]:
        cid = str(cand.get("id") or f"CAND-{int(time.time() * 1000)}")
        created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        rec = {
            "id": cid,
            "raw_text": str(cand["raw_text"]).strip(),
            "source": str(cand.get("source") or "user://manual").strip(),
            "proposed_path": str(cand.get("proposed_path") or "").strip(),
            "reason": str(cand.get("reason") or "Out-of-graph user path saved for later review.").strip(),
            "created_at": created_at,
        }
        self.db.execute(
            """
            CREATE (:PendingCandidate {
                id: $id,
                raw_text: $raw_text,
                source: $source,
                proposed_path: $proposed_path,
                reason: $reason,
                created_at: $created_at
            })
            """,
            rec,
        )
        self.db.commit()
        return rec

    def list_memories(self, mechanism_id: str | None = None) -> list[dict[str, Any]]:
        if mechanism_id:
            return self._rows(
                """
                MATCH (p:PersonalMemory)-[a:ANCHORED_TO]->(m:Mechanism {id: $mid})
                RETURN p.id AS id, m.id AS mechanism_id, m.name AS mechanism_name,
                       p.title AS title, p.raw_text AS raw_text, p.source AS source,
                       p.fact AS fact, p.trigger_condition AS trigger_condition,
                       p.outcome_or_verdict AS outcome_or_verdict, p.changed_clause AS changed_clause,
                       p.domain_tag AS domain_tag, p.synthetic AS synthetic,
                       p.created_at AS created_at, a.evidence_basis AS evidence_basis
                ORDER BY p.created_at DESC
                """,
                {"mid": mechanism_id},
            )
        return self._rows(
            """
            MATCH (p:PersonalMemory)-[a:ANCHORED_TO]->(m:Mechanism)
            RETURN p.id AS id, m.id AS mechanism_id, m.name AS mechanism_name,
                   p.title AS title, p.raw_text AS raw_text, p.source AS source,
                   p.fact AS fact, p.trigger_condition AS trigger_condition,
                   p.outcome_or_verdict AS outcome_or_verdict, p.changed_clause AS changed_clause,
                   p.domain_tag AS domain_tag, p.synthetic AS synthetic,
                   p.created_at AS created_at, a.evidence_basis AS evidence_basis
            ORDER BY p.created_at DESC
            """
        )

    def query_mechanism_context(self, mechanism_id: str, max_next_hops: int = 3) -> dict[str, Any]:
        mech = self.get_mechanism(mechanism_id)
        if not mech:
            return {
                "mechanism": None,
                "memories": [],
                "confusable": [],
                "evolves_to": [],
                "axioms": [],
            }

        memories = self.list_memories(mechanism_id)

        confusable = self._rows(
            """
            MATCH (m:Mechanism {id: $id})-[r:CONFUSABLE_WITH]->(c:Mechanism)
            RETURN c.id AS confusable_id, c.name AS confusable_name, c.summary AS confusable_summary,
                   r.shared_surface AS shared_surface,
                   r.source_required_evidence AS target_mechanism_requires,
                   r.target_required_evidence AS confusable_mechanism_requires,
                   r.separator_question AS separator_question
            """,
            {"id": mechanism_id},
        )

        # Strictly follow recorded outgoing EVOLVES_TO direction with non-empty trigger
        evolves_to = self._rows(
            """
            MATCH (m:Mechanism {id: $id})-[e:EVOLVES_TO]->(n:Mechanism)
            RETURN n.id AS to_id, n.name AS to_name, n.summary AS to_summary,
                   e.prob AS prob, e.trigger AS trigger, e.evidence_note AS evidence_note
            ORDER BY e.prob DESC
            LIMIT $limit
            """,
            {"id": mechanism_id, "limit": int(max_next_hops)},
        )

        axioms = self._rows(
            """
            MATCH (a:Axiom)-[:VERIFIES]->(m:Mechanism {id: $id})
            RETURN a.id AS id, a.rule_version AS rule_version, a.name AS name,
                   a.verifier_kind AS verifier_kind, a.implemented AS implemented,
                   a.lean_def AS lean_def, a.summary AS summary, a.slots_json AS slots_json
            """,
            {"id": mechanism_id},
        )
        for ax in axioms:
            ax["slots_schema"] = json.loads(ax.pop("slots_json", "[]"))

        return {
            "mechanism": mech,
            "memories": memories,
            "confusable": confusable,
            "evolves_to": evolves_to,
            "axioms": axioms,
        }

    def get_cached_verification(self, cache_key: str) -> dict[str, Any] | None:
        rows = self._rows(
            """
            MATCH (c:VerificationCache {cache_key: $key})
            RETURN c.cache_key AS cache_key, c.rule_id AS rule_id, c.rule_version AS rule_version,
                   c.normalized_inputs_json AS normalized_inputs_json, c.status AS status,
                   c.result_json AS result_json, c.lean_verified AS lean_verified,
                   c.lean_witness AS lean_witness, c.created_at AS created_at
            """,
            {"key": cache_key},
        )
        if not rows:
            return None
        r = rows[0]
        r["normalized_inputs"] = json.loads(r.pop("normalized_inputs_json", "{}"))
        r["result"] = json.loads(r.pop("result_json", "{}"))
        return r

    def put_cached_verification(
        self,
        cache_key: str,
        rule_id: str,
        rule_version: str,
        normalized_inputs: dict[str, Any],
        status: str,
        result: dict[str, Any],
        lean_verified: bool,
        lean_witness: str | None,
    ) -> None:
        if self.get_cached_verification(cache_key) is not None:
            return
        self.db.execute(
            """
            CREATE (:VerificationCache {
                cache_key: $cache_key,
                rule_id: $rule_id,
                rule_version: $rule_version,
                normalized_inputs_json: $norm_json,
                status: $status,
                result_json: $res_json,
                lean_verified: $lean_verified,
                lean_witness: $lean_witness,
                created_at: $created_at
            })
            """,
            {
                "cache_key": cache_key,
                "rule_id": rule_id,
                "rule_version": rule_version,
                "norm_json": json.dumps(normalized_inputs, sort_keys=True, ensure_ascii=False),
                "status": status,
                "res_json": json.dumps(result, ensure_ascii=False),
                "lean_verified": bool(lean_verified),
                "lean_witness": lean_witness or "",
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            },
        )
        self.db.commit()
