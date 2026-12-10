# Release Changelog — 2026-12-09

Baseline: `9a9ff94` (`Fix prepayment and B75 input edge cases`)

## Summary of Changes

### 1. Unified Edge Evidence Contract & Multi-Criterion Gating (`structmem/store.py`, `structmem/evolution.py`, `data/project_decisions.json`)
- Persisted `contract_json` (`evidence_contract`) natively on `:EVOLVES_TO` edges inside Relate `.rl` packs (backward-compatible default `""` for `public-demo` and `analogy-smokescreen`).
- Added per-edge `required_artifact`, `confirm_if`, `prune_if`, `missing_proof`, `clue_patterns`, `weak_clue_patterns`, `polarity_contradict_*`, and multi-criterion `criteria[]` (e.g., `B37a → B38` requires separate cited spans for `prior_payout` and `rollover_dependency`; `B38 → B78` requires `irreversible_deadline` and `no_replacement`).
- Enforced weak-clue rejection (`clue_only_insufficient` for both `confirmed` and `refuted` claims on weak cues such as shared pooling ledgers), uncertain/planned/rumor blocking, explicit polarity-mismatch blocking, same-edge conflict surfacing (`reviewer_conflict` preserving both verbatim quotes), and strict 2-hop gating on verified criteria.
- Updated `demo_project_pack.py`, `review_contract.py`, `server.py` (new **Partial Contract** demo + **Apply reviewer evidence** editor), `data/demo_prepayment_en_partial.txt`, and `docs/DEMO_SCRIPT_90S.md`.

### 2. Multi-Stream, Dual-Role Refund & Reversed-Beneficiary Structure (`structmem/streams.py`, `structmem/prepayment.py`)
- Added `structmem/streams.py` and wired additive `payment_streams[]` and `structural_warnings[]` into `review_prepayment()` while keeping the legacy 4-slot contract 100% backward-compatible:
  - **Multi-stream non-refundable carve-outs**: separates explicitly non-refundable upfront/advance fees from refundable product-shipment clauses (e.g., Miltenyi/Bellicum §8.1 €2M upfront fee vs. §7.6 shipment refund; zero-shot verified on unseen CUAD holdout Berkeley Lights).
  - **Split refund execution vs. economic bearing**: captures two-role refund flows where one party executes/deducts refunds and another bears the obligation (e.g., iDreamSky/Dazzle §5.7 & §7.14; El Banco/Flag Bank §2).
  - **Reversed security beneficiary & blank templates**: detects vendor-beneficiary L/Cs (`beneficiary_side == "vendor"`), unexecuted blank forms (`is_template == True`), and separate conditional security-deposit return clauses (e.g., Azul/ATR Exhibit 13 vs. §13.5; zero-shot verified on unseen CUAD holdout LOHA).
- Relaxed overly strict offline regex re-filtering on verified BYOK LLM outputs in `extract_facts()` while preserving strict verbatim `quote in text`, grounded party/alias checks, directional payer-vs-payee validation (`_is_payer_subject_only`), and performance-bond isolation—allowing LLM mode to handle unseen passive/causative clauses (e.g., Flag Bank *"cause the Escrow Agent to refund"*, Profound/Philips *"returned to Philips in exchange for a full refund"*) without brittle contract-specific regexes.

### 3. CJK Bigram Tokenizer Fix (`structmem/vectors.py`)
- Fixed `tokenize_stems()` so CJK spans emit overlapping 2-character bigrams instead of being silently dropped by the ASCII `len >= 3` filter.

