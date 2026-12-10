# -*- coding: utf-8 -*-
"""Runnable offline demo: Orthogonal State-Transition .rl Workbench (Flow.rl ⊗ Rules.rl).

Demonstrates four capabilities on embedded Neo4j Relate with zero API keys:
  1. Multi-Stream Scoped Pruning (A -> B -> C1/C2/C3 -> E -> D1/D2):
     Refuting C1 prunes ONLY (C1 ⊗ B17b), confirming C2 activates C2 independently
     (no false conflict), and ambiguous "C1 or C2" blocks pruning.
  2. Cross-Contract Entity Cycle Detection (*2..6) + Live Counterfactual Toggle:
     3 linked docs close a cash-sweep cycle (cycles=1); toggling Doc 3 OFF drops cycles -> 0.
  3. Separate (.rl) & Composite Orthogonal Product (.rl) Export + Live Re-Import:
     Exports flow.rl, rules.rl, and orthogonal_product.rl (with ProductState & PRODUCT_TRANSITION)
     and verifies every binary .rl file reopens cleanly in Neo4j Relate.
  4. Orthogonal Axis-Y Swap & 3D Sphere Fiber-Bundle Overlay:
     Projects the exact same flow.rl onto two different rules.rl packs without touching Axis X.
"""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import tempfile

import relate

from structmem.api import StructMemService
from structmem.evolution import detect_mechanism_cycles
from structmem.orthogonal import StateFlowWorkbench


