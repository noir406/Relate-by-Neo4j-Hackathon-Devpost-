# Devpost Submission Copy — StructMem on Neo4j Relate

## Project Title
**StructMem on Neo4j Relate**

## Tagline (≤ 200 chars)
Orthogonal, single-file `.rl` structural memory for contract risk auditing: scoped multi-stream pruning, cross-contract `*2..6` cycle detection, swappable rule packs, and 3D sphere fiber linkage.

---

## Inspiration
Flat vector RAG retrieves paragraphs that share surface keywords—and fails on structural reasoning. In pre-signing contract review, a contract that splits payment receipt and refund liability across two entities can look benign under keyword search, while a safe contract where one supplier retains full refund responsibility triggers false alarms. Worse, once contracts involve multiple payment tranches (`C1`, `C2`, `C3`) or span multiple agreements (supply + subcontract + treasury cash-sweep), flattening everything into vectors or contract-level flags either **over-prunes sibling streams** or **misses cross-document loops entirely**.

We asked: **What if an embedded, single-file Neo4j Relate (`.rl`) graph could act not just as a static lookup store, but as composable orthogonal graph algebra—separating live transaction/state flows (`flow.rl`) from reusable domain rule packs (`rules.rl`)?**

---

## What It Does
Use **StructMem** out of the box as an offline, verbatim-grounded pre-signing contract auditor (verified on real SEC EDGAR filings), or plug its single-file `.rl` orthogonal graph engine (`Flow.rl ⊗ Rules.rl`) into any agent via Python SDK, CLI, or our zero-dependency stdio MCP server—all built natively on **Neo4j Relate (`.rl`)** and Cypher 25:

1. **Verbatim-Grounded Pre-Signing Contract Review (`project-decisions` pack)**
   - Extracts exact verbatim quotes for **Payee, Delivery Party, Refund Obligor, and Backstop**, plus first-class persisted **`(:ContractReview)-[:HAS_STREAM]->(:PaymentStream)-[:MAPS_TO_MECHANISM]->(:Mechanism)`** subgraphs.
   - Separates distinct streams inside the same contract (e.g., non-refundable upfront fees vs. refundable product shipments; blank vendor-beneficiary L/Cs vs. conditional security deposits; split refund executors vs. economic bearers).
   - Evaluates directional `:CONFUSABLE_WITH` distinctions and multi-criterion `:EVOLVES_TO` edges with strict evidence contracts (weak-clue blocking, polarity checks, conflict surfacing, and 2-hop gating).

2. **Orthogonal `.rl` State-Transition Workbench (`Flow.rl ⊗ Rules.rl`)**
   - **Axis X (`flow.rl`)**: Live-authored or contract-extracted entity, payment-stream, and finite-state transition graph.
   - **Axis Y (`rules.rl`)**: Pure, swappable domain mechanism & evolution-rule pack (never mutated by individual case evidence).
   - **Per-Cell Orthogonal Isolation vs. Shared-Entity Broadcast**: Evaluates every `(Instance Unit × Rule Edge)` cell independently so refuting stream `C1` prunes **only `C1`** (never `C2`/`C3`), ambiguous quotes (`"C1 or C2"`) block pruning (`SCOPE_AMBIGUOUS`), and evidence on a shared intermediary/parent entity (`E`, `D1`, or `CONTROLS*1..4` parent `A`) broadcasts cleanly along active Relate edges to every dependent stream.
   - **Separate & Composite Binary `.rl` Export + Live Import**: Export standalone `flow.rl`, standalone `rules.rl`, or the composite **`orthogonal_product.rl`** (`:ProductState` + `:PRODUCT_TRANSITION` + `:ON_INSTANCE` + `:ON_RULE`), and upload/re-import `.rl` files live.

3. **Native Relate Cypher `*2..6` Cross-Contract Cycle Detection & Counterfactual Cuts**
   - Detects circular outsourcing (`A → B → C → A`), cross-document cash-sweep loops, and multi-hop subcontracting chains that look benign in any single contract, with 1-click counterfactual edge toggling (`cycles: 1 → 0`).

4. **3D Sphere Fiber-Bundle Linkage & Swappable `.rl` Domain Packs**
   - Projects live instance streams and detected cycles as orbital fiber satellites (`r = 1.18`) floating radially above their anchored mechanisms on the 3D Mechanism Sphere (`r = 1.0`), with bidirectional click inspection.
   - Swap the Axis-Y `.rl` pack live (e.g., `project-decisions` ↔ `analogy-smokescreen` DLC with native Cypher 25 `relate.Vector` embeddings + exact rational / opt-in **Lean 4** numeric axiom verifiers `B75`, `B76`, `B78`) and watch the exact same `flow.rl` re-project orthogonally.