### 4. Real Signed SEC EDGAR Blind-Test Pack & 3-Arm Retrieval Ablation (`eval_graph_ablation.py`, `data/real_cases/ablation/`)
- Added 7 verbatim signed SEC EDGAR contract fixtures from CUAD v1 (DOI `10.5281/zenodo.4595826`, CC BY 4.0) with full source SHA-256 provenance in `data/real_cases/ablation/provenance.json` and 10-case manifest `data/real_cases/ablation/cases.json`.
- Upgraded `eval_graph_ablation.py` to compare three transparent arms over the exact same 72 flattened `.rl` records and Top-5 / Top-3 budget (`pure_flat` TF-IDF vs. `flat` with shared rules vs. `graph` directed Relate traversal), with optional `--env-file` live LLM support.
- Added unit tests in `tests/test_payment_streams.py`, `tests/test_prepayment_traversal.py`, `tests/test_project_pack.py`, `tests/test_prepayment_demo_http.py`, and `tests/test_english_contract_extraction.py`; updated `README.md`.

## Verification Record

- `python -X utf8 -B -m unittest discover -s tests -q`: **64 / 64 OK** (`9.04s`)
- `python -X utf8 -B eval_real_cases.py` (offline) and `--env-file .env --no-cache` (DeepSeek Flash): **6 / 6 PASS (`54 / 54` checks)** in both modes
- `python -X utf8 -B eval_contract_review.py`: **18 / 18 PASS (`72 / 72` facts, 6/6 paraphrase, 6/6 counterfactual)**
- `python -X utf8 -B eval_flat_baseline.py`: Relate `0 FP / 0 FN` (synth & public) and `5/5` binary counterfactuals vs. flat keyword `4 FP / 4 FN`, `3 FP`, `0/5`
- `python -X utf8 -B eval_graph_ablation.py --manifest data/real_cases/ablation/cases.json` (offline & DeepSeek Flash):
  - `pure_flat`: `0/4` checks, `1/7` actions, `4/6` & `2/4` negative controls clean, `12` unverified triggers
  - `flat` (shared rules): `3/4` checks, `7/7` actions, `6/6` & `4/4` negative controls clean, `7` unverified triggers
  - `graph` (Relate): `3/4` checks, `7/7` actions, `6/6` & `4/4` negative controls clean, `6` unverified triggers (prunes unreachable off-graph trigger, provides directed path provenance and 2-hop gating; beats `pure_flat` `5–0` on actions and `2–0` on checks; `10/10` exact assessments in LLM mode)
- `python -X utf8 -B demo_project_pack.py` & `demo_dlc_swap.py` & `eval_dlc_analogy.py --offline-only --vector-tfidf`: all PASS (`19/20` Top-2, `2/2` out-of-graph abstention)
- Privacy scan across tracked files: `0` API keys, `0` local paths, `0` personal emails/phones.

### 5. First-Class `ContractReview -> PaymentStream -> Mechanism` Subgraphs in Relate (`structmem/store.py`, `structmem/streams.py`, `structmem/prepayment.py`, `review_contract.py`)
- Promoted `payment_streams[]` from side-channel warnings into persisted Neo4j Relate graph nodes and typed edges: `(:ContractReview)-[:HAS_STREAM]->(:PaymentStream)-[:MAPS_TO_MECHANISM {relation, finding}]->(:Mechanism)`.
- Added deterministic per-stream `stream_assessment`, `target_mechanism` (`B37a` / `B46` / `B17b`), and `graph_relation`, idempotent transactional upserts (`record_contract_streams`), Cypher subgraph round-trip query (`query_contract_stream_graph`), and CLI subgraph rendering (`review_contract.py`).
- Added `.rl` reopen persistence, idempotency, `user_id` isolation, and multi-mechanism routing tests (`Azul` -> `B46` + `B37a`; `iDreamSky` -> `B17b` + `B37a`; `Miltenyi` -> `rebuts_split` + `non_refundable_exposure`): **66 / 66 OK** (`11.44s`), zero regressions across `eval_real_cases.py`, `eval_contract_review.py`, `eval_flat_baseline.py`, `eval_graph_ablation.py`, and `demo_project_pack.py`.

