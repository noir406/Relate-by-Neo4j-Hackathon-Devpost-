"""Replay the first mechanism package against real Relate with synthetic material."""
from __future__ import annotations

from pathlib import Path
import tempfile

from structmem.api import StructMemService


ROLLOVER_QUOTE = "New deposits for unshipped machines are paying refunds on older orders."
EXIT_QUOTE = "Without the next round, the reserved manufacturing line will be canceled permanently and there is no replacement financing or production slot."
PROPOSAL = (
    "The equipment marketplace collects buyer deposits. Refund liability stays with the supplier. "
    + ROLLOVER_QUOTE + " " + EXIT_QUOTE
)
REVIEWER_EVIDENCE = {
    "current_receipts_pay_old_obligations": {"status": "confirmed", "quote": ROLLOVER_QUOTE},
    "rollover_shortfall_forces_exit": {"status": "confirmed", "quote": EXIT_QUOTE},
}
STRATA = [
    {"a_success": 30, "a_total": 100, "b_success": 2, "b_total": 10},
    {"a_success": 9, "a_total": 10, "b_success": 80, "b_total": 100},
]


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

            confirmed = service.search(PROPOSAL, condition_evidence=REVIEWER_EVIDENCE)
            for path in confirmed["confirmed_evolution_paths"]:
                print("Confirmed path:", " -> ".join(path["mechanism_ids"]))
                for case in path["recalled_memories"]:
                    print("  Prior case:", case["domain_tag"], "-", case["title"])
                    print("  Check:", case["changed_clause"])
            assert any(path["mechanism_ids"] == ["B37a", "B38", "B78"] for path in confirmed["confirmed_evolution_paths"])

            counterfactual = PROPOSAL.replace(EXIT_QUOTE, "An independent standby facility can keep production running.")
            changed = service.search(counterfactual, condition_evidence=REVIEWER_EVIDENCE)
            print("With a replacement source:", [p["mechanism_ids"] for p in changed["confirmed_evolution_paths"]])
            assert [p["mechanism_ids"] for p in changed["confirmed_evolution_paths"]] == [["B37a", "B38"]]

            metrics = service.verify("B76", {"strata": STRATA}, "synthetic://pilot-cohorts")
            print("Separate metrics review:", metrics["status"], "pooled", metrics["pooled_rates"])
            assert metrics["status"] == "HOLDS"
        finally:
            service.close()


if __name__ == "__main__":
    main()
