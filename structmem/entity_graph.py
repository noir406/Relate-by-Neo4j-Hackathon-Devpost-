"""Cross-contract entity topology, subcontracting chains, and cycle detection in Neo4j Relate.

Single-contract rules only see local endpoints (`payee != refunder`). Real-world
circular outsourcing, round-trip financing trade, and multi-hop cash sweeps span
multiple separate agreements (main supply contract + subcontract + treasury sweep)
that each look partial or benign in isolation.

Persisting extracted entity relations inside one Relate `.rl` file allows native
variable-length Cypher queries (`*2..6`) to detect:
  1. Directed cycles (`A -> B -> C -> A`), including cross-document loops.
  2. Multi-hop subcontracting / liability dilution chains (`depth >= 2`).
  3. Multi-hop treasury cash sweeps detached from the refund obligor.
  4. Common-control overlap between cash recipients and subcontracted shells.

Every relation edge stores `doc_id` and a verbatim `quote` verified against source text.
"""
from __future__ import annotations

import re
from typing import Any

from .llm_client import OpenAICompatClient, extract_json_object
from .prepayment import normalize_text
from .store import RelateMemoryStore


ALLOWED_RELATIONS = frozenset({
    "PAYS",
    "SUBCONTRACTS_TO",
    "SWEEPS_CASH_TO",
    "CONTROLS",
    "OWES_REFUND",
})

_CLAUSE_BREAK = re.compile(r"[;\n；。！？]+|(?<=[.!?])\s+")

_ENTITY_EN = r"(?:[A-Z][A-Za-z0-9&.'’\-]*(?:\s+(?:[A-Z][A-Za-z0-9&.'’\-]*|of|and|&)){0,5}(?:,?\s+(?:LLC|LLP|Ltd\.?|Inc\.?|Corp\.?|GmbH|PLC|Limited|Holdings|Group|Services|Company))?)"
_ENTITY_ZH = r"(?:[\u4e00-\u9fffA-Za-z0-9]{2,20}(?:有限责任公司|股份有限公司|有限公司|公司|集团|工厂|银行|平台|中心|企业))"
_ENTITY_ANY = rf"(?:{_ENTITY_ZH}|{_ENTITY_EN})"

_ALIAS_HEADER = re.compile(
    rf"(?:^|\n)\s*(?P<role>Buyer|Seller|Supplier|Contractor|Subcontractor|Purchaser|Client|Customer|甲方|乙方|丙方|买方|卖方|发包方|承包方)"
    rf"(?:\s*\([^)\n]+\)|\s*（[^）\n]+）)?\s*[:：]\s*(?P<name>[^\n；;。]+?)(?=\.?\s*(?:\n|;|$))",
    re.I,
)
_INLINE_ALIAS = re.compile(
    rf'(?P<name>{_ENTITY_EN})\s*\(\s*(?:hereinafter\s+(?:referred\s+to\s+as\s+)?)?(?:as\s+)?["“](?P<alias>[A-Za-z][A-Za-z ]{{1,24}})["”]\s*\)',
)

