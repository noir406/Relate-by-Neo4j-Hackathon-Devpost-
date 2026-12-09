"""Compare a flat index and directed Relate retrieval on the same contract excerpts.

Run with --manifest cases.json. The manifest contains a "cases" array. Each case
has an "id", an "input" text file relative to the manifest, and one or both of
"required_checks" and "forbidden_checks", with IDs listed by --list-checks.
Alternatively, use "required_actions" and "forbidden_actions" as objects mapping
action names to a required party name (or "" for any party). Questions can
satisfy the same action through different records. Optional "expected_assessment"
refers to the shared classification before hidden material is revealed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile

from review_contract import deepseek_client
from structmem.api import StructMemService
from structmem.evolution import match_clues
from structmem.prepayment import (
    ARRANGEMENT_CHECKS, EVOLUTION_ASSESSMENTS, SECURITY_CHECK, arrangement_check,
    normalize_text, review_fact_clues, review_prepayment,
)
from structmem.vectors import GraphTfIdfEmbedder


CANDIDATE_LIMIT = 5
QUESTION_LIMIT = 3


def load_records(store):
    """Flatten the actual Relate file into records shared by both retrieval arms."""
    records = {}

    def add(check_id, kind, question, *parts, anchor=None, trigger=None, contract=None, actions=(), distinction=None):
        if question:
            records[check_id] = {
                "id": check_id, "kind": kind, "question": question, "anchor": anchor,
                "trigger": trigger, "text": " ".join(str(part) for part in (*parts, trigger, question) if part),
                "contract": contract or {},
                "actions": actions, "distinction": distinction,
            }

    mechanisms = {row["id"]: row for row in store.list_mechanisms()}
    for key, node in mechanisms.items():
        for i, question in enumerate(node["required_evidence"], 1):
            add(f"mechanism:{key}:{i}", "mechanism", question, key, node["name"], node["summary"], anchor=key)
    for memory in store.list_memories():
        add(f"memory:{memory['id']}", "memory", memory["changed_clause"],
            memory["mechanism_id"], memory["title"], memory["raw_text"], memory["fact"],
            memory["trigger_condition"], memory["outcome_or_verdict"], anchor=memory["mechanism_id"])
    for edge in store._rows(
        """
        MATCH (a:Mechanism)-[r]->(b:Mechanism)
        WHERE type(r) IN ['CONFUSABLE_WITH', 'EVOLVES_TO']
        RETURN a.id AS source, b.id AS target, type(r) AS kind, r.condition_id AS condition_id,
               r.trigger AS trigger, r.evidence_note AS evidence_note, r.contract_json AS contract_json,
               r.separator_question AS separator_question, r.shared_surface AS shared_surface,
               r.source_required_evidence AS source_evidence, r.target_required_evidence AS target_evidence
        """
    ):
        source, target = edge["source"], edge["target"]
        endpoints = (source, mechanisms[source]["name"], target, mechanisms[target]["name"])
        if edge["kind"] == "EVOLVES_TO":
            contract = json.loads(edge["contract_json"] or "{}")
            criteria_text = [criterion[key] for criterion in contract.get("criteria", [])
                             for key in ("label", "required_artifact", "confirm_if", "prune_if")]
            add(f"condition:{edge['condition_id']}", "evolution", contract.get("required_artifact") or edge["evidence_note"],
                *endpoints, edge["evidence_note"], contract.get("confirm_if"), contract.get("prune_if"),
                contract.get("missing_proof"), *criteria_text, trigger=edge["trigger"], contract=contract)
        else:
            add(f"distinction:{source}:{target}", "distinction", edge["separator_question"],
                *endpoints, edge["shared_surface"], edge["source_evidence"], edge["target_evidence"])
            if (source, target) == ("B37a", "B46"):
                add(SECURITY_CHECK["id"], "security", SECURITY_CHECK["evidence_check"],
                    *endpoints, SECURITY_CHECK["prune_if"], trigger=SECURITY_CHECK["confirm_if"],
                    actions=SECURITY_CHECK["actions"])
            for definition in ARRANGEMENT_CHECKS.values():
                if (source, target) == ("B37a", definition["target"]):
                    add(definition["id"], "arrangement", definition["question"].format(party="the named intermediary"),
                        actions=definition["actions"], distinction=(source, target))
    return records


def reached_records(review, records):
    """Use the live review paths and include records anchored at reached mechanisms."""
    root = review["match"]["mechanism"]
    reached = {root: [root]}
    paths = {}
    for edge in review["confusable_paths"]:
        target = edge["confusable_id"]
        path = [root, target]
        reached.setdefault(target, path)
        paths[f"distinction:{root}:{target}"] = path
    for first in review["evolution_paths"]:
        for edge in (first, *first["next_checks"]):
            path = edge["path"][::2]
            reached.setdefault(path[-1], path)
            paths.setdefault(f"condition:{edge['condition_id']}", path)
    for row in review.get("evidence_checks", []):
        paths.setdefault(row["id"], row["path"][::2])
    for check_id, record in records.items():
        if record["anchor"] in reached:
            paths[check_id] = reached[record["anchor"]]
        if record["distinction"]:
            source, target = record["distinction"]
            distinction = f"distinction:{source}:{target}"
            if distinction in paths:
                paths[check_id] = paths[distinction]
    return paths


def _action_hits(rows, expected):
    return sorted(action for action, party in expected.items() if any(
        action in row["actions"] and (not party or party.casefold() == row.get("party", "").casefold())
        for row in rows
    ))


def score_arm(records, candidates, scores, priorities, required, forbidden, action_keys, matched, paths=None):
    ranked = sorted((key for key in candidates if scores[key] > 0 or priorities.get(key)),
                    key=lambda key: (-priorities.get(key, 0), -scores[key], key))
    retrieved = ranked[:CANDIDATE_LIMIT]
    questions = []
    seen = set()
    action_candidates = []
    for key in ranked:
        record = records[key]
        observation = matched.get(key, {})
        action_candidates.append({
            "id": key, "actions": record["actions"], "party": observation.get("party", ""),
        })
    for key in retrieved:
        record = records[key]
        observation = matched.get(key, {})
        question = observation.get("evidence_check", record["question"])
        identity = (question, record["trigger"])
        if identity in seen:
            continue
        seen.add(identity)
        item = {
            "id": key, "question": question, "actions": record["actions"],
            "status": "verify_trigger" if record["trigger"] else "check",
        }
        if observation:
            item.update(party=observation["party"], source_quotes=observation["clue_quotes"])
        if record["trigger"]:
            item["trigger"] = record["trigger"]
        if paths is not None:
            item["path"] = paths[key]
        questions.append(item)
        if len(questions) == QUESTION_LIMIT:
            break
    selected = {row["id"] for row in questions}
    required_actions, forbidden_actions = action_keys
    action_hits = _action_hits(questions, required_actions)
    eligible_actions = _action_hits(action_candidates, required_actions)
    top_five_actions = _action_hits(action_candidates[:CANDIDATE_LIMIT], required_actions)
    return {
        "retrieved_ids": retrieved,
        "questions": questions,
        "required_hits": sorted(required & selected),
        "forbidden_hits": sorted(forbidden & selected),
        "required_action_hits": action_hits,
        "forbidden_action_hits": _action_hits(questions, forbidden_actions),
        "missed_actions": {
            action: ("no_eligible_candidate" if action not in eligible_actions else
                     "outside_top_5" if action not in top_five_actions else "outside_top_3")
            for action in required_actions if action not in action_hits
        },
    }


def load_cases(manifest, records):
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError("The manifest must contain a nonempty cases array.")
    seen = set()
    known_actions = {action for row in records.values() for action in row["actions"]}
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError("Each case needs a nonempty id.")
        key = case["id"]
        if key in seen:
            raise ValueError(f"Duplicate case id: {key}")
        seen.add(key)
        if not isinstance(case.get("input"), str) or not case["input"].strip():
            raise ValueError(f"{key} needs an input text file.")
        for field in ("required_checks", "forbidden_checks"):
            values = case.get(field, [])
            if not isinstance(values, list) or any(not isinstance(value, str) or value not in records for value in values):
                raise ValueError(f"{key}: {field} must list known IDs from --list-checks.")
        required = set(case.get("required_checks", []))
        forbidden = set(case.get("forbidden_checks", []))
        required_actions = case.get("required_actions", {})
        forbidden_actions = case.get("forbidden_actions", {})
        for actions in (required_actions, forbidden_actions):
            if not isinstance(actions, dict) or any(action not in known_actions or not isinstance(party, str)
                                                    for action, party in actions.items()):
                raise ValueError(f"{key}: action labels must map known actions to a party name or an empty string.")
        if (not (required or forbidden or required_actions or forbidden_actions) or required & forbidden
                or required_actions.keys() & forbidden_actions.keys()):
            raise ValueError(f"{key} needs at least one label, without conflicting labels.")
        text = (manifest.parent / case["input"]).read_text(encoding="utf-8-sig")
        if not text.strip():
            raise ValueError(f"{key} has an empty input.")
        yield key, text, case.get("expected_assessment"), required, forbidden, (required_actions, forbidden_actions)


def run(store, manifest, records, llm=None):
    cases = list(load_cases(manifest, records))
    embedder = GraphTfIdfEmbedder(max_dim=2048).fit([record["text"] for record in records.values()])
    doc_vectors = {key: embedder.embed(record["text"]) for key, record in records.items()}
    rows = []
    for key, text, expected, required, forbidden, action_keys in cases:
        review = review_prepayment(store, text, llm)
        root = store.get_mechanism(review["match"]["mechanism"])
        facts = " ".join(fact["quote"] for fact in review["facts"].values() if fact["quote"])
        query_vector = embedder.embed(f"{root['name']} {root['summary']} {facts}\n{text}")
        scores = {key: sum(x * y for x, y in zip(query_vector, vector)) for key, vector in doc_vectors.items()}
        shared_ids = {key for key, record in records.items()
                      if record["kind"] == "mechanism" and record["anchor"] == root["id"]}
        priorities = {}
        observed_checks = {row["id"]: row for observation in review["payment_arrangements"]
                           if (row := arrangement_check(observation))["id"] in records}
        normalized = normalize_text(text)
        clues = review_fact_clues(normalized, review["facts"]) if review["assessment"] != "retained" else {}
        for check_id, record in records.items():
            if match_clues(record["contract"], normalized):
                priorities[check_id] = 3
            elif (clue_id := check_id.removeprefix("condition:")) in clues:
                priorities[check_id] = clues[clue_id][0]
        priorities.update({key: row["priority"] for key, row in observed_checks.items()})
        pure_flat_allowed = {key for key in records if key not in shared_ids}
        allowed = {
            key for key, record in records.items() if key not in shared_ids
            and (record["kind"] not in ("evolution", "security", "arrangement") or priorities.get(key)
                 or (record["kind"] == "evolution" and review["assessment"] in EVOLUTION_ASSESSMENTS))
        }
        paths = reached_records(review, records)
        graph_questions = {path["question"] for path in review["evidence_checks"]}
        rows.append({
            "id": key, "assessment": review["assessment"], "expected_assessment": expected,
            "mode": review["mode"],
            "structural_warnings": [w["code"] for w in review.get("structural_warnings", [])],
            "payment_stream_count": len(review.get("payment_streams", [])),
            "shared_questions": [question for question in review["questions"] if question not in graph_questions]
            + [records[key]["question"] for key in sorted(shared_ids)],
            "required_checks": sorted(required), "forbidden_checks": sorted(forbidden),
            "required_actions": action_keys[0], "forbidden_actions": action_keys[1],
            "observed_actions": sorted({action for row in observed_checks.values() for action in row["actions"]} |
                                       (set(SECURITY_CHECK["actions"]) if SECURITY_CHECK["id"] in clues else set())),
            "pure_flat": score_arm(records, pure_flat_allowed, scores, {}, required, forbidden, action_keys, {}),
            "flat": score_arm(records, allowed, scores, priorities, required, forbidden, action_keys, observed_checks),
            "graph": score_arm(records, allowed & paths.keys(), scores, priorities, required, forbidden, action_keys, observed_checks, paths),
        })
    summary = {}
    for arm in ("pure_flat", "flat", "graph"):
        checks = [question for row in rows for question in row[arm]["questions"] if "trigger" in question]
        summary[arm] = {
            "required_hits_at_3": sum(len(row[arm]["required_hits"]) for row in rows),
            "required_total": sum(len(row["required_checks"]) for row in rows),
            "required_actions_hit_at_3": sum(len(row[arm]["required_action_hits"]) for row in rows),
            "required_actions_total": sum(len(row["required_actions"]) for row in rows),
            "negative_action_cases_clean": sum(bool(row["forbidden_actions"]) and not row[arm]["forbidden_action_hits"] for row in rows),
            "negative_action_cases_total": sum(bool(row["forbidden_actions"]) for row in rows),
            "negative_cases_without_forbidden_checks": sum(
                bool(row["forbidden_checks"]) and not row[arm]["forbidden_hits"] for row in rows
            ),
            "negative_cases_total": sum(bool(row["forbidden_checks"]) for row in rows),
            "trigger_checks_marked_unverified": sum(check["status"] == "verify_trigger" for check in checks),
            "trigger_checks_total": len(checks),
        }
    paired = {}
    paired_vs_pure_flat = {}
    for labels, hits in (("required_checks", "required_hits"), ("required_actions", "required_action_hits")):
        comparisons = {"graph_more": 0, "flat_more": 0, "equal": 0}
        vs_pure = {"graph_more": 0, "pure_flat_more": 0, "equal": 0}
        for row in rows:
            if row[labels]:
                delta = len(row["graph"][hits]) - len(row["flat"][hits])
                comparisons["graph_more" if delta > 0 else "flat_more" if delta < 0 else "equal"] += 1
                delta_pure = len(row["graph"][hits]) - len(row["pure_flat"][hits])
                vs_pure["graph_more" if delta_pure > 0 else "pure_flat_more" if delta_pure < 0 else "equal"] += 1
        paired[labels] = comparisons
        paired_vs_pure_flat[labels] = vs_pure
    return {
        "pack": store.get_pack_info(),
        "mode": "llm" if llm else "offline",
        "budget": {"candidates": CANDIDATE_LIMIT, "questions": QUESTION_LIMIT},
        "arms": {
            "pure_flat": "TF-IDF over all flattened .rl records with no graph priorities, arrangement bindings, or retained-case gating.",
            "flat": "Same flattened .rl records with shared extraction rules, clue priorities, and retained-case gating (ablation of graph reachability only).",
            "graph": "Directed Neo4j Relate traversal (CONTRASTS_WITH / CONFUSABLE_WITH / EVOLVES_TO 1-2 hops) with explicit edge provenance.",
        },
        "shared_evolution_assessments": sorted(EVOLUTION_ASSESSMENTS),
        "shared_questions_use_retrieval_budget": False,
        "summary": summary,
        "paired_required_hits": paired["required_checks"],
        "paired_action_hits": paired["required_actions"],
        "paired_vs_pure_flat": paired_vs_pure_flat,
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--manifest", type=Path)
    mode.add_argument("--list-checks", action="store_true")
    parser.add_argument("--env-file", type=Path, help="Optional .env file to enable live LLM extraction.")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        llm = deepseek_client(args.env_file) if args.env_file else None
        with tempfile.TemporaryDirectory(prefix="structmem-ablation-") as folder:
            service = StructMemService(
                str(Path(folder) / "project-decisions.rl"), mechanism_pack="project-decisions",
                include_synthetic_demo=True,
            )
            try:
                records = load_records(service.store)
                result = ({key: record["question"] for key, record in sorted(records.items())}
                          if args.list_checks else run(service.store, args.manifest, records, llm))
            finally:
                service.close()
        rendered = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            args.out.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
