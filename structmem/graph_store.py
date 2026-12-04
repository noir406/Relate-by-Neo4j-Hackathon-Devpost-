# -*- coding: utf-8 -*-
"""Neo4j Relate (.rl) embedded property-graph store using native Cypher 25."""
from __future__ import annotations

import json
import os
import time
from typing import Any

import relate


class RelateGraphStore:
    """Single-file Neo4j Relate graph store for StructMem.

    Graph Schema (Cypher 25):
      (:Bridge {id, name, domain, domain_id, one_line, theory, direction_pole})
      (:Bridge)-[:EVOLVES_TO {prob, edge_type, trigger}]->(:Bridge)
      (:Bridge)-[:CONFUSABLE_WITH {shared_s, delta_rule}]->(:Bridge)
      (:Axiom {id, name, verifier_kind, lean_theorem, summary, slots_json})-[:VERIFIES]->(:Bridge)
      (:PersonalMemory {id, title, fact, trigger_delta, outcome, verdict, domain_tag, quality_score, created_at})
        -[:ANCHORED_TO]->(:Bridge)
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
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
        rows = self._rows("MATCH (b:Bridge) RETURN count(b) AS cnt")
        return bool(rows and int(rows[0].get("cnt", 0)) > 0)

    def seed_from_json(self, seed_path: str, load_sample_memories: bool = True) -> dict[str, int]:
        if self.is_seeded():
            return self.stats()

        with open(seed_path, encoding="utf-8") as f:
            doc = json.load(f)

        for b in doc.get("bridges", []):
            self.db.execute(
                """
                CREATE (:Bridge {
                    id: $id,
                    name: $name,
                    domain: $domain,
                    domain_id: $domain_id,
                    one_line: $one_line,
                    theory: $theory,
                    direction_pole: $direction_pole
                })
                """,
                b,
            )

        for e in doc.get("edges", []):
            self.db.execute(
                """
                MATCH (u:Bridge {id: $from_id}), (v:Bridge {id: $to_id})
                CREATE (u)-[:EVOLVES_TO {prob: $prob, edge_type: $edge_type, trigger: $trigger}]->(v)
                """,
                {
                    "from_id": e["from"],
                    "to_id": e["to"],
                    "prob": float(e.get("prob", 0.0)),
                    "edge_type": e.get("edge_type", ""),
                    "trigger": e.get("trigger", ""),
                },
            )

        # Store CONFUSABLE_WITH bidirectionally so querying either side reveals the exact delta separator
        for cp in doc.get("confusable_pairs", []):
            for src, dst in ((cp["a"], cp["b"]), (cp["b"], cp["a"])):
                self.db.execute(
                    """
                    MATCH (a:Bridge {id: $src}), (b:Bridge {id: $dst})
                    CREATE (a)-[:CONFUSABLE_WITH {shared_s: $shared_s, delta_rule: $delta_rule}]->(b)
                    """,
                    {
                        "src": src,
                        "dst": dst,
                        "shared_s": cp["shared_s"],
                        "delta_rule": cp["delta_rule"],
                    },
                )

        for ax in doc.get("axioms", []):
            self.db.execute(
                """
                MATCH (b:Bridge {id: $bridge_id})
                CREATE (a:Axiom {
                    id: $id,
                    name: $name,
                    verifier_kind: $verifier_kind,
                    lean_theorem: $lean_theorem,
                    summary: $summary,
                    slots_json: $slots_json
                })-[:VERIFIES]->(b)
                """,
                {
                    "bridge_id": ax["bridge_id"],
                    "id": ax["id"],
                    "name": ax["name"],
                    "verifier_kind": ax["verifier_kind"],
                    "lean_theorem": ax["lean_theorem"],
                    "summary": ax["summary"],
                    "slots_json": json.dumps(ax.get("slots_schema", []), ensure_ascii=False),
                },
            )

        if load_sample_memories:
            for pm in doc.get("sample_personal_memories", []):
                self.insert_personal_memory(pm, quality_score=1.0)

        self.db.commit()
        return self.stats()

    def stats(self) -> dict[str, int]:
        counts = {}
        queries = {
            "bridges": "MATCH (n:Bridge) RETURN count(n) AS c",
            "evolves_edges": "MATCH ()-[r:EVOLVES_TO]->() RETURN count(r) AS c",
            "confusable_edges": "MATCH ()-[r:CONFUSABLE_WITH]->() RETURN count(r) AS c",
            "axioms": "MATCH (n:Axiom) RETURN count(n) AS c",
            "personal_memories": "MATCH (n:PersonalMemory) RETURN count(n) AS c",
        }
        for k, q in queries.items():
            rows = self._rows(q)
            counts[k] = int(rows[0]["c"]) if rows else 0
        return counts

    def get_bridge(self, bridge_id: str) -> dict[str, Any] | None:
        rows = self._rows(
            """
            MATCH (b:Bridge {id: $id})
            RETURN b.id AS id, b.name AS name, b.domain AS domain,
                   b.domain_id AS domain_id, b.one_line AS one_line,
                   b.theory AS theory, b.direction_pole AS direction_pole
            """,
            {"id": bridge_id},
        )
        return rows[0] if rows else None

    def list_bridges(self) -> list[dict[str, Any]]:
        return self._rows(
            """
            MATCH (b:Bridge)
            RETURN b.id AS id, b.name AS name, b.domain AS domain, b.one_line AS one_line
            ORDER BY b.id
            """
        )

    def insert_personal_memory(self, mem: dict[str, Any], quality_score: float = 1.0) -> dict[str, Any]:
        mem_id = mem.get("id") or f"PM-{int(time.time() * 1000)}"
        created_at = mem.get("created_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        record = {
            "id": str(mem_id),
            "bridge_id": str(mem["bridge_id"]),
            "title": str(mem["title"]).strip(),
            "fact": str(mem["fact"]).strip(),
            "trigger_delta": str(mem["trigger_delta"]).strip(),
            "outcome": str(mem["outcome"]).strip(),
            "verdict": str(mem["verdict"]).strip(),
            "domain_tag": str(mem.get("domain_tag", "general")).strip(),
            "quality_score": float(quality_score),
            "created_at": str(created_at),
        }
        self.db.execute(
            """
            MATCH (b:Bridge {id: $bridge_id})
            CREATE (m:PersonalMemory {
                id: $id,
                title: $title,
                fact: $fact,
                trigger_delta: $trigger_delta,
                outcome: $outcome,
                verdict: $verdict,
                domain_tag: $domain_tag,
                quality_score: $quality_score,
                created_at: $created_at
            })-[:ANCHORED_TO]->(b)
            """,
            record,
        )
        self.db.commit()
        return record

    def list_personal_memories(self, bridge_id: str | None = None) -> list[dict[str, Any]]:
        if bridge_id:
            return self._rows(
                """
                MATCH (m:PersonalMemory)-[:ANCHORED_TO]->(b:Bridge {id: $bridge_id})
                RETURN m.id AS id, b.id AS bridge_id, b.name AS bridge_name,
                       m.title AS title, m.fact AS fact, m.trigger_delta AS trigger_delta,
                       m.outcome AS outcome, m.verdict AS verdict, m.domain_tag AS domain_tag,
                       m.quality_score AS quality_score, m.created_at AS created_at
                ORDER BY m.created_at DESC
                """,
                {"bridge_id": bridge_id},
            )
        return self._rows(
            """
            MATCH (m:PersonalMemory)-[:ANCHORED_TO]->(b:Bridge)
            RETURN m.id AS id, b.id AS bridge_id, b.name AS bridge_name,
                   m.title AS title, m.fact AS fact, m.trigger_delta AS trigger_delta,
                   m.outcome AS outcome, m.verdict AS verdict, m.domain_tag AS domain_tag,
                   m.quality_score AS quality_score, m.created_at AS created_at
            ORDER BY m.created_at DESC
            """
        )

    def query_bridge_context(self, bridge_id: str, max_next_hops: int = 4) -> dict[str, Any]:
        """Pull full connected structural context around a routed Bridge in Relate via Cypher 25."""
        bridge = self.get_bridge(bridge_id)
        if not bridge:
            return {"bridge": None, "personal_memories": [], "confusable_decoys": [], "next_hops": [], "axioms": []}

        memories = self.list_personal_memories(bridge_id)

        decoys = self._rows(
            """
            MATCH (b:Bridge {id: $id})-[r:CONFUSABLE_WITH]->(d:Bridge)
            RETURN d.id AS decoy_id, d.name AS decoy_name, d.one_line AS decoy_one_line,
                   r.shared_s AS shared_s, r.delta_rule AS delta_rule
            """,
            {"id": bridge_id},
        )

        next_hops = self._rows(
            """
            MATCH (b:Bridge {id: $id})-[e:EVOLVES_TO]->(n:Bridge)
            RETURN n.id AS to_id, n.name AS to_name, n.one_line AS to_one_line,
                   e.prob AS prob, e.edge_type AS edge_type, e.trigger AS trigger
            ORDER BY e.prob DESC
            LIMIT $limit
            """,
            {"id": bridge_id, "limit": int(max_next_hops)},
        )

        axioms = self._rows(
            """
            MATCH (a:Axiom)-[:VERIFIES]->(b:Bridge {id: $id})
            RETURN a.id AS id, a.name AS name, a.verifier_kind AS verifier_kind,
                   a.lean_theorem AS lean_theorem, a.summary AS summary, a.slots_json AS slots_json
            """,
            {"id": bridge_id},
        )
        for ax in axioms:
            try:
                ax["slots_schema"] = json.loads(ax.pop("slots_json", "[]"))
            except Exception:
                ax["slots_schema"] = []

        return {
            "bridge": bridge,
            "personal_memories": memories,
            "confusable_decoys": decoys,
            "next_hops": next_hops,
            "axioms": axioms,
        }