# General bilingual entity-relation extractors (offline reproducible baseline)
_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    # PAYS
    ("PAYS", re.compile(
        rf"(?P<src>{_ENTITY_ANY}|(?:the\s+)?(?:Buyer|Purchaser|Customer|Client|甲方|买方))\s+"
        rf"(?:shall\s+|will\s+|must\s+)?(?:pay|pays|remit|remits|wire|wires|advance|advances)\s+"
        rf"[^.;\n]{{0,70}}?\bto\s+(?:the\s+)?(?P<dst>{_ENTITY_ANY})",
        re.I,
    )),
    ("PAYS", re.compile(
        rf"(?P<src>{_ENTITY_ZH}|甲方|买方)(?:应|须|将)?向(?P<dst>{_ENTITY_ZH}|乙方|丙方)(?:支付|预付|汇入|划付)[^。；;\n]{{0,30}}(?:预付款|货款|款项|首款|资金)",
    )),
    # SUBCONTRACTS_TO
    ("SUBCONTRACTS_TO", re.compile(
        rf"(?P<src>{_ENTITY_ANY}|(?:the\s+)?(?:Seller|Supplier|Contractor|Subcontractor|乙方|承包方))\s+"
        rf"(?:hereby\s+)?(?:shall\s+|will\s+|may\s+)?(?:subcontracts?|outsources?|delegates?|assigns?\s+(?:delivery|fulfillment|performance|manufacturing|commissioning))\s+"
        rf"[^.;\n]{{0,80}}?\bto\s+(?:the\s+)?(?P<dst>{_ENTITY_ANY})",
        re.I,
    )),
    ("SUBCONTRACTS_TO", re.compile(
        rf"(?P<src>{_ENTITY_ZH}|甲方|乙方|丙方)(?:将|把)?[^。；;\n]{{0,24}}(?:转包给|分包给|外包给|委托给|交由)(?P<dst>{_ENTITY_ZH})(?:[^。；;\n]{{0,20}}(?:交付|履约|生产|实施|承建|供应))?",
    )),
    # SWEEPS_CASH_TO
    ("SWEEPS_CASH_TO", re.compile(
        rf"(?P<src>{_ENTITY_ANY}|(?:the\s+)?(?:Seller|Supplier|Contractor|Subcontractor|Operator|乙方|丙方))\s+"
        rf"(?:hereby\s+)?(?:shall\s+|will\s+|must\s+)?(?:sweeps?|pools?|remits?|transfers?|forwards?|routes?)\s+"
        rf"[^.;\n]{{0,80}}?(?:cash|funds|proceeds|receipts|rebates?|revenues?|deposits?|advances?|balances?)\s+"
        rf"[^.;\n]{{0,40}}?\b(?:back\s+)?(?:to|into)\s+(?:the\s+)?(?P<dst>{_ENTITY_ANY})",
        re.I,
    )),
    ("SWEEPS_CASH_TO", re.compile(
        rf"(?P<src>{_ENTITY_ZH}|乙方|丙方)(?:将|把)?[^。；;\n]{{0,28}}(?:资金|货款|款项|回款|余额|预付款|收益)[^。；;\n]{{0,18}}(?:归集至|回流至|划转至|上划至|转回至|汇回)(?P<dst>{_ENTITY_ZH})",
    )),
    # CONTROLS
    ("CONTROLS", re.compile(
        rf"(?P<dst>{_ENTITY_ANY})\s+is\s+(?:a\s+)?(?:wholly[-\s]owned\s+)?(?:subsidiary|shell|affiliate)\s+(?:controlled\s+by|owned\s+by|of)\s+(?:the\s+)?(?P<src>{_ENTITY_ANY})",
        re.I,
    )),
    ("CONTROLS", re.compile(
        rf"(?P<src>{_ENTITY_ANY})\s+(?:owns?\s+and\s+)?controls?\s+(?:the\s+)?(?P<dst>{_ENTITY_ANY})",
        re.I,
    )),
    ("CONTROLS", re.compile(
        rf"(?P<src>{_ENTITY_ZH})(?:实际控制|全资控股|控股)(?P<dst>{_ENTITY_ZH})",
    )),
    ("CONTROLS", re.compile(
        rf"(?P<dst>{_ENTITY_ZH})(?:系|为|是)(?P<src>{_ENTITY_ZH})(?:的)?(?:全资子公司|控股子公司|关联壳公司|控制主体)",
    )),
    # OWES_REFUND
    ("OWES_REFUND", re.compile(
        rf"(?P<src>{_ENTITY_ANY}|(?:the\s+)?(?:Seller|Supplier|Contractor|Subcontractor|乙方))\s+"
        rf"(?:shall|will|must)\s+(?:refund|repay|return)\s+[^.;\n]{{0,70}}?\bto\s+(?:the\s+)?(?P<dst>{_ENTITY_ANY}|(?:the\s+)?(?:Buyer|Purchaser|Customer|Client))",
        re.I,
    )),
    ("OWES_REFUND", re.compile(
        rf"(?P<src>{_ENTITY_ZH}|乙方|丙方)(?:应|须)?向(?P<dst>{_ENTITY_ZH}|甲方|买方)(?:退还|返还)[^。；;\n]{{0,25}}(?:预付款|款项|货款|保证金)",
    )),
)

_LLM_ENTITY_PROMPT = (
    "Extract directed inter-entity contract relations from the text. Allowed relation types: "
    "PAYS (payer -> payee of advance/payment), SUBCONTRACTS_TO (contractor -> subcontractor/delegate), "
    "SWEEPS_CASH_TO (entity sweeping/remitting/pooling funds or rebates -> treasury/parent/recipient), "
    "CONTROLS (parent/controller -> controlled subsidiary/shell), OWES_REFUND (refund obligor -> buyer). "
    "Resolve role aliases (e.g., Buyer, Seller, Party A) to the full entity name stated in the text. "
    "Copy each quote as one exact verbatim contiguous excerpt from the text. Never invent relations. "
    'Return ONLY JSON: {"relations":[{"source":"Entity A","rel":"SUBCONTRACTS_TO","target":"Entity B","quote":"..."}]}.'
)

