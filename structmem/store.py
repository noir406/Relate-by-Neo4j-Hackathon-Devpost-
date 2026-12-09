# -*- coding: utf-8 -*-
"""Embedded Neo4j Relate (.rl) single-file graph store with per-user isolation."""
from __future__ import annotations

import json
import time
from typing import Any

import relate

from .packs import LEGACY_ROUTES, load_pack, validate_pack
from .vectors import GraphTfIdfEmbedder, TextEmbedder


class RelateMemoryStore:
    """Single-user local Neo4j Relate (.rl) store using Cypher 25.

    Every user owns an isolated .rl file initialized from the public seed graph.
    Relate connections are thread-affine (DB-API threadsafety = 1); use from owner thread.
    """

    def __init__(self, db_path: str = ":memory:", user_id: str = "default") -> None:
        self.db_path = db_path
        self.user_id = user_id
        self.db = relate.connect(db_path)
        self.pack: dict[str, str] = {}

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
        rows = self._rows("MATCH (p:MechanismPack) RETURN p.id AS id, p.version AS version")
        if rows or self.is_seeded():
            self.pack = rows[0] if rows else {"id": "public-demo", "version": load_pack()["version"]}
            if seed_doc is not None and self.pack != {"id": seed_doc["id"], "version": seed_doc["version"]}:
                raise ValueError(f"This Relate file is bound to {self.pack['id']}@{self.pack['version']}. Use a separate file for the selected package.")
            if seed_doc is not None:
                self._install_edge_contracts(seed_doc)
            return self.stats()

        doc = load_pack() if seed_doc is None else seed_doc
        validate_pack(doc)
        self.pack = {"id": doc["id"], "version": doc["version"]}
        self.db.autocommit = False
        try:
            self._seed(doc, include_synthetic_demo)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        finally:
            self.db.autocommit = True
        return self.stats()

    def _install_edge_contracts(self, doc: dict[str, Any]) -> None:
        for edge in doc.get("evolves_to", []):
            if edge.get("evidence_contract"):
                self.db.execute(
                    """
                    MATCH (:Mechanism {id:$source})-[e:EVOLVES_TO]->(:Mechanism {id:$target})
                    WHERE e.condition_id = $condition AND e.trigger = $trigger
                       AND (e.contract_json IS NULL OR e.contract_json <> $contract)
                    SET e.contract_json = $contract
                    """,
                    {"source": edge["from_id"], "target": edge["to_id"], "condition": edge["condition_id"],
                     "trigger": edge["trigger"], "contract": json.dumps(edge["evidence_contract"], ensure_ascii=False)},
                )

    def _seed(self, doc: dict[str, Any], include_synthetic_demo: bool) -> None:
        self.db.execute("CREATE (:MechanismPack {id:$id, version:$version})", self.pack)
        for m in doc.get("mechanisms", []):
            self.db.execute(
                """
                CREATE (:Mechanism {
                    id: $id,
                    name: $name,
                    summary: $summary,
                    required_evidence_json: $req_json,
                    route_groups_json: $route_groups,
                    assessor: $assessor
                })
                """,
                {
                    "id": m["id"],
                    "name": m["name"],
                    "summary": m["summary"],
                    "req_json": json.dumps(m.get("required_evidence", []), ensure_ascii=False),
                    "route_groups": json.dumps(m.get("route_groups", []), ensure_ascii=False),
                    "assessor": m.get("assessor", ""),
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
                    condition_id: $condition_id,
                    trigger: $trigger,
                    evidence_note: $evidence_note,
                    contract_json: $contract_json
                }]->(v)
                """,
                {
                    "from_id": e["from_id"],
                    "to_id": e["to_id"],
                    "prob": float(e["prob"]) if e.get("prob") is not None else None,
                    "condition_id": e.get("condition_id", ""),
                    "trigger": e["trigger"],
                    "evidence_note": e.get("evidence_note", ""),
                    "contract_json": json.dumps(e["evidence_contract"], ensure_ascii=False) if e.get("evidence_contract") else None,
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
                self.insert_memory(pm, commit=False)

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
                   m.required_evidence_json AS req_json, m.route_groups_json AS route_groups_json,
                   m.assessor AS assessor
            """,
            {"id": mechanism_id},
        )
        if not rows:
            return None
        return self._mechanism(rows[0])

    def list_mechanisms(self) -> list[dict[str, Any]]:
        rows = self._rows(
            """
            MATCH (m:Mechanism)
            RETURN m.id AS id, m.name AS name, m.summary AS summary,
                   m.required_evidence_json AS req_json, m.route_groups_json AS route_groups_json,
                   m.assessor AS assessor
            ORDER BY m.id
            """
        )
        return [self._mechanism(row) for row in rows]

    def _mechanism(self, row: dict[str, Any]) -> dict[str, Any]:
        row["required_evidence"] = json.loads(row.pop("req_json", None) or "[]")
        row["route_groups"] = json.loads(row.pop("route_groups_json", None) or "[]")
        if self.pack.get("id") == "public-demo":
            row["legacy_keywords"] = LEGACY_ROUTES.get(row["id"], [])
            if row["id"] == "B37a":
                row["assessor"] = "payment_liability"
        return row

    def insert_memory(self, mem: dict[str, Any], *, commit: bool = True) -> dict[str, Any]:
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
        if commit:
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

    def get_pack_info(self) -> dict[str, str]:
        rows = self._rows("MATCH (p:MechanismPack) RETURN p.id AS id, p.version AS version")
        if rows:
            return {"id": str(rows[0].get("id") or ""), "version": str(rows[0].get("version") or "")}
        return dict(self.pack)

    def index_mechanism_vectors(self, embedder: TextEmbedder | None = None) -> dict[str, Any]:
        """Compute and persist Cypher 25 native `vector(..., FLOAT32)` embeddings on `:Mechanism` nodes inside `.rl`."""
        emb = embedder if embedder is not None else GraphTfIdfEmbedder()
        mechs = self.list_mechanisms()
        mems_by_mid: dict[str, list[str]] = {}
        for pm in self.list_memories():
            mid_k = str(pm.get("mechanism_id") or "")
            if mid_k:
                mems_by_mid.setdefault(mid_k, []).append(
                    f"{pm.get('title', '')}. {pm.get('fact', '')} {pm.get('trigger_condition', '')}"
                )

        doc_texts: list[tuple[str, str]] = []
        for m in mechs:
            req_txt = " ".join(m.get("required_evidence") or [])
            mem_txt = " ".join(mems_by_mid.get(m["id"], []))
            doc_texts.append((m["id"], f"{m['name']}. {m['summary']} {req_txt} {mem_txt}".strip()))

        if isinstance(emb, GraphTfIdfEmbedder):
            emb.fit([txt for _, txt in doc_texts])
            self.db.execute(
                "MATCH (p:MechanismPack) SET p.tfidf_state_json = $st",
                {"st": json.dumps(emb.to_state(), ensure_ascii=False)},
            )

        indexed = 0
        dim = emb.dim
        for mid_k, doc_text in doc_texts:
            vec = emb.embed(doc_text)
            if not any(vec):
                vec = [1e-6] + [0.0] * (len(vec) - 1)
            dim = len(vec)
            self.db.execute(
                f"""
                MATCH (m:Mechanism {{id: $id}})
                SET m.emb = vector($vec, {int(dim)}, FLOAT32),
                    m.emb_model = $model,
                    m.emb_dim = $dim
                """,
                {"id": mid_k, "vec": vec, "model": emb.name, "dim": int(dim)},
            )
            indexed += 1
        self.db.commit()
        return {"indexed": indexed, "model": emb.name, "dim": int(dim)}

    def _restore_tfidf_embedder(self) -> GraphTfIdfEmbedder | None:
        rows = self._rows(
            "MATCH (p:MechanismPack) WHERE p.tfidf_state_json IS NOT NULL RETURN p.tfidf_state_json AS st LIMIT 1"
        )
        if rows and rows[0].get("st"):
            return GraphTfIdfEmbedder.from_state(json.loads(rows[0]["st"]))
        return None

    def hybrid_vector_graph_search(
        self,
        query: str,
        embedder: TextEmbedder | None = None,
        top_k: int = 3,
        min_cosine: float | None = None,
    ) -> list[dict[str, Any]]:
        """Single-query Cypher 25 Hybrid Vector + Graph retrieval (`vector.similarity.cosine` + graph edges)."""
        emb = embedder
        if emb is None:
            emb = self._restore_tfidf_embedder() or GraphTfIdfEmbedder()
        elif isinstance(emb, GraphTfIdfEmbedder) and emb.dim == 0:
            restored = self._restore_tfidf_embedder()
            if restored is not None and restored.name == emb.name:
                emb = restored

        rows_meta = self._rows(
            "MATCH (m:Mechanism) WHERE m.emb IS NOT NULL RETURN m.emb_model AS model, m.emb_dim AS dim LIMIT 1"
        )
        if not rows_meta or rows_meta[0].get("model") != emb.name or (isinstance(emb, GraphTfIdfEmbedder) and emb.dim == 0):
            self.index_mechanism_vectors(emb)
            rows_meta = self._rows(
                "MATCH (m:Mechanism) WHERE m.emb IS NOT NULL RETURN m.emb_model AS model, m.emb_dim AS dim LIMIT 1"
            )
        if not rows_meta:
            return []

        q_vec = emb.embed(query)
        if not any(q_vec):
            return []
        dim = int(rows_meta[0].get("dim") or len(q_vec))
        threshold = emb.min_cosine_threshold if min_cosine is None else float(min_cosine)

        hits = self._rows(
            f"""
            MATCH (m:Mechanism)
            WHERE m.emb IS NOT NULL
            WITH m, vector.similarity.cosine(m.emb, vector($q, {dim}, FLOAT32)) AS sim
            WHERE sim >= $min_sim
            ORDER BY sim DESC
            LIMIT $k
            OPTIONAL MATCH (m)-[cp:CONFUSABLE_WITH]->(c:Mechanism)
            WITH m, sim, collect(DISTINCT c.id) AS confusable_ids
            OPTIONAL MATCH (m)-[ev:EVOLVES_TO]->(n:Mechanism)
            RETURN m.id AS mechanism_id,
                   m.name AS name,
                   sim AS cosine_sim,
                   confusable_ids AS confusable_ids,
                   collect(DISTINCT n.id) AS evolves_to_ids
            ORDER BY sim DESC
            """,
            {"q": q_vec, "min_sim": threshold, "k": int(top_k)},
        )
        return [
            {
                "mechanism_id": r["mechanism_id"],
                "name": r["name"],
                "cosine_sim": round(float(r["cosine_sim"]), 4),
                "confusable_ids": [x for x in (r.get("confusable_ids") or []) if x],
                "evolves_to_ids": [x for x in (r.get("evolves_to_ids") or []) if x],
                "embedder": emb.name,
            }
            for r in hits
        ]

    def query_mechanism_context(self, mechanism_id: str, max_next_hops: int | None = 3) -> dict[str, Any]:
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

        return {
            "mechanism": mech,
            "memories": memories,
            "confusable": confusable,
            "evolves_to": self.evolution_neighbors(mechanism_id, max_next_hops),
            "axioms": self.list_axioms(mechanism_id),
        }

    def evolution_neighbors(self, mechanism_id: str, limit: int | None = 3) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"id": mechanism_id}
        limit_clause = ""
        if limit is not None:
            limit_clause = "LIMIT $limit"
            params["limit"] = max(0, min(int(limit), 20))
        rows = self._rows(
            f"""
            MATCH (m:Mechanism {{id: $id}})-[e:EVOLVES_TO]->(n:Mechanism)
            RETURN n.id AS to_id, n.name AS to_name, n.summary AS to_summary,
                   e.prob AS prob, e.condition_id AS condition_id, e.trigger AS trigger,
                   e.evidence_note AS evidence_note, e.contract_json AS contract_json
            ORDER BY e.prob DESC, n.id, e.condition_id
            {limit_clause}
            """,
            params,
        )
        for row in rows:
            row["evidence_contract"] = json.loads(row.pop("contract_json") or "{}")
        return rows

    def list_axioms(self, mechanism_id: str | None = None) -> list[dict[str, Any]]:
        axioms = self._rows(
            """
            MATCH (a:Axiom)-[:VERIFIES]->(m:Mechanism)
            WHERE $id IS NULL OR m.id = $id
            RETURN a.id AS id, a.rule_version AS rule_version, a.name AS name,
                   a.verifier_kind AS verifier_kind, a.implemented AS implemented,
                   a.lean_def AS lean_def, a.summary AS summary, a.slots_json AS slots_json
            """,
            {"id": mechanism_id},
        )
        for ax in axioms:
            ax["slots_schema"] = json.loads(ax.pop("slots_json", "[]"))

        return axioms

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

    def record_contract_streams(
        self,
        review_id: str,
        assessment: str,
        streams: list[dict[str, Any]],
        warnings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Persist a multi-stream ContractReview -> PaymentStream -> Mechanism subgraph in Relate."""
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        known = {row["id"] for row in self._rows("MATCH (m:Mechanism) RETURN m.id AS id")}
        default_mech = "B37a" if "B37a" in known else ""

        self.db.autocommit = False
        try:
            self.db.execute(
                """
                MATCH (c:ContractReview {id: $rid, user_id: $uid})-[:HAS_STREAM]->(s:PaymentStream)
                DETACH DELETE s
                """,
                {"rid": review_id, "uid": self.user_id},
            )
            self.db.execute(
                """
                MATCH (c:ContractReview {id: $rid, user_id: $uid})
                DETACH DELETE c
                """,
                {"rid": review_id, "uid": self.user_id},
            )
            self.db.execute(
                """
                CREATE (:ContractReview {
                    id: $rid,
                    user_id: $uid,
                    assessment: $assessment,
                    stream_count: $stream_count,
                    warning_count: $warning_count,
                    updated_at: $now
                })
                """,
                {
                    "rid": review_id,
                    "uid": self.user_id,
                    "assessment": assessment,
                    "stream_count": len(streams),
                    "warning_count": len(warnings),
                    "now": now,
                },
            )
            for idx, stream in enumerate(streams, 1):
                sid = f"{review_id}:S{idx}"
                target = stream.get("target_mechanism", "")
                if target not in known:
                    target = default_mech
                finding = ",".join(stream.get("findings") or [])
                relation = stream.get("graph_relation") or "needs_evidence"
                quote = (stream.get("quotes") or [""])[0]
                self.db.execute(
                    """
                    MATCH (c:ContractReview {id: $rid, user_id: $uid})
                    CREATE (s:PaymentStream {
                        id: $sid,
                        user_id: $uid,
                        review_id: $rid,
                        ordinal: $ordinal,
                        label: $label,
                        stream_kind: $stream_kind,
                        payment_recipient: $payment_recipient,
                        refund_obligor: $refund_obligor,
                        refund_executor: $refund_executor,
                        refundable: $refundable,
                        security_beneficiary: $security_beneficiary,
                        beneficiary_side: $beneficiary_side,
                        is_template: $is_template,
                        stream_assessment: $stream_assessment,
                        finding: $finding,
                        quote: $quote
                    })
                    CREATE (c)-[:HAS_STREAM {ordinal: $ordinal}]->(s)
                    """,
                    {
                        "rid": review_id,
                        "uid": self.user_id,
                        "sid": sid,
                        "ordinal": idx,
                        "label": stream.get("label", ""),
                        "stream_kind": stream.get("stream_kind", ""),
                        "payment_recipient": stream.get("payment_recipient", ""),
                        "refund_obligor": stream.get("refund_obligor", ""),
                        "refund_executor": stream.get("refund_executor", ""),
                        "refundable": stream.get("refundable", "unspecified"),
                        "security_beneficiary": stream.get("security_beneficiary", ""),
                        "beneficiary_side": stream.get("beneficiary_side", "unknown"),
                        "is_template": bool(stream.get("is_template", False)),
                        "stream_assessment": stream.get("stream_assessment", "insufficient"),
                        "finding": finding,
                        "quote": quote,
                    },
                )
                if target:
                    self.db.execute(
                        """
                        MATCH (s:PaymentStream {id: $sid, user_id: $uid}), (m:Mechanism {id: $mid})
                        CREATE (s)-[:MAPS_TO_MECHANISM {relation: $relation, finding: $finding}]->(m)
                        """,
                        {
                            "sid": sid,
                            "uid": self.user_id,
                            "mid": target,
                            "relation": relation,
                            "finding": finding,
                        },
                    )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        finally:
            self.db.autocommit = True

        return self.query_contract_stream_graph(review_id)

    def query_contract_stream_graph(self, review_id: str) -> dict[str, Any]:
        """Read back the persisted ContractReview -> PaymentStream -> Mechanism subgraph via Cypher."""
        header_rows = self._rows(
            """
            MATCH (c:ContractReview {id: $rid, user_id: $uid})
            RETURN c.id AS id, c.assessment AS assessment,
                   c.stream_count AS stream_count, c.warning_count AS warning_count
            """,
            {"rid": review_id, "uid": self.user_id},
        )
        if not header_rows:
            return {
                "review_id": review_id,
                "user_id": self.user_id,
                "assessment": "",
                "stream_count": 0,
                "nodes": [],
                "edges": [],
                "mechanism_links": [],
                "neighbor_edges": [],
            }
        header = header_rows[0]
        stream_rows = self._rows(
            """
            MATCH (c:ContractReview {id: $rid, user_id: $uid})-[hs:HAS_STREAM]->(s:PaymentStream)
            OPTIONAL MATCH (s)-[r:MAPS_TO_MECHANISM]->(m:Mechanism)
            RETURN s.id AS stream_id, hs.ordinal AS ordinal, s.label AS label,
                   s.stream_kind AS stream_kind, s.refundable AS refundable,
                   s.refund_obligor AS refund_obligor, s.refund_executor AS refund_executor,
                   s.beneficiary_side AS beneficiary_side, s.is_template AS is_template,
                   s.stream_assessment AS stream_assessment, s.quote AS quote,
                   r.relation AS relation, r.finding AS finding,
                   m.id AS mechanism_id, m.name AS mechanism_name
            ORDER BY hs.ordinal
            """,
            {"rid": review_id, "uid": self.user_id},
        )
        neighbor_rows = self._rows(
            """
            MATCH (c:ContractReview {id: $rid, user_id: $uid})-[:HAS_STREAM]->(:PaymentStream)-[:MAPS_TO_MECHANISM]->(m:Mechanism)-[e]->(n:Mechanism)
            WHERE type(e) IN ['CONFUSABLE_WITH', 'EVOLVES_TO']
            RETURN DISTINCT m.id AS from_id, type(e) AS edge_type, n.id AS to_id, n.name AS to_name
            ORDER BY m.id, edge_type, n.id
            """,
            {"rid": review_id, "uid": self.user_id},
        )
        nodes: list[dict[str, Any]] = [
            {"id": header["id"], "kind": "ContractReview", "assessment": header["assessment"]}
        ]
        edges: list[dict[str, Any]] = []
        seen_mechs: set[str] = set()
        links: list[dict[str, Any]] = []
        for row in stream_rows:
            nodes.append({
                "id": row["stream_id"],
                "kind": "PaymentStream",
                "ordinal": row["ordinal"],
                "label": row["label"],
                "stream_kind": row["stream_kind"],
                "stream_assessment": row["stream_assessment"],
                "refundable": row["refundable"],
                "refund_obligor": row["refund_obligor"],
                "refund_executor": row["refund_executor"],
                "beneficiary_side": row["beneficiary_side"],
                "is_template": bool(row["is_template"]),
                "quote": row["quote"],
            })
            edges.append({
                "from": header["id"],
                "to": row["stream_id"],
                "label": "HAS_STREAM",
                "ordinal": row["ordinal"],
            })
            mid = row.get("mechanism_id")
            if mid:
                if mid not in seen_mechs:
                    seen_mechs.add(mid)
                    nodes.append({"id": mid, "kind": "Mechanism", "name": row.get("mechanism_name") or mid})
                edges.append({
                    "from": row["stream_id"],
                    "to": mid,
                    "label": "MAPS_TO_MECHANISM",
                    "relation": row.get("relation") or "",
                    "finding": row.get("finding") or "",
                })
                links.append({
                    "stream_id": row["stream_id"],
                    "label": row["label"],
                    "stream_assessment": row["stream_assessment"],
                    "relation": row.get("relation") or "",
                    "finding": row.get("finding") or "",
                    "mechanism_id": mid,
                    "path": [header["id"], "HAS_STREAM", row["stream_id"], "MAPS_TO_MECHANISM", mid],
                })
        return {
            "review_id": header["id"],
            "user_id": self.user_id,
            "assessment": header["assessment"],
            "stream_count": len(stream_rows),
            "nodes": nodes,
            "edges": edges,
            "mechanism_links": links,
            "neighbor_edges": neighbor_rows,
        }
