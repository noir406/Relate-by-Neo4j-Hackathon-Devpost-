"""Score the prepayment workflow on verified public contract materials.

Unlike eval_contract_review.py (paired synthetic variants), this evaluator uses
one real public contract per row. Every row carries page-level provenance and a
human-verified expected reading; the check is whether the system's four facts,
boundary decision, quotes, Relate edge and follow-up questions agree with it.

Run offline:
    python -X utf8 -B eval_real_cases.py
With DeepSeek Flash extraction (needs an env file with LLM_BASE_URL / LLM_API_KEY):
    python -X utf8 -B eval_real_cases.py --env-file .env --no-cache
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import time

from review_contract import deepseek_client
from structmem.api import StructMemService
from structmem.prepayment import review_prepayment


ROOT = Path(__file__).resolve().parent
DEFAULT_MANIFEST = ROOT / "data" / "real_cases" / "manifest.json"


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not manifest.get("cases"):
        raise ValueError("真实材料清单为空。")
    for case in manifest["cases"]:
        text_path = ROOT / case["provenance"]["text_file"]
        if not text_path.exists():
            raise FileNotFoundError(f"缺少真实合同文本：{text_path}")
        if case["expected"]["backstop_state"] not in ("missing", "none", "covered", "unclear"):
            raise ValueError(f"{case['id']} 的 backstop_state 非法。")
    return manifest


def run(cases: list[dict], llm) -> dict:
    results = []
    with tempfile.TemporaryDirectory(prefix="prepayment_real_") as folder:
        svc = StructMemService(str(Path(folder) / "real_review.rl"), mechanism_pack="project-decisions")
        try:
            for case in cases:
                text = (ROOT / case["provenance"]["text_file"]).read_text(encoding="utf-8")
                began = time.perf_counter()
                outcome = review_prepayment(svc.store, text, llm)
                facts = outcome["facts"]
                exp = case["expected"]
                observed = {
                    "assessment": outcome["assessment"],
                    "payment": facts["payment"]["value"] or None,
                    "delivery": facts["delivery"]["value"] or None,
                    "refund": facts["refund"]["value"] or None,
                    "backstop_state": facts["backstop"]["state"],
                }
                expected = {key: exp[key] for key in ("assessment", "payment", "delivery", "refund", "backstop_state")}
                checks = {
                    "assessment": observed["assessment"] == expected["assessment"],
                    "payment": observed["payment"] == expected["payment"],
                    "delivery": observed["delivery"] == expected["delivery"],
                    "refund": observed["refund"] == expected["refund"],
                    "backstop": observed["backstop_state"] == expected["backstop_state"],
                    "quote_verbatim": all(
                        (not row.get("quote")) or row["quote"] in text for row in facts.values()
                    ),
                    "graph": outcome["match"]["edge"] == "REVIEWS_PREPAYMENT"
                    and outcome["match"]["id"] == expected["assessment"]
                    and all(row["edge"] == "CONTRASTS_WITH" for row in outcome["counterexamples"]),
                    "questions": bool(outcome["questions"]),
                    # A covered prepayment backstop must never be justified by a
                    # performance-bond clause: that is the confusion this corpus targets.
                    "no_bond_as_backstop": not (
                        facts["backstop"]["state"] == "covered"
                        and "履约保证金" in (facts["backstop"].get("value") or "")
                    ),
                }
                results.append({
                    "id": case["id"],
                    "title": case["title"],
                    "material_type": case["material_type"],
                    "expected": expected,
                    "observed": observed,
                    "checks": checks,
                    "passed": all(checks.values()),
                    "elapsed_ms": round((time.perf_counter() - began) * 1000, 1),
                })
        finally:
            svc.close()
    total = sum(1 for row in results for ok in row["checks"].values())
    return {
        "source": "public-contracts",
        "mode": "deepseek-flash" if llm else "offline",
        "rows": len(results),
        "passed": sum(row["passed"] for row in results),
        "checks_correct": sum(1 for row in results for ok in row["checks"].values() if ok),
        "checks_total": total,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--env-file", type=Path, help="Use the configured DeepSeek Flash endpoint.")
    parser.add_argument("--no-cache", action="store_true", help="Request fresh responses in DeepSeek mode.")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    manifest = load_manifest(args.manifest)
    llm = deepseek_client(args.env_file) if args.env_file else None
    if llm and args.no_cache:
        llm.cache_dir = None
    report = run(manifest["cases"], llm)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False))
    for row in report["results"]:
        failed = [name for name, ok in row["checks"].items() if not ok]
        print(f"{row['id']} {row['observed']['assessment']} checks={sum(row['checks'].values())}/{len(row['checks'])} "
              f"{'PASS' if row['passed'] else 'FAIL ' + ','.join(failed)}")
        if not row["passed"]:
            print(f"  expected={row['expected']}")
            print(f"  observed={row['observed']}")
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if report["passed"] == report["rows"] else 1)


if __name__ == "__main__":
    main()
