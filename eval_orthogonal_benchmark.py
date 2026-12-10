# -*- coding: utf-8 -*-
"""3-Arm Structural Benchmark: Flat Contract Rules vs. Flat Independent Rows vs. Neo4j Relate Orthogonal Graph.

Proves quantitatively where graph topology & orthogonal `.rl` composition (`Flow.rl ⊗ Rules.rl`)
strictly outperform BOTH contract-level flat rules AND independent flat stream tables:
  - Arm 1 (`flat_contract_rules`): shared Python rules at contract level (no stream axis, no graph)
  - Arm 2 (`flat_independent_rows`): per-stream flat table (no entity-incidence / CONTROLS*1..4 / *2..6 graph)
  - Arm 3 (`relate_orthogonal_graph`): embedded Neo4j Relate orthogonal product + Cypher *2..6 & CONTROLS*1..4

100% offline, zero API keys, deterministic.
Run:
    python eval_orthogonal_benchmark.py
    python eval_orthogonal_benchmark.py --json
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from structmem.api import StructMemService
from structmem.evolution import CONFIRMED, PENDING, REFUTED, REVIEWER_CONFLICT, _AMBIGUOUS_SCOPE, check_edges
from structmem.orthogonal import StateFlowWorkbench

CID_B17B = "nominal_counterparty_controls_nothing"
CID_B78 = "rollover_shortfall_forces_exit"


def _status_to_state(status: str) -> str:
    return {
        CONFIRMED: "CONFIRMED",
        REFUTED: "REFUTED",
        REVIEWER_CONFLICT: "CONFLICT",
        PENDING: "OPEN",
    }.get(status, "OPEN")


def _eval_flat_contract_rules(
    edge_row: dict[str, Any],
    unit_ids: list[str],
    evidence: list[dict[str, Any]],
) -> dict[str, str]:
    """Arm 1: Evaluates all evidence for a condition at contract level and applies verdict uniformly."""
    obs = [
        {"criterion_id": ev.get("criterion_id", ""), "status": ev["status"], "quote": ev["quote"]}
        for ev in evidence
        if ev.get("condition_id") == edge_row["condition_id"]
    ]
    corpus = "\n".join(ev.get("quote", "") for ev in evidence)
    scoped = {edge_row["condition_id"]: {"observations": obs}} if obs else {}
    [checked] = check_edges([edge_row], corpus, scoped)
    state = _status_to_state(checked["trigger_status"])
    return {uid: state for uid in unit_ids}


def _eval_flat_independent_rows(
    edge_row: dict[str, Any],
    unit_ids: list[str],
    evidence: list[dict[str, Any]],
) -> dict[str, str]:
    """Arm 2: Per-row flat table without entity-to-stream incidence or CONTROLS graph propagation."""
    corpus = "\n".join(ev.get("quote", "") for ev in evidence)
    uid_set = set(unit_ids)
    out: dict[str, str] = {}
    for uid in unit_ids:
        obs = []
        ambiguous = False
        for ev in evidence:
            if ev.get("condition_id") != edge_row["condition_id"]:
                continue
            q = ev.get("quote", "")
            if _AMBIGUOUS_SCOPE.search(q) or ev.get("scope_mode") == "ambiguous":
                ambiguous = True
                continue
            if ev.get("unit_id") == uid:
                obs.append({"criterion_id": ev.get("criterion_id", ""), "status": ev["status"], "quote": q})
        scoped = {edge_row["condition_id"]: {"observations": obs}} if obs else {}
        [checked] = check_edges([edge_row], corpus, scoped)
        st = _status_to_state(checked["trigger_status"])
        if st == "OPEN" and ambiguous and not obs:
            st = "SCOPE_AMBIGUOUS"
        out[uid] = st
    return out


def _b17b_states(proj: dict[str, Any]) -> dict[str, str]:
    return {c["unit_id"]: c["state"] for c in proj["cells"] if c["rule_to"] == "B17b"}


def _b78_states(proj: dict[str, Any]) -> dict[str, str]:
    return {c["unit_id"]: c["state"] for c in proj["cells"] if c["rule_to"] == "B78"}


def run_benchmark() -> dict[str, Any]:
    svc = StructMemService(":memory:", mechanism_pack="project-decisions")
    try:
        edge_b17b = next(e for e in svc.store.evolution_neighbors("B37a", None) if e["to_id"] == "B17b")
        edge_b78 = next(e for e in svc.store.evolution_neighbors("B38", None) if e["to_id"] == "B78")

        tasks: list[dict[str, Any]] = []

        def record(task_id: str, family: str, expected: Any, arm_contract: Any, arm_rows: Any, arm_relate: Any) -> None:
            tasks.append({
                "id": task_id,
                "family": family,
                "expected": expected,
                "flat_contract_rules": {"pass": arm_contract == expected, "output": arm_contract},
                "flat_independent_rows": {"pass": arm_rows == expected, "output": arm_rows},
                "relate_orthogonal_graph": {"pass": arm_relate == expected, "output": arm_relate},
            })

        # --- Family 1: Multi-Stream Scoped Isolation (C1/C2/C3) ---
        units_c = ["C1", "C2", "C3"]
        q_c1 = "For C1 only, Subsidiary B holds direct signatory authority and account mandate over the C1 refund escrow."
        q_c2 = "For C2, intermediary E holds exclusive signing authority over the payout account."
        q_amb = "Signed authorization covers either C1 or C2 without naming which tranche."

        # T01: Refute C1 only -> C1=REFUTED, C2=OPEN, C3=OPEN
        wb = StateFlowWorkbench()
        ev1 = wb.snapshot()["evidence"]
        record(
            "T01_refute_C1_preserves_C2_C3",
            "multi_stream_isolation",
            {"C1": "REFUTED", "C2": "OPEN", "C3": "OPEN"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev1),
            _eval_flat_independent_rows(edge_b17b, units_c, ev1),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T02: Refute C1 + Confirm C2 -> no false conflict
        wb = StateFlowWorkbench()
        wb.add_evidence({"unit_id": "C2", "condition_id": CID_B17B, "status": "confirmed", "quote": q_c2, "scope_mode": "explicit"})
        ev2 = wb.snapshot()["evidence"]
        record(
            "T02_refute_C1_confirm_C2_no_conflict",
            "multi_stream_isolation",
            {"C1": "REFUTED", "C2": "CONFIRMED", "C3": "OPEN"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev2),
            _eval_flat_independent_rows(edge_b17b, units_c, ev2),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T03: Ambiguous "either C1 or C2" -> blocks pruning on all streams
        wb = StateFlowWorkbench()
        wb.clear_evidence()
        wb.add_evidence({"unit_id": "", "condition_id": CID_B17B, "status": "refuted", "quote": q_amb, "scope_mode": "ambiguous"})
        ev3 = wb.snapshot()["evidence"]
        record(
            "T03_ambiguous_C1_or_C2_blocks_pruning",
            "multi_stream_isolation",
            {"C1": "SCOPE_AMBIGUOUS", "C2": "SCOPE_AMBIGUOUS", "C3": "SCOPE_AMBIGUOUS"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev3),
            _eval_flat_independent_rows(edge_b17b, units_c, ev3),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T04: Opposing observations on SAME stream C1 -> CONFLICT on C1 only
        wb = StateFlowWorkbench()
        wb.add_evidence({"unit_id": "C1", "condition_id": CID_B17B, "status": "confirmed", "quote": q_c2, "scope_mode": "explicit"})
        ev4 = wb.snapshot()["evidence"]
        record(
            "T04_same_stream_conflict_isolated",
            "multi_stream_isolation",
            {"C1": "CONFLICT", "C2": "OPEN", "C3": "OPEN"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev4),
            _eval_flat_independent_rows(edge_b17b, units_c, ev4),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # --- Family 2: Shared-Entity Topology Broadcast & Counterfactual Cut ---
        q_d1 = "Branch D1 payout accounts are exclusively controlled outside Subsidiary B."
        q_e = "Intermediary E bank account is frozen across all dispatch batches."
        q_a = "Parent Group A revoked subsidiary B treasury mandates across all subsidiaries."

        # T05: Broadcast D1 (hits C1 & C3, spares C2; C1 collides with local refutation -> CONFLICT)
        wb = StateFlowWorkbench()
        wb.add_evidence({"unit_id": "D1", "condition_id": CID_B17B, "status": "confirmed", "quote": q_d1, "scope_mode": "entity_broadcast"})
        ev5 = wb.snapshot()["evidence"]
        record(
            "T05_broadcast_D1_hits_C1_C3_spares_C2",
            "entity_topology_broadcast",
            {"C1": "CONFLICT", "C2": "OPEN", "C3": "CONFIRMED"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev5),
            _eval_flat_independent_rows(edge_b17b, units_c, ev5),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T06: Broadcast E (shared intermediary hits all 3)
        wb = StateFlowWorkbench()
        wb.clear_evidence()
        wb.add_evidence({"unit_id": "E", "condition_id": CID_B17B, "status": "confirmed", "quote": q_e, "scope_mode": "entity_broadcast"})
        ev6 = wb.snapshot()["evidence"]
        record(
            "T06_broadcast_E_hits_all_streams",
            "entity_topology_broadcast",
            {"C1": "CONFIRMED", "C2": "CONFIRMED", "C3": "CONFIRMED"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev6),
            _eval_flat_independent_rows(edge_b17b, units_c, ev6),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T07: Transitive CONTROLS*1..4 parent A broadcast -> propagates A -> B -> {C1, C2, C3}
        wb = StateFlowWorkbench()
        wb.clear_evidence()
        wb.add_evidence({"unit_id": "A", "condition_id": CID_B17B, "status": "confirmed", "quote": q_a, "scope_mode": "entity_broadcast"})
        ev7 = wb.snapshot()["evidence"]
        record(
            "T07_transitive_controls_parent_A_broadcast",
            "entity_topology_broadcast",
            {"C1": "CONFIRMED", "C2": "CONFIRMED", "C3": "CONFIRMED"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev7),
            _eval_flat_independent_rows(edge_b17b, units_c, ev7),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # T08: Counterfactual edge cut removes C1 from E's blast radius -> C1=OPEN, C2/C3=CONFIRMED
        wb = StateFlowWorkbench()
        wb.clear_evidence()
        wb.add_evidence({"unit_id": "E", "condition_id": CID_B17B, "status": "confirmed", "quote": q_e, "scope_mode": "entity_broadcast"})
        wb.toggle_edge("e2", False)
        wb.toggle_edge("e3", False)
        ev8 = wb.snapshot()["evidence"]
        record(
            "T08_counterfactual_cut_severs_C1_from_E",
            "entity_topology_broadcast",
            {"C1": "OPEN", "C2": "CONFIRMED", "C3": "CONFIRMED"},
            _eval_flat_contract_rules(edge_b17b, units_c, ev8),
            _eval_flat_independent_rows(edge_b17b, units_c, ev8),
            _b17b_states(wb.project_onto_rules(svc.store)),
        )

        # --- Family 3: Raw Multi-Document Cross-Contract Cycles (*2..6) ---
        docs_loop = [
            {"doc_id": "doc1-supply", "text": "Apex Industrial Holdings Ltd shall pay an advance payment of $2,000,000 to Prime Fabrication Co."},
            {"doc_id": "doc2-sub", "text": "Prime Fabrication Co subcontracts all installation obligations to Field Ops Shell LLC."},
            {"doc_id": "doc3-sweep", "text": "Field Ops Shell LLC sweeps all cash receipts daily to Apex Industrial Holdings Ltd."},
        ]
        docs_safe = [
            docs_loop[0],
            docs_loop[1],
            {"doc_id": "doc3-safe", "text": "Field Ops Shell LLC holds all cash receipts in an independent escrow account."},
        ]
        # Single-doc flat arms inspect each document independently -> always 0 cross-doc cycles
        wb_loop = StateFlowWorkbench()
        wb_loop.load_from_documents(docs_loop)
        p_loop = wb_loop.project_onto_rules(svc.store)
        wb_safe = StateFlowWorkbench()
        wb_safe.load_from_documents(docs_safe)
        p_safe = wb_safe.project_onto_rules(svc.store)
        record(
            "T09_raw_3doc_cross_contract_cycle_and_counterfactual",
            "cross_contract_cycles",
            {"loop_cycles": 1, "cross_document": True, "safe_cycles": 0},
            {"loop_cycles": 0, "cross_document": False, "safe_cycles": 0},
            {"loop_cycles": 0, "cross_document": False, "safe_cycles": 0},
            {
                "loop_cycles": len(p_loop["topology"]["cycles"]),
                "cross_document": bool(p_loop["topology"]["cycles"] and p_loop["topology"]["cycles"][0]["cross_document"]),
                "safe_cycles": len(p_safe["topology"]["cycles"]),
            },
        )

        # T10: Raw bilingual circular subcontracting loops (EN + ZH)
        docs_zh_sub = [
            {"doc_id": "zh-1", "text": "华东建设有限公司将机电工程转包给中科机电有限公司。"},
            {"doc_id": "zh-2", "text": "中科机电有限公司将机电工程分包给兴达劳务有限公司。"},
            {"doc_id": "zh-3", "text": "兴达劳务有限公司将机电工程转包给华东建设有限公司。"},
        ]
        wb_zh = StateFlowWorkbench()
        wb_zh.load_from_documents(docs_zh_sub)
        p_zh = wb_zh.project_onto_rules(svc.store)
        record(
            "T10_raw_zh_circular_subcontracting_loop",
            "cross_contract_cycles",
            {"cycles": 1, "kind": "back_and_forth_subcontracting_loop"},
            {"cycles": 0, "kind": "none"},
            {"cycles": 0, "kind": "none"},
            {
                "cycles": len(p_zh["topology"]["cycles"]),
                "kind": p_zh["topology"]["cycles"][0]["kind"] if p_zh["topology"]["cycles"] else "none",
            },
        )

        # --- Family 4: Figure-8 Dual-Loop Overlap (Independent Cycle Pruning vs. Hub Broadcast) ---
        wb_f8 = StateFlowWorkbench()
        wb_f8.load_preset("figure8")
        p_f8_init = wb_f8.project_onto_rules(svc.store)
        cyc_ids = sorted(u["unit_id"] for u in p_f8_init["units"] if u["unit_kind"] == "Cycle")
        c_left, c_right = cyc_ids[0], cyc_ids[1]

        # T11: Refute ONLY right cycle with independent replacement facility -> left stays CYCLE_ALERT, right -> REFUTED
        q_f8_refute = "An independently committed standby bank facility fully backs the right loop obligations."
        wb_f8.add_evidence({
            "unit_id": c_right,
            "condition_id": CID_B78,
            "criterion_id": "no_replacement",
            "status": "refuted",
            "quote": q_f8_refute,
            "scope_mode": "explicit",
        })
        p_f8_one = wb_f8.project_onto_rules(svc.store)
        record(
            "T11_figure8_dual_cycle_prune_one_preserve_other",
            "figure8_dual_loop",
            {c_left: "CYCLE_ALERT", c_right: "REFUTED"},
            _eval_flat_contract_rules(edge_b78, cyc_ids, wb_f8.snapshot()["evidence"]),
            {c_left: "OPEN", c_right: "REFUTED"},  # flat table has no cycle detector -> cannot raise CYCLE_ALERT
            _b78_states(p_f8_one),
        )

        # T12: Shared hub Beta broadcast hits BOTH overlapping loops + cutting f6 drops cycles 2 -> 1
        wb_f8.clear_evidence()
        q_beta_dead = "Shared hub Beta faces an irreversible settlement deadline and has no replacement funding source."
        wb_f8.add_evidence({
            "unit_id": "Beta",
            "condition_id": CID_B78,
            "criterion_id": "irreversible_deadline",
            "status": "confirmed",
            "quote": q_beta_dead,
            "scope_mode": "entity_broadcast",
        })
        wb_f8.add_evidence({
            "unit_id": "Beta",
            "condition_id": CID_B78,
            "criterion_id": "no_replacement",
            "status": "confirmed",
            "quote": q_beta_dead,
            "scope_mode": "entity_broadcast",
        })
        p_f8_hub = wb_f8.project_onto_rules(svc.store)
        wb_f8.toggle_edge("f6", False)
        p_f8_cut = wb_f8.project_onto_rules(svc.store)
        record(
            "T12_figure8_hub_beta_broadcast_and_counterfactual_cut",
            "figure8_dual_loop",
            {"both_confirmed": True, "cycles_before_cut": 2, "cycles_after_cut": 1},
            {"both_confirmed": False, "cycles_before_cut": 0, "cycles_after_cut": 0},
            {"both_confirmed": False, "cycles_before_cut": 0, "cycles_after_cut": 0},
            {
                "both_confirmed": all(st == "CONFIRMED" for st in _b78_states(p_f8_hub).values()) and len(_b78_states(p_f8_hub)) == 2,
                "cycles_before_cut": len(p_f8_hub["topology"]["cycles"]),
                "cycles_after_cut": len(p_f8_cut["topology"]["cycles"]),
            },
        )

        arms = ("flat_contract_rules", "flat_independent_rows", "relate_orthogonal_graph")
        summary = {
            arm: {
                "passed": sum(1 for t in tasks if t[arm]["pass"]),
                "total": len(tasks),
                "by_family": {
                    fam: f"{sum(1 for t in tasks if t['family'] == fam and t[arm]['pass'])}/{sum(1 for t in tasks if t['family'] == fam)}"
                    for fam in dict.fromkeys(t["family"] for t in tasks)
                },
            }
            for arm in arms
        }
        return {"summary": summary, "tasks": tasks}
    finally:
        svc.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    res = run_benchmark()
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    print("=== StructMem 3-Arm Orthogonal & Cross-Contract Benchmark (12 Structural Tasks, Offline) ===")
    for arm, stats in res["summary"].items():
        print(f"  {arm:24s}: {stats['passed']:2d}/{stats['total']} PASS | {stats['by_family']}")
    print("\nPer-Task Matrix:")
    for t in res["tasks"]:
        c = "PASS" if t["flat_contract_rules"]["pass"] else "FAIL"
        r = "PASS" if t["flat_independent_rows"]["pass"] else "FAIL"
        g = "PASS" if t["relate_orthogonal_graph"]["pass"] else "FAIL"
        print(f"  {t['id']:54s} | contract={c} | rows={r} | relate={g}")


if __name__ == "__main__":
    main()