5. **Headless-First Architecture & Zero-Dependency MCP Server (`structmem_mcp.py`)**
   - The Web UI is an optional zero-dependency viewer; the entire engine runs headless via Python SDK, CLI (`review_contract.py`, `demo_orthogonal_rl.py`, `demo_dlc_swap.py`), REST/binary `.rl` API, and a pure-stdlib JSON-RPC 2.0 **stdio MCP Server (`structmem_mcp.py`)** exposing 7 tools so any AI agent can read, mutate, broadcast, and export `.rl` graphs natively without a browser.

---

## How We Built It
- **Storage & Query Engine**: Embedded **Neo4j Relate (`relate-db==1.5.0`)** using Cypher 25 variable-length path matching (`*2..6`), `CONTROLS*1..4` reachability, transactional upserts, per-user/per-pack isolation, and persisted `relate.Vector` (`FLOAT32` cosine similarity + graph traversal in one query).
- **Verification & Guardrails**: Every extracted fact, stream, entity relation, and reviewer observation is gated by strict verbatim substring verification (`quote in text`), directional payer-vs-payee checks, and security-instrument grounding (zero hallucinated triggers). Quantitative axioms (`B75`, `B76`, `B78`) run exact rational verification with optional local **Lean 4** compilation.
- **Evaluation & Real Corpus**: Verified against **6 public procurement / US FAR & SEC clauses** (`eval_real_cases.py`), **7 signed SEC EDGAR contracts** from CUAD v1 (DOI `10.5281/zenodo.4595826`, CC BY 4.0) in a transparent **3-arm retrieval ablation** (`pure_flat` TF-IDF vs. `flat` with shared rules vs. `graph` directed Relate traversal), **18 paraphrase/counterfactual variants**, and **78 unit tests**.

---

## Challenges We Ran Into
1. **Contract-Level Over-Pruning on Multi-Stream Contracts**: Early live LLM testing on a 3-stream dispatch scenario (`A → B → C1/C2/C3 → E → D1/D2`) exposed that evaluating `B37a → B17b` at contract level caused a refutation on `C1` to prune `C2` and `C3`, and caused `C1 refuted + C2 confirmed` to falsely collide into `reviewer_conflict`. Separating the instance axis (`flow.rl`) from the rule axis (`rules.rl`) solved this structurally at the root.
2. **Ungrounded LLM Security False Alarms**: Even with verbatim quotes, a fast LLM occasionally labeled an ordinary labor-dispatch quote as `beneficiary_side="vendor"`. Requiring verbatim security-instrument wording in the cited quote eliminated the false alarm while preserving zero-shot recall on unseen SEC contracts.
3. **False Orthogonality (Coupled Shared Entities)**: Pure row isolation prevents unfair cross-stream pruning, but real systemic risks (e.g., a frozen intermediary `E`) must propagate to every stream traversing `E`. Adding native Relate `CONTROLS*1..4` + active-edge reachability unified local isolation and topology-aware broadcast cleanly.
4. **Honest Ablation Design**: Our first flat baseline accidentally inherited graph priority rules. We rebuilt `eval_graph_ablation.py` as a transparent 3-arm harness (`pure_flat` vs. `flat` vs. `graph`) over identical flattened `.rl` records and budgets.

---

## Accomplishments That We're Proud Of
- **78 / 78 unit tests passing**, 100% offline & zero API keys required (with optional BYOK LLM verified on live DeepSeek Flash and optional local Lean 4).
- **Self-Describing `:GraphManifest`, Schema-Driven UI & Sparse Dual Transpose (`L0–L3`)**: Every exported `.rl` embeds a versioned `:GraphManifest` (`role`, `capabilities`, `cycle_edge_types`, `provides_anchors`, `ui_schema_json`) with live Cypher drift verification. The Workbench authoring form adapts dynamically to any loaded `.rl`'s schema and custom edge types (e.g., `CALLS`, `DEPENDS_ON`), degrades transparently from **`L3_EXACT`** → **`L2_PARTIAL_FALLBACK`** → **`L1_TOPOLOGY_ONLY`** → **`L0_EMPTY`**, and supports **sparse bidirectional Axis X ↔ Axis Y transpose** (`Transpose → Axis X` / `Transpose → Axis Y`) with preserved `reverse_anchors_json` and a 3D sphere clutter cap so large rule packs project cleanly onto smaller instance graphs.
- **3-Arm Structural & Orthogonal Benchmark (`eval_orthogonal_benchmark.py`, 12 deterministic tasks)**:
  - `flat_contract_rules` (shared rules, contract level): **`2 / 12`** (`0/4` multi-stream isolation, `2/4` entity broadcast, `0/2` cross-contract cycles, `0/2` figure-8 dual loops).
  - `flat_independent_rows` (per-stream flat table, no graph topology): **`4 / 12`** (`4/4` multi-stream isolation, `0/4` entity broadcast, `0/2` cross-contract cycles, `0/2` figure-8 dual loops).
  - `relate_orthogonal_graph` (Neo4j Relate `Flow.rl ⊗ Rules.rl` + `CONTROLS*1..4` + `*2..6`): **`12 / 12` PASS** across all four families.
