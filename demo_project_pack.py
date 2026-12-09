"""Replay the first mechanism package against real Relate with synthetic material."""
from __future__ import annotations

from pathlib import Path
import tempfile

from structmem.api import StructMemService


ROLLOVER_QUOTE = "New deposits for unshipped machines are paying refunds on older orders."
DEPENDENCY_QUOTE = "The cash forecast shows that old refunds cannot be paid on time without new customer receipts."
EXIT_QUOTE = "Without the next round, the reserved manufacturing line will be canceled permanently on June 30."
NO_REPLACEMENT_QUOTE = "No committed replacement financing or replacement production slot is available before June 30."
POOLING_QUOTE = "Old and new projects are recorded in the same pooling ledger."
PROPOSAL = (
    "The equipment marketplace collects buyer deposits. Refund liability stays with the supplier. "
    + " ".join((ROLLOVER_QUOTE, DEPENDENCY_QUOTE, EXIT_QUOTE, NO_REPLACEMENT_QUOTE))
)
REVIEWER_EVIDENCE = {
    "current_receipts_pay_old_obligations": {"observations": [
        {"criterion_id": "prior_payout", "status": "confirmed", "quote": ROLLOVER_QUOTE},
        {"criterion_id": "rollover_dependency", "status": "confirmed", "quote": DEPENDENCY_QUOTE},
    ]},
    "rollover_shortfall_forces_exit": {"observations": [
        {"criterion_id": "irreversible_deadline", "status": "confirmed", "quote": EXIT_QUOTE},
        {"criterion_id": "no_replacement", "status": "confirmed", "quote": NO_REPLACEMENT_QUOTE},
    ]},
}
STRATA = [
    {"a_success": 30, "a_total": 100, "b_success": 2, "b_total": 10},
    {"a_success": 9, "a_total": 10, "b_success": 80, "b_total": 100},
]

def show_evidence_acceptance(service: StructMemService) -> None:
    condition = "current_receipts_pay_old_obligations"
    for judgment in ("confirmed", "refuted"):
        result = service.search(POOLING_QUOTE, mechanism_id="B37a",
                                condition_evidence={condition: {"status": judgment, "quote": POOLING_QUOTE}})
        edge = next(row for row in result["conditional_next_steps"] if row["condition_id"] == condition)
        assert edge["acceptance_verdict"] == "clue_only_insufficient"
        assert result["confirmed_evolution_paths"] == []
        print(f"Pooling ledger submitted as {judgment}: {edge['acceptance_verdict']}")
        print(f"  {edge['required_artifact']}")

    rebuttal = "The ledger shows that independent reserves paid old refunds."
    result = service.search(f"{PROPOSAL} {rebuttal}", mechanism_id="B37a", condition_evidence={
        **REVIEWER_EVIDENCE,
        condition: {**REVIEWER_EVIDENCE[condition]["observations"][0], "counter_quote": rebuttal},
    })
    [conflict] = result["evidence_conflicts"]
    assert result["confirmed_evolution_paths"] == []
    print("Same-edge evidence conflict:", " -> ".join(conflict["mechanism_ids"]))
    for observation in conflict["observations"]:
        print(f"  {observation['criterion_id']} | {observation['status']} | {observation['quote']}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="project_pack_demo_") as folder:
        service = StructMemService(
            str(Path(folder) / "project.rl"), mechanism_pack="project-decisions", include_synthetic_demo=True,
        )
        try:
            print("Package:", service.store.pack, service.store.stats())
            first = service.search(PROPOSAL)
            assert first["route"]["mechanism_id"] == "B37a"
            assert first["confirmed_evolution_paths"] == []
            print("Before confirmation:", [m["title"] for m in first["recalled_memories"]])
            print("Boundary:", next(c["separator_question"] for c in first["confusable_comparisons"] if c["confusable_id"] == "B46"))
            show_evidence_acceptance(service)

            partial = service.search(PROPOSAL, condition_evidence={
                "current_receipts_pay_old_obligations": REVIEWER_EVIDENCE["current_receipts_pay_old_obligations"]["observations"][0],
            })
            assert partial["confirmed_evolution_paths"] == []
            step = next(row for row in partial["conditional_next_steps"] if row["to_id"] == "B38")
            for criterion in step["criterion_checks"]:
                print(f"  {criterion['id']} | {criterion['status']}")

            confirmed = service.search(PROPOSAL, condition_evidence=REVIEWER_EVIDENCE)
            for path in confirmed["confirmed_evolution_paths"]:
                print("Confirmed path:", " -> ".join(path["mechanism_ids"]))
                for step in path["steps"]:
                    for criterion in step["criterion_checks"]:
                        print(f"  {criterion['id']} | {criterion['observations'][0]['quote']}")
                for case in path["recalled_memories"]:
                    print("  Prior case:", case["domain_tag"], "-", case["title"])
                    print("  Check:", case["changed_clause"])
            assert any(path["mechanism_ids"] == ["B37a", "B38", "B78"] for path in confirmed["confirmed_evolution_paths"])

            facility = "An independent standby facility can keep production running before June 30."
            counterfactual = PROPOSAL.replace(NO_REPLACEMENT_QUOTE, facility)
            changed = service.search(counterfactual, condition_evidence={
                **REVIEWER_EVIDENCE,
                "rollover_shortfall_forces_exit": {
                    "criterion_id": "no_replacement", "status": "refuted", "quote": facility,
                },
            })
            print("With a replacement source:", [p["mechanism_ids"] for p in changed["confirmed_evolution_paths"]])
            assert [p["mechanism_ids"] for p in changed["confirmed_evolution_paths"]] == [["B37a", "B38"]]

            metrics = service.verify("B76", {"strata": STRATA}, "synthetic://pilot-cohorts")
            print("Separate metrics review:", metrics["status"], "pooled", metrics["pooled_rates"])
            assert metrics["status"] == "HOLDS"
        finally:
            service.close()


if __name__ == "__main__":
    main()
