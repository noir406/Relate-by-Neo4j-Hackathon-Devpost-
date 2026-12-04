"""Compare advance-risk flags on the same synthetic and public contract inputs."""
import json
from pathlib import Path
import re

from eval_contract_review import run as run_synthetic
from eval_real_cases import ROOT, load_manifest, run as run_public


def flag(text):
    return bool(re.search(r"预付(?:款)?|首款|\badvance(?: payment)?\b|\bprepayment\b", text, re.I)
                and re.search(r"退还|退款|返还|保函|保证金|\brefund\b|\brepay\b|\bguarantee\b", text, re.I))


def summarize(rows):
    return {
        name: {
            "false_positives": sum(r[name] and not r["expected"] for r in rows),
            "false_negatives": sum(not r[name] and r["expected"] for r in rows),
        }
        for name in ("flat", "relate")
    }


def main():
    positive = {"transferred", "backstopped"}
    cases = json.loads((ROOT / "data/contract_review_cases.json").read_text(encoding="utf-8"))
    predicted = run_synthetic(cases, None)["results"]
    synthetic = []
    for i, row in enumerate(predicted):
        synthetic.append({
            "expected": row["expected"] in positive,
            "relate": row["actual"] in positive,
            "flat": flag(cases[i // 3][row["variant"]]),
        })
    real_cases = load_manifest()["cases"]
    public = []
    for case, row in zip(real_cases, run_public(real_cases, None)["results"], strict=True):
        text = (ROOT / case["provenance"]["text_file"]).read_text(encoding="utf-8")
        public.append({
            "expected": row["expected"]["assessment"] in positive,
            "relate": row["observed"]["assessment"] in positive,
            "flat": flag(text),
        })
    pairs = [(synthetic[i], synthetic[i + 2]) for i in range(0, len(synthetic), 3)
             if synthetic[i]["expected"] != synthetic[i + 2]["expected"]]
    print(json.dumps({
        "synthetic": {"n": len(synthetic), **summarize(synthetic)},
        "public_contracts": {"n": len(public), **summarize(public)},
        "binary_counterfactuals": {"n": len(pairs), **{
            name: sum(a[name] == a["expected"] and b[name] == b["expected"] for a, b in pairs)
            for name in ("flat", "relate")
        }},
    }, indent=2))


if __name__ == "__main__":
    main()
