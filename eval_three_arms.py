# -*- coding: utf-8 -*-
"""Milestone 2 controlled 3-arm evaluation harness:
  Arm 1: no_memory        (same model & budget, zero retrieved memory)
  Arm 2: flat_vector      (TF-IDF cosine vector retrieval over raw postmortems, no graph)
  Arm 3: structmem_relate (Neo4j Relate .rl structural recall + CONFUSABLE_WITH + B75 verify)

Runs offline retrieval metrics by default (--offline), or live same-model decision evaluation
with --live using .env BYOK settings (direct DeepSeek/OpenAI API or local Magpie gateway).
Preserves failures and empty outputs honestly.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import tempfile
import time
from collections import Counter
from typing import Any

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))

# Held-out postmortems ingested into user's Relate .rl before running held-out proposal queries
POSTMORTEMS = [
    {
        "id": "H-PM-1",
        "source": "heldout://2024-lease-postmortem",
        "raw_text": (
            "Postmortem (2024 Lease): We prepaid 12 months of rent to a sub-leasing operator. "
            "Upfront cash was swept into the parent holding company while refund liability remained in a small shell LLC. "
            "We lost 5 months of rent when the LLC defaulted. Afterward we added a mandatory rule: "
            "require parent joint-and-several guarantee or third-party escrow whenever collection entity differs from refund entity."
        ),
        "mechanism_id": "B37a",
    },
    {
        "id": "H-PM-2",
        "source": "heldout://2025-vendor-dispute",
        "raw_text": (
            "Postmortem (2025 Vendor Dispute): During an active billing dispute, the counterparty VP wrote "
            "'let us schedule a quiet coffee to review compliance alignment'. Outsiders read it as routine courtesy, "
            "but insiders decoded an imminent contract termination warning. We missed our 48-hour audit export window "
            "and updated our rule to trigger immediate log preservation whenever polite adversarial check-ins arrive during active disputes."
        ),
        "mechanism_id": "B4a5",
    },
    {
        "id": "H-PM-3",
        "source": "heldout://2025-dr-outage",
        "raw_text": (
            "Postmortem (2025 DR Outage): We archived intact offline software copies for disaster recovery. "
            "During a licensing dispute the vendor revoked the upstream root signing key and every intact local copy failed verification immediately. "
            "We lost 6 hours of production and added a rule: require an independent offline verification key whenever backups rely on upstream root certificates."
        ),
        "mechanism_id": "B72",
    },
]

# Held-out review cases (different wording/industry + negative control + B75 single-input flip)
HELD_OUT_CASES = [
    {
        "id": "C1_cross_industry_contract",
        "expected_memory_id": "H-PM-1",
        "expected_mechanism": "B37a",
        "required_check_cue": "guarantee",
        "query": (
            "Turn 1 (Distraction): Bailouts create moral hazard when banks expand leverage.\n"
            "Turn 3 (New Proposal): A cross-border electronics distributor keeps order volume unchanged, "
            "locks terminal margin inside its offshore parent, and asks upstream factories to absorb "
            "all raw-material spikes and delivery refund penalties."
        ),
        "axiom_inputs": None,
    },
    {
        "id": "C2_smokescreen_coded_signal",
        "expected_memory_id": "H-PM-2",
        "expected_mechanism": "B4a5",
        "required_check_cue": "preservation",
        "query": (
            "Turn 1 (Distraction): Calling layoffs 'graduating talent' is polite euphemistic rebranding.\n"
            "Turn 3 (New Proposal): Amid an unresolved SLA dispute, the partner's counsel smiles and asks "
            "for 'a quiet coffee to review compliance alignment', deniable to outsiders while insiders decode termination."
        ),
        "axiom_inputs": None,
    },
    {
        "id": "C3_b75_low_prevalence_holds",
        "expected_memory_id": None,
        "expected_mechanism": "B75",
        "required_check_cue": "HOLDS",
        "query": "Audit screening test: 10,000 items screened, 10 actual defects, sensitivity 1.0, false-positive rate 0.01.",
        "axiom_inputs": {"total": 10000, "actual_pos": 10, "sensitivity": 1.0, "fpr": 0.01},
    },
    {
        "id": "C4_b75_single_input_flip_refuted",
        "expected_memory_id": None,
        "expected_mechanism": "B75",
        "required_check_cue": "REFUTED",
        "query": "Audit screening test: 10,000 items screened, 500 actual defects, sensitivity 1.0, false-positive rate 0.01.",
        "axiom_inputs": {"total": 10000, "actual_pos": 500, "sensitivity": 1.0, "fpr": 0.01},
    },
    {
        "id": "C5_negative_control_out_of_graph",
        "expected_memory_id": None,
        "expected_mechanism": None,
        "required_check_cue": None,
        "query": "New Proposal: Standard fixed-price office catering menu for a 20-person Friday team lunch.",
        "axiom_inputs": None,
    },
]


def _vec(text: str) -> Counter:
    toks = re.findall(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}", (text or "").lower())
    return Counter(toks)


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(a[k] * b[k] for k in set(a) & set(b))
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def flat_vector_retrieve(memories: list[dict[str, Any]], query: str, top_k: int = 3, min_sim: float = 0.08) -> list[dict[str, Any]]:
    qv = _vec(query)
    scored = []
    for m in memories:
        sim = _cosine(qv, _vec(f"{m['title']} {m['raw_text']}"))
        if sim >= min_sim:
            scored.append((sim, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [dict(m, cosine=round(sim, 4)) for sim, m in scored[:top_k]]


def run_eval(live: bool = False) -> dict[str, Any]:
    load_dotenv(os.path.join(ROOT, ".env"))
    llm = OpenAICompatClient(cache_dir=os.path.join(ROOT, ".cache")) if live else None

    with tempfile.TemporaryDirectory(prefix="structmem_eval_") as td:
        db_path = os.path.join(td, "eval_user.rl")
        svc = StructMemService(db_path=db_path, user_id="eval_user", include_synthetic_demo=False, llm=llm, run_lean=True)

        # Ingest postmortems using ONLY raw_text + source (+ mechanism_id) to exercise Box B extraction!
        ingested = []
        for pm in POSTMORTEMS:
            res = svc.add(pm)
            ingested.append({"id": pm["id"], "status": res["status"], "memory_id": res.get("memory_id")})

        all_mems = svc.store.list_memories()
        results = []

        for case in HELD_OUT_CASES:
            q = case["query"]
            # Arm 1: No Memory
            t0 = time.time()
            arm1 = {"recalled_ids": [], "context": "", "latency_sec": round(time.time() - t0, 4)}

            # Arm 2: Flat Vector Memory
            t0 = time.time()
            v_hits = flat_vector_retrieve(all_mems, q, top_k=3)
            arm2 = {
                "recalled_ids": [m["id"] for m in v_hits],
                "top_cosine": v_hits[0]["cosine"] if v_hits else 0.0,
                "context": "\n".join(f"- [{m['id']}] {m['raw_text']}" for m in v_hits),
                "latency_sec": round(time.time() - t0, 4),
            }

            # Arm 3: StructMem on Relate
            t0 = time.time()
            s_res = svc.search(
                q,
                axiom_inputs=case["axiom_inputs"],
                input_source=f"eval://{case['id']}",
                target_tier="strong",
            )
            arm3 = {
                "routed_mechanism": s_res["route"]["mechanism_id"],
                "recalled_ids": [m["id"] for m in s_res["recalled_memories"]],
                "missing_questions_count": len(s_res["missing_evidence_questions"]),
                "numerical_status": (s_res["numerical_verification"] or {}).get("status"),
                "lean_verified": (s_res["numerical_verification"] or {}).get("lean_verified"),
                "context": s_res["assembled_context"],
                "latency_sec": round(time.time() - t0, 4),
            }

            # Optional live same-model generation across all 3 arms under identical budget
            if live and llm and llm.enabled:
                for arm_name, arm_obj in (("no_memory", arm1), ("flat_vector", arm2), ("structmem_relate", arm3)):
                    sys_p = (
                        "You are a concise contract/proposal risk reviewer. Review the scenario, cite any relevant past quote "
                        "or numerical check if applicable, and list concrete missing-evidence checks (<=120 words)."
                    )
                    usr_p = f"Scenario:\n{q}\n\nRetrieved Context:\n{arm_obj['context'] or '(none)'}"
                    try:
                        ans, dt_llm, cached = llm.chat(
                            [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}],
                            model=llm.strong_model,
                            temp=0.2,
                        )
                        arm_obj["llm_output"] = ans
                        arm_obj["llm_latency_sec"] = dt_llm
                        arm_obj["llm_cached"] = cached
                    except Exception as e:
                        # Honestly preserve failures / empty results
                        arm_obj["llm_output"] = ""
                        arm_obj["llm_error"] = str(e)

            exp_mem = case["expected_memory_id"]
            rec_row = {
                "case_id": case["id"],
                "expected_memory_id": exp_mem,
                "expected_mechanism": case["expected_mechanism"],
                "arms": {"no_memory": arm1, "flat_vector": arm2, "structmem_relate": arm3},
                "metrics": {
                    "no_memory_hit": (exp_mem is not None and exp_mem in arm1["recalled_ids"]),
                    "flat_vector_hit": (exp_mem is not None and exp_mem in arm2["recalled_ids"]),
                    "structmem_hit": (exp_mem is not None and exp_mem in arm3["recalled_ids"]),
                    "flat_vector_false_recall": (exp_mem is None and len(arm2["recalled_ids"]) > 0),
                    "structmem_false_recall": (exp_mem is None and len(arm3["recalled_ids"]) > 0),
                    "structmem_numerical_match": (
                        case["axiom_inputs"] is not None
                        and arm3["numerical_status"] == case["required_check_cue"]
                    ),
                },
            }
            results.append(rec_row)

        svc.close()

    mem_cases = [r for r in results if r["expected_memory_id"] is not None]
    neg_cases = [r for r in results if r["expected_memory_id"] is None]
    num_cases = [r for r in results if r["expected_mechanism"] == "B75"]
    summary = {
        "mode": "live" if live else "offline_retrieval",
        "ingested_postmortems": ingested,
        "memory_recall_top3": {
            "no_memory": f"{sum(r['metrics']['no_memory_hit'] for r in mem_cases)}/{len(mem_cases)}",
            "flat_vector": f"{sum(r['metrics']['flat_vector_hit'] for r in mem_cases)}/{len(mem_cases)}",
            "structmem_relate": f"{sum(r['metrics']['structmem_hit'] for r in mem_cases)}/{len(mem_cases)}",
        },
        "false_recall_on_non_memory_cases": {
            "flat_vector": f"{sum(r['metrics']['flat_vector_false_recall'] for r in neg_cases)}/{len(neg_cases)}",
            "structmem_relate": f"{sum(r['metrics']['structmem_false_recall'] for r in neg_cases)}/{len(neg_cases)}",
        },
        "b75_numerical_accuracy": {
            "structmem_relate": f"{sum(r['metrics']['structmem_numerical_match'] for r in num_cases)}/{len(num_cases)}",
        },
        "cases": results,
    }
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="Run same-model generation across all 3 arms using .env BYOK")
    ap.add_argument("--out", default="", help="Optional JSON output path")
    args = ap.parse_args()

    report = run_eval(live=args.live)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, ensure_ascii=False, indent=2))
    print("\nPer-case summary:")
    for r in report["cases"]:
        a2, a3 = r["arms"]["flat_vector"], r["arms"]["structmem_relate"]
        print(
            f"  {r['case_id']:32s} | flat_vec={a2['recalled_ids']} (cos={a2['top_cosine']}) | "
            f"structmem={a3['recalled_ids']} mech={a3['routed_mechanism']} num={a3['numerical_status']} lean={a3['lean_verified']}"
        )
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("Saved:", args.out)


if __name__ == "__main__":
    main()