### 6. Live Orthogonal State-Transition `.rl` Workbench, Cross-Contract Cycles & Per-Stream Scoped Pruning (`structmem/orthogonal.py`, `structmem/entity_graph.py`, `structmem/evolution.py`, `structmem/streams.py`, `structmem/prepayment.py`, `server.py`, `demo_orthogonal_rl.py`, `tests/test_orthogonal_workbench.py`)
- **Orthogonal `.rl` Architecture (`Flow.rl ⊗ Rules.rl`)**: Added `structmem/orthogonal.py` (`StateFlowWorkbench`) to separate live-authored instance/funding-flow/state-transition graphs (**Axis X: `flow.rl`**) from reusable domain rule packs (**Axis Y: `rules.rl`**), projecting each `(Instance Unit × Rule Edge)` cell independently with composite `PRODUCT_TRANSITION` edges (including 2nd-hop activation scoped exclusively to confirmed units).
- **Separate & Composite `.rl` Export + Live Import**: Added HTTP endpoints and Web UI controls (`State .rl Workbench ⊗`) to export standalone `flow.rl`, standalone `rules.rl`, or composite `orthogonal_product.rl` (`ProductState` + `PRODUCT_TRANSITION` + `Mechanism` + `FlowNode`), and to upload/import any `.rl` file live (auto-detecting `state_flow`, `orthogonal_product`, or registering uploaded `mechanism_rules` packs dynamically).
- **3D Sphere Fiber-Bundle Linkage**: Linked `#sphereCanvas` to the orthogonal projection via an orbital fiber layer (`r = 1.18` satellites floating radially above their anchored base-sphere mechanisms `r = 1.0`, status halos/badges, radial projection beams, color-coded product arcs, clickable satellite inspection, and 1-click jump between Workbench rows and the 3D sphere).
- **Cross-Contract Cycle & Mechanism Loop Detection**: Added `structmem/entity_graph.py` (bilingual + BYOK LLM verbatim-grounded entity-relation persistence & native Relate Cypher `*2..6` cycle/subcontract-chain/cash-sweep detection) and `detect_mechanism_cycles()` in `structmem/evolution.py`.
- **Live Multi-Stream Bug Fixes (verified under real `deepseek-flash`)**:
  - Fixed ungrounded LLM `beneficiary_side="vendor"` false security alarms in `structmem/streams.py` by requiring verbatim security-instrument wording in stream quotes.
  - Added per-stream edge scoping (`check_edges_by_stream()` in `structmem/evolution.py` + `structmem/prepayment.py`) so refuting stream `C1` prunes ONLY `C1` while keeping `C2`/`C3` open, `C1 refuted + C2 confirmed` evaluates independently without false `reviewer_conflict`, and ambiguous `"C1 或 C2"` / `"either C1 or C2"` returns `scope_clarification_required` without pruning.
- **Verification**: `python -X utf8 -B -m unittest discover -s tests -q` **73 / 73 OK** (zero warnings), `demo_orthogonal_rl.py` PASS, live `deepseek-flash` C1/C2/C3 regression check PASS, all offline evaluations (`eval_real_cases.py`, `eval_contract_review.py`, `eval_flat_baseline.py`, `eval_graph_ablation.py`) PASS, privacy scan `0` hits.

### 7. Shared-Entity Broadcast Propagation, End-to-End Review → `flow.rl`, and Web UI Multi-Stream Cards (`structmem/orthogonal.py`, `server.py`, `demo_orthogonal_rl.py`, `tests/test_orthogonal_workbench.py`)
- **Shared-Entity Broadcast vs. Local Stream Isolation**: Added native Relate Cypher `MATCH (p:Entity)-[:CONTROLS*1..4]->(c:Entity)` + active-edge stream reachability (`entity_reachability`) in `StateFlowWorkbench`. Submitting `scope_mode="entity_broadcast"` on a shared entity (`E`, `D1`, or controlling parent `A`) propagates along active `flow.rl` edges to every dependent stream (`D1` → `{C1, C3}` leaving `C2` untouched; colliding with local `C1` refutation cleanly surfaces `CONFLICT`; cutting `C1`'s edges removes `C1` from `E`'s blast radius immediately).
- **Contract Review → Live `flow.rl` (`POST /workbench/from_review`)**: Added `load_from_contract_review()` and a 1-click **`Send to State .rl Workbench ⊗`** button on Contract Review results (plus a 1-click **Real US SEC Multi-Stream (Azul/ATR)** example button) so real SEC contracts flow directly into `flow.rl ⊗ rules.rl` and the 3D Sphere fiber overlay.
- **Web UI Payment Streams & Structural Warnings**: Rendered `payment_streams[]` cards (with target mechanism routing `→ B37a / B46 / B17b`) and `structural_warnings[]` alerts directly on the Contract Review page.