_NOISE_LEAD = re.compile(r"^(?:the\s+|a\s+|an\s+|under\s+this\s+agreement,?\s*)", re.I)
_STOP_ENTITY = frozenset({
    "the", "this", "that", "agreement", "contract", "party", "parties",
    "bank", "account", "escrow", "funds", "proceeds", "advance", "payment",
    "buyer", "seller", "supplier", "contractor", "subcontractor", "purchaser",
    "client", "customer", "company", "operator",
})


def _entity_key(name: str) -> str:
    cleaned = _NOISE_LEAD.sub("", (name or "").strip()).strip(" .,;:\"'“”()（）")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.casefold()


def _clean_entity(name: str, aliases: dict[str, str]) -> str:
    cleaned = _NOISE_LEAD.sub("", (name or "").strip()).strip(" .,;:\"'“”()（）")
    cleaned = re.sub(r"\s+", " ", cleaned)
    # Trim common English trailing modal/auxiliary/preposition words accidentally attached under re.I
    cleaned = re.split(
        r"\s+(?:shall|will|must|may|hereby|under|pursuant|in accordance|for|with|on|at|by|within|from|as)\b",
        cleaned,
        maxsplit=1,
        flags=re.I,
    )[0].strip(" .,;:")
    key = cleaned.casefold()
    if key in aliases:
        return aliases[key]
    return cleaned


def _extract_aliases(text: str) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for m in _ALIAS_HEADER.finditer(text):
        role = m["role"].strip().casefold()
        name = _NOISE_LEAD.sub("", m["name"].strip()).strip(" .,;:")
        if name:
            aliases[role] = name
    for m in _INLINE_ALIAS.finditer(text):
        alias = m["alias"].strip().casefold()
        name = m["name"].strip(" .,;:")
        if alias and name:
            aliases[alias] = name
    return aliases


def extract_entity_relations(
    text: str,
    llm: OpenAICompatClient | None = None,
) -> list[dict[str, str]]:
    """Extract verbatim-grounded directed entity relations from one contract text."""
    text = normalize_text(text)
    aliases = _extract_aliases(text)
    relations: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(src_raw: str, rel: str, dst_raw: str, quote: str, source_tag: str) -> None:
        if rel not in ALLOWED_RELATIONS or not quote or quote not in text:
            return
        src = _clean_entity(src_raw, aliases)
        dst = _clean_entity(dst_raw, aliases)
        sk, dk = _entity_key(src), _entity_key(dst)
        if not sk or not dk or sk == dk:
            return
        if sk in _STOP_ENTITY or dk in _STOP_ENTITY:
            return
        sig = (sk, rel, dk)
        if sig in seen:
            return
        seen.add(sig)
        relations.append({
            "source_key": sk,
            "source": src,
            "rel": rel,
            "target_key": dk,
            "target": dst,
            "quote": quote,
            "extractor": source_tag,
        })

    if llm is not None:
        answer, _, _ = llm.chat(
            [{"role": "system", "content": _LLM_ENTITY_PROMPT}, {"role": "user", "content": text}],
            temp=0,
        )
        payload = extract_json_object(answer)
        raw_rels = payload.get("relations") if isinstance(payload, dict) else None
        if isinstance(raw_rels, list):
            for row in raw_rels:
                if not isinstance(row, dict):
                    continue
                _add(
                    str(row.get("source") or ""),
                    str(row.get("rel") or "").strip().upper(),
                    str(row.get("target") or ""),
                    str(row.get("quote") or "").strip(),
                    "llm",
                )

    for raw_clause in _CLAUSE_BREAK.split(text):
        clause = raw_clause.strip()
        if not clause:
            continue
        for rel, pattern in _PATTERNS:
            for match in pattern.finditer(clause):
                _add(match["src"], rel, match["dst"], clause, "pattern")

    return relations


def _ensure_entity(store: RelateMemoryStore, key: str, name: str) -> None:
    rows = store._rows(
        "MATCH (e:Entity {key: $key, user_id: $uid}) RETURN e.key AS k",
        {"key": key, "uid": store.user_id},
    )
    if not rows:
        store.db.execute(
            "CREATE (:Entity {key: $key, name: $name, user_id: $uid})",
            {"key": key, "name": name, "uid": store.user_id},
        )