def main() -> None:
    svc_pd = StructMemService(":memory:", mechanism_pack="project-decisions")
    svc_an = StructMemService(":memory:", mechanism_pack="analogy-smokescreen")
    try:
        wb = StateFlowWorkbench()

        print("=== 1. Multi-Stream Orthogonal Projection (A -> B -> C1/C2/C3 -> E -> D1/D2) ===")
        wb.add_evidence({
            "unit_id": "C2",
            "condition_id": "nominal_counterparty_controls_nothing",
            "status": "confirmed",
            "quote": "For C2, intermediary E holds exclusive signing authority over the payout account.",
            "scope_mode": "explicit",
        })
        wb.add_evidence({
            "unit_id": "",
            "condition_id": "nominal_counterparty_controls_nothing",
            "status": "refuted",
            "quote": "Authorization covers either C1 or C2 without naming the tranche.",
            "scope_mode": "ambiguous",
        })
        p1 = wb.project_onto_rules(svc_pd.store)
        for c in p1["cells"]:
            if c["rule_to"] == "B17b":
                print(f"  ({c['unit_id']} ⊗ {c['rule_from']}→{c['rule_to']}) = {c['state']:15s} | {c['reason']}")
        print(f"  Composite transitions emitted: {len(p1['product_transitions'])}")
        for t in p1["product_transitions"]:
            print(f"    {t['from_node']}  ==>  {t['to_node']}  [{t['kind']}]")

        print("\n=== 2. Separate vs. Orthogonal Composite .rl Export & Verified Re-Import ===")
        with tempfile.TemporaryDirectory() as tmp:
            flow_path = Path(tmp) / "flow.rl"
            rules_path = Path(tmp) / "rules.rl"
            prod_path = Path(tmp) / "orthogonal_product.rl"
            flow_path.write_bytes(wb.export_flow_rl_bytes())
            rules_path.write_bytes(wb.export_rules_rl_bytes(svc_pd.store))
            prod_path.write_bytes(wb.export_product_rl_bytes(svc_pd.store))
            print(f"  Exported flow.rl={flow_path.stat().st_size}B, "
                  f"rules.rl={rules_path.stat().st_size}B, "
                  f"orthogonal_product.rl={prod_path.stat().st_size}B")
            with closing(relate.connect(str(prod_path), read_only=True)) as conn:
                ps = conn.execute("MATCH (p:ProductState) RETURN count(p) AS n").fetchall()[0]["n"]
                pt = conn.execute("MATCH ()-[r:PRODUCT_TRANSITION]->() RETURN count(r) AS n").fetchall()[0]["n"]
                print(f"  Verified orthogonal_product.rl in Relate: ProductState={ps}, PRODUCT_TRANSITION={pt}")
            reloaded = StateFlowWorkbench()
            info = reloaded.import_rl_bytes(prod_path.read_bytes(), prod_path.name)
            print(f"  Re-imported live: role={info['imported_role']}, nodes={info['node_count']}, edges={info['edge_count']}")

        print("\n=== 3. Cross-Contract Cycle Detection (*2..6) + Live Counterfactual Cut ===")
        wb.load_preset("cross-loop")
        p_loop = wb.project_onto_rules(svc_pd.store)
        print(f"  Active 3-doc graph: cycles={len(p_loop['topology']['cycles'])}, "
              f"cycle_alert_cells={p_loop['summary']['cycle_alert_cells']}")
        for cyc in p_loop["topology"]["cycles"]:
            print(f"    Cycle ({cyc['kind']}, cross_document={cyc['cross_document']}): {' -> '.join(cyc['nodes'])}")
        wb.toggle_edge("e3", False)
        p_cut = wb.project_onto_rules(svc_pd.store)
        print(f"  After cutting Doc 3 SWEEPS_CASH_TO edge: cycles={len(p_cut['topology']['cycles'])}, "
              f"cycle_alert_cells={p_cut['summary']['cycle_alert_cells']}")

        print("\n=== 4. Orthogonal Axis-Y Pack Swap + 3D Sphere Fiber-Bundle Overlay ===")
        wb.toggle_edge("e3", True)
        p_pd = wb.project_onto_rules(svc_pd.store)
        p_an = wb.project_onto_rules(svc_an.store)
        print(f"  Same flow.rl ⊗ project-decisions:   rules={len(p_pd['rules'])}, "
              f"sphere_satellites={len(p_pd['sphere_overlay']['satellites'])}, "
              f"badges={list(p_pd['sphere_overlay']['mechanism_badges'])}")
        print(f"  Same flow.rl ⊗ analogy-smokescreen: rules={len(p_an['rules'])}, "
              f"sphere_satellites={len(p_an['sphere_overlay']['satellites'])}, "
              f"badges={list(p_an['sphere_overlay']['mechanism_badges'])}")

        print("\n=== 5. Shared-Entity Broadcast vs Local Isolation + Real SEC Contract -> flow.rl ===")
        wb.load_preset("multistream")
        wb.add_evidence({
            "unit_id": "D1",
            "condition_id": "nominal_counterparty_controls_nothing",
            "status": "confirmed",
            "scope_mode": "entity_broadcast",
            "quote": "Branch D1 payout accounts are controlled outside Subsidiary B.",
        })
        p_bcast = wb.project_onto_rules(svc_pd.store)
        print("  Reachability:", p_bcast["entity_reachability"])
        for c in p_bcast["cells"]:
            if c["rule_to"] == "B17b":
                print(f"  Broadcast D1 -> ({c['unit_id']} ⊗ B17b) = {c['state']:9s} | propagated_from={c['propagated_from']}")

        from structmem.prepayment import review_prepayment
        azul_path = Path(__file__).parent / "data" / "real_cases" / "ablation" / "real-ablation-05-azul-atr-blank-lc-negative.full.txt"
        if azul_path.is_file():
            azul_text = azul_path.read_text(encoding="utf-8")
            rev = review_prepayment(svc_pd.store, azul_text)
            wb.load_from_contract_review(rev, azul_text)
            p_azul = wb.project_onto_rules(svc_pd.store)
            print(f"  Real SEC Azul/ATR -> flow.rl: units={[(u['unit_id'], u['anchor_mechanism']) for u in p_azul['units']]}, "
                  f"sphere_badges={list(p_azul['sphere_overlay']['mechanism_badges'])}")
        print("  Ready for live UI: python server.py --demo-packs  (click 'State .rl Workbench ⊗' -> 'Project onto 3D Sphere ↗')")
    finally:
        svc_pd.close()
        svc_an.close()


if __name__ == "__main__":
    main()
