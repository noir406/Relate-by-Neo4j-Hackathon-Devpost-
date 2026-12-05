# -*- coding: utf-8 -*-
"""Pluggable .rl DLC Swap Demo: StructMem + Analogy & Smokescreen DLC (from abstract-map-v2).

Demonstrates:
  1. One Relate engine, two isolated single-file .rl domain packs (`public-seed` vs `analogy-smokescreen`).
  2. Smokescreen disambiguation via directional CONFUSABLE_WITH edges (B72 vs B22; B66 vs B67).
  3. 1-hop EVOLVES_TO risk warning (B47 Cobra Effect -> B48 Washington Monument Syndrome).
  4. Core -> D7 bridge + exact deterministic quantitative verification (B75, B76, B78; optional --lean).
  5. Cross-pack overwrite guard proving strict per-domain .rl file isolation.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

from structmem.api import StructMemService
from structmem.vectors import GraphTfIdfEmbedder


def _print_header(title: str) -> None:
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


def run_demo(db_dir: Path | None = None, run_lean: bool = False) -> None:
    tmp_ctx = tempfile.TemporaryDirectory(prefix="structmem_dlc_") if db_dir is None else None
    base = Path(tmp_ctx.name) if tmp_ctx is not None else db_dir
    base.mkdir(parents=True, exist_ok=True)
    try:
        public_db = str(base / "public_seed.rl")
        dlc_db = str(base / "analogy_smokescreen.rl")

        pub = StructMemService(db_path=public_db, mechanism_pack="project-decisions", include_synthetic_demo=True, run_lean=run_lean)
        dlc = StructMemService(
            db_path=dlc_db,
            mechanism_pack="analogy-smokescreen",
            include_synthetic_demo=True,
            embedder=GraphTfIdfEmbedder(),
            run_lean=run_lean,
        )
        try:
            _print_header("1. Pluggable .rl Pack Swap (Project Decisions vs Analogy DLC, Same Engine)")
            print(f"[Pack A] {pub.store.get_pack_info()} -> {pub.store.stats()}")
            print(f"[Pack B] {dlc.store.get_pack_info()} -> {dlc.store.stats()}")

            _print_header("2. Smokescreen Disambiguation: B72 Root Revocation vs B22 Clone Oversupply")
            r1 = dlc.search(
                "All local client signing certificates remained byte-for-byte intact, yet browsers removed the root certificate from the trust store and everything was revoked overnight."
            )
            print(f"Routed: {r1['route']['mechanism_id']} ({r1['route']['reason']})")
            if r1["recalled_memories"]:
                m = r1["recalled_memories"][0]
                print(f"Recalled Case: [{m['id']} | {m['source']}] {m['title']}")
            for cp in r1["confusable_comparisons"]:
                print(f"CONFUSABLE_WITH -> {cp['confusable_id']}: {cp['separator_question']}")
            for hop in r1["conditional_next_steps"]:
                print(f"EVOLVES_TO -> {hop['to_id']} (p={hop['prob']}): {hop['trigger']}")

            _print_header("3. Rhetoric Disambiguation: B66 Kafka Trap vs B67 Motte-and-Bailey")
            r2 = dlc.search(
                "Critics told the engineer that denying bias proves guilt and that being defensive is itself proof of guilt—an unfalsifiable Kafka trap."
            )
            print(f"Routed: {r2['route']['mechanism_id']} ({r2['route']['reason']})")
            if r2["recalled_memories"]:
                m = r2["recalled_memories"][0]
                print(f"Recalled Case: [{m['id']} | {m['source']}] {m['title']}")
            for cp in r2["confusable_comparisons"]:
                print(f"CONFUSABLE_WITH -> {cp['confusable_id']}: {cp['separator_question']}")

            _print_header("4. Policy Chain 1-Hop Warning: B47 Cobra Effect -> B48 Washington Monument")
            r3 = dlc.search(
                "Management paid a bounty per bug ticket closed, so teams began splitting tickets and fabricating extra issues just like the rat tail cobra effect."
            )
            print(f"Routed: {r3['route']['mechanism_id']} ({r3['route']['reason']})")
            if r3["recalled_memories"]:
                m = r3["recalled_memories"][0]
                print(f"Recalled Case: [{m['id']} | {m['source']}] {m['title']}")
            for hop in r3["conditional_next_steps"]:
                print(f"EVOLVES_TO -> {hop['to_id']} ({hop['to_name']}, p={hop['prob']}): {hop['trigger']}")

            _print_header("5. Quantitative Axiom Suite (Auto-Extracted B75 + B76 + B78 | run_lean=%s)" % run_lean)
            r_b75_auto = dlc.search(
                "Our fraud screening model has 99% sensitivity and 5% false positive rate, "
                "with a true base rate of 1 in 1,000, so flagged alerts are mostly false alarms.",
                input_source="demo://offline-prose-b75",
            )
            v75 = r_b75_auto["numerical_verification"]
            v76 = dlc.verify(
                "B76",
                {"a1": 89, "na1": 108, "a2": 24, "na2": 341, "b1": 512, "nb1": 825, "b2": 22, "nb2": 373},
                input_source="demo://uc-berkeley-1973-dept-a-vs-f",
            )
            v78 = dlc.verify(
                "B78",
                {"outcomes": [{"prob": "0.95", "mult": "1.1"}, {"prob": "0.05", "mult": "0"}]},
                input_source="demo://ltcm-absorbing-zero",
            )
            for v in (v75, v76, v78):
                print(f"[{v['rule_id']}] status={v['status']} | lean_verified={v['lean_verified']} | {v['reason']}")

            _print_header("6. Cypher 25 Native relate.Vector Hybrid Vector + Graph Retrieval (Zero-Key)")
            vhits = dlc.store.hybrid_vector_graph_search(
                "Players kept all intact game files on disk, yet shutting down the publisher's central auth server bricked every copy.",
                top_k=2,
            )
            for h in vhits:
                print(
                    f"Vector+Graph Hit: {h['mechanism_id']} (cosine={h['cosine_sim']}, {h['embedder']}) "
                    f"| CONFUSABLE_WITH={h['confusable_ids']} | EVOLVES_TO={h['evolves_to_ids']}"
                )
        finally:
            pub.close()
            dlc.close()

        _print_header("7. Cross-Pack Isolation Guard (After Closing Handle)")
        try:
            bad = StructMemService(db_path=dlc_db, mechanism_pack="public-seed", run_lean=False)
            bad.close()
            raise RuntimeError("Expected cross-pack guard to fail!")
        except ValueError as exc:
            print(f"Guard OK (blocked accidental cross-pack overwrite): {exc}")
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-dir", type=Path, help="Optional directory to persist public_seed.rl and analogy_smokescreen.rl.")
    parser.add_argument("--lean", action="store_true", help="Also run real local Lean 4 compilation for B75/B76/B78.")
    args = parser.parse_args()
    run_demo(db_dir=args.db_dir, run_lean=args.lean)


if __name__ == "__main__":
    main()