### 8. Zero-Dependency MCP Server, Multi-Document Raw Text → `flow.rl`, Figure-8 Dual-Loop & 3-Arm Structural Benchmark (`structmem_mcp.py`, `eval_orthogonal_benchmark.py`, `structmem/orthogonal.py`, `server.py`, `tests/test_mcp_and_benchmark.py`)
- **Agent-Native Stdio MCP Server (`structmem_mcp.py`)**: Pure Python stdlib JSON-RPC 2.0 MCP server exposing 7 headless tools over embedded Neo4j Relate `.rl` (`review_contract_prepayment`, `ingest_contract_entities`, `detect_cross_contract_cycles`, `workbench_load_documents`, `workbench_project_orthogonal`, `workbench_apply_evidence`, `workbench_export_rl`).
- **Multi-Document Raw Text → Live `flow.rl` + Figure-8 Dual-Loop Overlap**: Added `StateFlowWorkbench.load_from_documents()` + `POST /workbench/from_documents` (connecting `entity_graph.py` directly into live `flow.rl`) and built-in `figure8` dual-cycle preset (`Alpha->Beta->Gamma->Alpha` overlapping `Beta->Delta->Epsilon->Beta` on shared hub `Beta`).
- **3-Arm Structural & Orthogonal Benchmark (`eval_orthogonal_benchmark.py`, 12 tasks)**: `flat_contract_rules` **`2/12`** vs. `flat_independent_rows` **`4/12`** vs. `relate_orthogonal_graph` **`12/12`** across multi-stream isolation, shared-entity broadcast (`CONTROLS*1..4` & counterfactual cuts), raw multi-doc `*2..6` cycles, and figure-8 dual-loop pruning/broadcast.
- **Verification & Submission Assets**: Updated `docs/DEMO_SCRIPT_90S.md`, `docs/DEVPOST_SUBMISSION.md`, and `README.md`; `python -X utf8 -B -m unittest discover -s tests -q` **76 / 76 OK**; privacy scan `0` hits.

### 9. Self-Describing `:GraphManifest`, L0–L3 Graceful Degradation & Unrecognized-Payload Audit (`structmem/orthogonal.py`, `server.py`, `tests/test_mcp_and_benchmark.py`)
- **Self-Describing `.rl` Protocol (`:GraphManifest`)**: Embedded `(:GraphManifest {schema_version:'1.0', role, domain, capabilities_json, cycle_edge_types_json, broadcast_edge_types_json, provides_anchors_json})` in exported `flow.rl`, `rules.rl`, and `orthogonal_product.rl`, with live Cypher drift/version checking on import.
- **L0–L3 Compatibility & Unrecognized-Payload Audit**:
  - `L3_EXACT`: all anchors match Axis Y.
  - `L2_PARTIAL_FALLBACK`: missing anchors explicitly flagged with Top-3 unverified semantic mapping proposals (`status: "unverified_proposal"`).
  - `L1_TOPOLOGY_ONLY`: imports ANY external Neo4j Relate `.rl` (e.g., `(:Service)-[:CALLS]->(:Service)`), preserving custom labels/edge types with zero silent drops and running native Cypher `*2..6` cycles, hub nodes, and min-cut cycle-breaking edge suggestions.
  - **Unrecognized Raw-Text Signal Radar (`unmapped_text_spans`)**: surfaces sentences containing high-risk domain terms that produced zero extracted edges so written clauses never vanish silently.
- **Verification**: `python -X utf8 -B -m unittest discover -s tests -q` **77 / 77 OK** (`12.50s`), privacy scan `0` hits.