def ingest_contract_entities(
    store: RelateMemoryStore,
    doc_id: str,
    text: str,
    *,
    title: str = "",
    llm: OpenAICompatClient | None = None,
) -> dict[str, Any]:
    """Persist verbatim-grounded entity relations for one contract into Relate (idempotent per doc_id)."""
    relations = extract_entity_relations(text, llm=llm)
    store.db.autocommit = False
    try:
        # Idempotent replace for this (doc_id, user_id)
        for rel_type in sorted(ALLOWED_RELATIONS):
            store.db.execute(
                f"MATCH (:Entity {{user_id: $uid}})-[r:{rel_type} {{doc_id: $doc_id, user_id: $uid}}]->(:Entity {{user_id: $uid}}) DELETE r",
                {"doc_id": doc_id, "uid": store.user_id},
            )
        store.db.execute(
            "MATCH (d:ContractDoc {id: $doc_id, user_id: $uid}) DETACH DELETE d",
            {"doc_id": doc_id, "uid": store.user_id},
        )
        store.db.execute(
            "CREATE (:ContractDoc {id: $doc_id, user_id: $uid, title: $title, relation_count: $cnt})",
            {"doc_id": doc_id, "uid": store.user_id, "title": title or doc_id, "cnt": len(relations)},
        )
        for row in relations:
            _ensure_entity(store, row["source_key"], row["source"])
            _ensure_entity(store, row["target_key"], row["target"])
            rel_type = row["rel"]
            store.db.execute(
                f"""
                MATCH (a:Entity {{key: $sk, user_id: $uid}}), (b:Entity {{key: $dk, user_id: $uid}})
                CREATE (a)-[:{rel_type} {{doc_id: $doc_id, user_id: $uid, quote: $quote, extractor: $ext}}]->(b)
                """,
                {
                    "sk": row["source_key"],
                    "dk": row["target_key"],
                    "uid": store.user_id,
                    "doc_id": doc_id,
                    "quote": row["quote"],
                    "ext": row["extractor"],
                },
            )
        store.db.commit()
    except Exception:
        store.db.rollback()
        raise
    finally:
        store.db.autocommit = True

    return {"doc_id": doc_id, "title": title or doc_id, "relations": relations}


