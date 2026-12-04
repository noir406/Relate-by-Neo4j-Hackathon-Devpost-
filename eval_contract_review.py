"""Compare the contract workflow on synthetic groups with paired changes."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import tempfile
import time

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv


def run(cases: list[dict[str, str]], llm: OpenAICompatClient | None, pack: str | None = None) -> dict:
    results = []
    with tempfile.TemporaryDirectory(prefix="contract_review_") as folder:
        options = {"mechanism_pack": pack} if pack else {}
        service = StructMemService(str(Path(folder) / "review.rl"), include_synthetic_demo=True, llm=llm, run_lean=False, **options)
        try:
            for case in cases:
                for variant in ("separated", "paraphrase", "retained", "unclear"):
                    start = time.perf_counter()
                    answer = service.search(case[variant])
                    elapsed = (time.perf_counter() - start) * 1000
                    review = answer.get("payment_liability_review") or {}
                    retrieved = any(m["mechanism_id"] == "B37a" for m in answer["recalled_memories"])
                    expected_recall = variant in ("separated", "paraphrase")
                    expected_review = "separated" if expected_recall else variant
                    questions = answer["missing_evidence_questions"]
                    decision_ok = (
                        retrieved == expected_recall
                        and review.get("status") == expected_review
                        and (variant != "unclear" or bool(review.get("question") in questions))
                    ) if review else None
                    results.append({
                        "group": case["id"],
                        "variant": variant,
                        "expected_recall": expected_recall,
                        "retrieved": retrieved,
                        "expected_review": expected_review,
                        "review": review,
                        "decision_ok": decision_ok,
                        "mechanism": answer["route"]["mechanism_id"],
                        "extraction": answer["event_facts"]["method"],
                        "questions": questions,
                        "elapsed_ms": round(elapsed, 1),
                    })
        finally:
            service.close()
    summaries: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for row in results:
        summary = summaries[row["variant"]]
        summary[0] += row["retrieved"] == row["expected_recall"]
        summary[1] += row["decision_ok"] is True
        summary[2] += 1
        summary[3] += row["decision_ok"] is not None
    return {
        "groups": len(cases),
        "mode": "live" if llm else "offline",
        "summary": {
            k: {"recall_behavior_correct": v[0], "decision_correct": v[1] if v[3] else None, "total": v[2]}
            for k, v in summaries.items()
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("data") / "contract_review_cases.json")
    parser.add_argument("--env-file", type=Path, help="Enable live extraction using this environment file")
    parser.add_argument("--pack", help="Test this package instead of the original public demo seed")
    parser.add_argument("--limit", type=int, help="Evaluate only the first N groups")
    parser.add_argument("--out", type=Path, help="Save all observations as JSON")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit is not None:
        cases = cases[:args.limit]
    llm = None
    if args.env_file:
        load_dotenv(str(args.env_file))
        llm = OpenAICompatClient(cache_dir=".cache/contract_review", timeout_sec=18.0, disable_thinking=True)
        if not llm.enabled:
            parser.error("Live mode needs a configured model provider")
    report = run(cases, llm, args.pack)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    for row in report["results"]:
        status = row["review"].get("status", "unavailable")
        print(f"{row['group']:16} {row['variant']:12} {status:11} "
              f"recall={row['retrieved']!s:5} extractor={row['extraction']} ms={row['elapsed_ms']}")
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