- **Real SEC 3-Arm Retrieval Ablation (`data/real_cases/ablation/cases.json`)**:
  - `pure_flat` (TF-IDF): `0/4` required checks, `1/7` required actions, `4/6` & `2/4` safe controls clean.
  - `graph` (Neo4j Relate): **`3/4` required checks, `7/7` required actions, `6/6` & `4/4` safe controls clean**, pruning off-graph triggers while providing directed path provenance (`10/10` exact assessments in BYOK LLM mode).
- **Zero-False-Positive Synthetic & Public Baseline (`eval_flat_baseline.py`)**: Relate `0 FP / 0 FN` and `5/5` binary counterfactuals vs. flat keyword `4 FP / 4 FN`, `3 FP`, and `0/5`.
- **Composable Binary `.rl` Portability**: Export separate `flow.rl` (40 KB), `rules.rl` (94 KB), or composite `orthogonal_product.rl` (118 KB) and re-import them live with zero database server setup.

---

## What We Learned & Honest Limitations
- **Why graphs beat flat RAG**: Not because graphs extract text magically better, but because graphs preserve **direction, scope, provenance, cycles, and counterfactual causality** across edges and documents.
- **Current Boundaries**: Cross-hundred-document automatic entity resolution (merging divergent legal aliases across unrelated filings) still requires human review or a dedicated resolution layer; embedded `.rl` files use single-writer locking suited for local-first single-user workflows; and our 3-contract circular sweep scenarios are synthetic topologies (paired alongside 13 real single-contract public/SEC filings).
- **External Demo Stress-Tests**: In the demo video, we also hot-swap an external 106-mechanism, 19-domain Markov `.rl` graph and an unrelated microservice `.rl` graph to stress-test zero-code `.rl` portability, `L1–L3` graceful degradation, and sparse bidirectional transpose—independent of the bundled contract-review packs (`project-decisions` and `analogy-smokescreen`).
- **Audit vs. Filter Projection Semantics**: Today StructMem uses a fail-safe `L2_PARTIAL_FALLBACK` notice by default so unmapped nodes in high-stakes contract audits are never silently dropped; in reverse/large-library transposes this acts as a transparent out-of-scope coverage indicator rather than a hard failure. As a next step, we will declare `projection_mode: "audit" | "filter"` directly inside `:GraphManifest` so each `.rl` graph carries its own alerting policy.

---

## What's Next
- **Higher-Order Orthogonal Axes**: Compose a 3rd `.rl` axis (`timeline.rl` or `ownership.rl`) with lazy sparse projection so only active subgraphs materialize.
- **Interactive Entity Alias Resolver**: Human-in-the-loop cross-document canonicalization backed by Relate vector similarity and persisted sidecar adapter recipes.
- **Shared Multi-Writer Sync**: Optional server-backed sync layer for multi-reviewer team workflows while preserving single-file `.rl` offline portability.

---

## Built With
`neo4j-relate` `cypher` `python` `lean4` `svg` `canvas-3d` `html5` `rest-api`

---

## Recommended Devpost Screenshots (4 High-Signal Images)
1. **Real SEC Multi-Stream Review (`Azul/ATR`)**: showing `Payment streams & structural findings` (`B46` reversed L/C + `B37a` deposit) and `Send to State .rl Workbench ⊗`.
2. **Orthogonal Workbench (`C1/C2/C3`)**: showing `C1 = CONFLICT (⇐ broadcast: D1)`, `C2 = OPEN`, `C3 = CONFIRMED (⇐ broadcast: D1)`, and `PRODUCT_TRANSITION` edges.
3. **3-Doc Cross-Contract Loop (`*2..6`)**: side-by-side before/after counterfactual edge cut (`Cycles: 1 → 0`).
4. **3D Mechanism Sphere with Orthogonal Fiber Overlay**: orbital satellites floating above base-sphere mechanisms + `Mechanism pack` selector.