def _canonical_cycle_sig(keys: list[str], rels: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Canonical rotation of an elementary cycle so A->B->C->A and B->C->A->B deduplicate cleanly."""
    core = keys[:-1]
    n = len(core)
    best_i = min(range(n), key=lambda i: (core[i:] + core[:i], rels[i:] + rels[:i]))
    return tuple(core[best_i:] + core[:best_i]), tuple(rels[best_i:] + rels[:best_i])


def analyze_entity_topology(store: RelateMemoryStore, max_hops: int = 6) -> dict[str, Any]:
    """Run native Relate variable-length Cypher queries to detect cycles, shell chains, and cash-sweep detachment."""
    max_h = max(2, min(int(max_hops), 8))
    uid = store.user_id

    # 1. Directed cycles across PAYS / SUBCONTRACTS_TO / SWEEPS_CASH_TO (2..max_h hops)
    cycle_rows = store._rows(
        f"""
        MATCH p = (a:Entity {{user_id: $uid}})-[:PAYS|SUBCONTRACTS_TO|SWEEPS_CASH_TO*2..{max_h}]->(a)
        RETURN [n IN nodes(p) | n.key] AS keys,
               [n IN nodes(p) | n.name] AS names,
               [r IN relationships(p) | type(r)] AS rels,
               [r IN relationships(p) | r.doc_id] AS docs,
               [r IN relationships(p) | r.quote] AS quotes
        """,
        {"uid": uid},
    )
    cycles: list[dict[str, Any]] = []
    seen_cycles: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()
    for row in cycle_rows:
        keys, names, rels, docs, quotes = row["keys"], row["names"], row["rels"], row["docs"], row["quotes"]
        # Filter out figure-8 non-elementary walks (interior repeated vertex)
        if len(keys) < 3 or len(set(keys[:-1])) != len(keys) - 1:
            continue
        sig = _canonical_cycle_sig(keys, rels)
        if sig in seen_cycles:
            continue
        seen_cycles.add(sig)
        rel_set = set(rels)
        if "SUBCONTRACTS_TO" in rel_set and rel_set & {"SWEEPS_CASH_TO", "PAYS"}:
            kind = "circular_outsourcing_cash_loop"
        elif rel_set == {"SUBCONTRACTS_TO"}:
            kind = "circular_subcontract_loop"
        else:
            kind = "circular_payment_loop"
        unique_docs = list(dict.fromkeys(docs))
        cycles.append({
            "kind": kind,
            "hops": len(rels),
            "entities": names,
            "relations": rels,
            "doc_ids": unique_docs,
            "cross_document": len(unique_docs) >= 2,
            "steps": [
                {"from": names[i], "rel": rels[i], "to": names[i + 1], "doc_id": docs[i], "quote": quotes[i]}
                for i in range(len(rels))
            ],
        })

    # 2. Multi-hop subcontracting / liability dilution chains (2..max_h hops, acyclic)
    chain_rows = store._rows(
        f"""
        MATCH p = (a:Entity {{user_id: $uid}})-[:SUBCONTRACTS_TO*2..{max_h}]->(leaf:Entity {{user_id: $uid}})
        WHERE a.key <> leaf.key
        RETURN [n IN nodes(p) | n.key] AS keys,
               [n IN nodes(p) | n.name] AS names,
               [r IN relationships(p) | r.doc_id] AS docs,
               [r IN relationships(p) | r.quote] AS quotes,
               length(p) AS hops
        ORDER BY hops DESC
        """,
        {"uid": uid},
    )
    chains: list[dict[str, Any]] = []
    seen_chains: set[tuple[str, ...]] = set()
    for row in chain_rows:
        keys = row["keys"]
        if len(set(keys)) != len(keys):
            continue
        kt = tuple(keys)
        if kt in seen_chains:
            continue
        seen_chains.add(kt)
        unique_docs = list(dict.fromkeys(row["docs"]))
        chains.append({
            "shell_depth": int(row["hops"]),
            "entities": row["names"],
            "doc_ids": unique_docs,
            "cross_document": len(unique_docs) >= 2,
            "quotes": row["quotes"],
        })

    # 3. Multi-hop cash sweeps moving buyer payment upstream away from the initial collector
    sweep_rows = store._rows(
        f"""
        MATCH p = (buyer:Entity {{user_id: $uid}})-[:PAYS]->(collector:Entity {{user_id: $uid}})-[:SWEEPS_CASH_TO*1..{max_h - 1}]->(treasury:Entity {{user_id: $uid}})
        WHERE buyer.key <> treasury.key
        OPTIONAL MATCH (treasury)-[rf:OWES_REFUND {{user_id: $uid}}]->(buyer)
        RETURN buyer.name AS buyer, collector.name AS collector, treasury.name AS treasury,
               [n IN nodes(p) | n.name] AS names,
               [r IN relationships(p) | type(r)] AS rels,
               [r IN relationships(p) | r.doc_id] AS docs,
               [r IN relationships(p) | r.quote] AS quotes,
               count(rf) AS direct_refund_edges
        """,
        {"uid": uid},
    )
    detached_sweeps: list[dict[str, Any]] = []
    seen_sweeps: set[tuple[str, ...]] = set()
    for row in sweep_rows:
        if int(row["direct_refund_edges"] or 0) > 0:
            continue
        sig = tuple(row["names"])
        if sig in seen_sweeps:
            continue
        seen_sweeps.add(sig)
        unique_docs = list(dict.fromkeys(row["docs"]))
        detached_sweeps.append({
            "buyer": row["buyer"],
            "collector": row["collector"],
            "ultimate_treasury": row["treasury"],
            "path_entities": row["names"],
            "relations": row["rels"],
            "doc_ids": unique_docs,
            "cross_document": len(unique_docs) >= 2,
            "quotes": row["quotes"],
        })

    # 4. Common-control overlap: entity controlling a subcontracted shell ALSO receives swept cash or buyer payment
    control_rows = store._rows(
        """
        MATCH (ctrl:Entity {user_id: $uid})-[c:CONTROLS {user_id: $uid}]->(shell:Entity {user_id: $uid})
        MATCH (shell)-[sw:SWEEPS_CASH_TO {user_id: $uid}]->(ctrl)
        RETURN ctrl.name AS controller, shell.name AS shell,
               c.doc_id AS control_doc, c.quote AS control_quote,
               sw.doc_id AS sweep_doc, sw.quote AS sweep_quote
        """,
        {"uid": uid},
    )

    docs_count = int((store._rows("MATCH (d:ContractDoc {user_id: $uid}) RETURN count(d) AS c", {"uid": uid}) or [{"c": 0}])[0]["c"])
    entity_count = int((store._rows("MATCH (e:Entity {user_id: $uid}) RETURN count(e) AS c", {"uid": uid}) or [{"c": 0}])[0]["c"])

    return {
        "user_id": uid,
        "documents_ingested": docs_count,
        "entities_count": entity_count,
        "cycles": cycles,
        "subcontract_chains": chains,
        "detached_cash_sweeps": detached_sweeps,
        "controlled_shell_sweeps": control_rows,
        "has_structural_loop": bool(cycles),
    }
