"""Score the prepayment workflow on paired synthetic contract variants."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import time

from review_contract import flash_client
from structmem.api import StructMemService
from structmem.prepayment import review_prepayment


def run(cases, llm):
    results = []
    with tempfile.TemporaryDirectory(prefix="prepayment_eval_") as folder:
        svc = StructMemService(str(Path(folder) / "review.rl"), mechanism_pack="project-decisions")
        try:
            for case in cases:
                for variant in ("base", "paraphrase", "counterfactual"):
                    began = time.perf_counter()
                    expected = case["expected_counterfactual"] if variant == "counterfactual" else case["expected"]
                    expected_facts = case["counterfactual_facts"] if variant == "counterfactual" else case["facts"]
                    outcome = review_prepayment(svc.store, case[variant], llm)
                    facts = outcome["facts"]
                    observed = [facts[k]["value"] or None for k in ("payment", "delivery", "refund")] + [facts["backstop"]["state"]]
                    fact_matches = sum(a == b for a, b in zip(observed, expected_facts))
                    quoted = all(
                        item["quote"] in case[variant] if item["quote"] else not item["value"]
                        for item in facts.values()
                    )
                    graph_ok = outcome["match"]["edge"] == "REVIEWS_PREPAYMENT" and outcome["match"]["id"] == expected and bool(
                        outcome["counterexamples"] and all(c["edge"] == "CONTRASTS_WITH" for c in outcome["counterexamples"])
                    )
                    question_ok = bool(outcome["questions"]) and (expected != "insufficient" or any("哪一主体必须返还" in q for q in outcome["questions"]))
                    results.append({
                        "family": case["family"], "variant": variant, "expected": expected, "actual": outcome["assessment"],
                        "expected_facts": expected_facts, "actual_facts": observed, "fact_matches": fact_matches,
                        "quote_ok": quoted, "graph_ok": graph_ok, "question_ok": question_ok,
                        "model_evidence_fields": sum("deepseek" in field.get("sources", []) for field in facts.values()),
                        "passed": outcome["assessment"] == expected and fact_matches == 4 and quoted and graph_ok and question_ok,
                        "elapsed_ms": round((time.perf_counter() - began) * 1000, 1),
                    })
        finally:
            svc.close()
    groups = [results[i:i + 3] for i in range(0, len(results), 3)]
    return {
        "source": "synthetic", "mode": "deepseek-flash" if llm else "offline",
        "rows": len(results), "families": len(groups),
        "passed": sum(r["passed"] for r in results),
        "facts_correct": sum(r["fact_matches"] for r in results),
        "facts_total": len(results) * 4,
        "model_evidence_fields": sum(r["model_evidence_fields"] for r in results),
        "paraphrase_pairs_passed": sum(a["passed"] and b["passed"] and a["actual"] == b["actual"] for a, b, _ in groups),
        "counterfactual_pairs_passed": sum(a["passed"] and c["passed"] and a["actual"] != c["actual"] for a, _, c in groups),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Use the configured DeepSeek Flash endpoint.")
    parser.add_argument("--no-cache", action="store_true", help="Request fresh responses in DeepSeek mode.")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    path = Path(__file__).resolve().parent / "data" / "contract_review_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    llm = flash_client(args.env_file) if args.env_file else None
    if llm and args.no_cache:
        llm.cache_dir = None
    report = run(cases, llm)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False))
    for row in report["results"]:
        print(f"{row['family']} {row['variant']} {row['actual']} facts={row['fact_matches']}/4 "
              f"quote={row['quote_ok']} graph={row['graph_ok']} questions={row['question_ok']} "
              f"{'PASS' if row['passed'] else 'FAIL'}")
        if not row["passed"]:
            print(f"  expected={row['expected_facts']} observed={row['actual_facts']}")
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if report["passed"] == report["rows"] else 1)


if __name__ == "__main__":
    main()
