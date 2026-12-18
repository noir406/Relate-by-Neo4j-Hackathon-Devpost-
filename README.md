# StructMem on Neo4j Relate

**Single-File Structural Memory for Pre-Signing Contract Reviews & Pluggable Reasoning Packs**

*Built for the [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) (Submission Deadline: Dec 11, 2026 18:00 PST / Dec 12, 2026 10:00 Beijing Time)*

---

## Why Relate + What It Solves

Flat vector RAG retrieves paragraphs with similar surface keywords—and fails when a new contract uses different phrasing for the same structural risk, or reuses the same keywords while keeping full refund liability on the payee.

**StructMem** runs an embedded, zero-server **Neo4j Relate (`.rl`)** property graph per user and per domain pack:

1. **Flagship Vertical — Pre-Signing Prepayment Recovery Review (`project-decisions` pack)**  
   Before wiring an advance payment under a procurement contract, StructMem extracts verbatim quotes for **Payee, Delivery Party, Refund Obligor, and Backstop**, queries the `.rl` evidence graph (`REVIEWS_PREPAYMENT`, `CONTRASTS_WITH`, `CONFUSABLE_WITH`, and 2-hop `EVOLVES_TO` triggers), surfaces past postmortems **only when liability split is backed by quoted text**, and generates concrete verification questions for missing or conflicting clauses.
2. **Pluggable `.rl` Domain Packs — Same Engine, Swappable Reasoning Graph (`analogy-smokescreen@1.1.0` DLC)**  
   Swap a single `.rl` file to replace the entire connected reasoning layer—ontology (`:Mechanism`), disambiguation boundaries (`:CONFUSABLE_WITH`), conditional next-hop warnings (`:EVOLVES_TO`), persisted Cypher 25 `relate.Vector` embeddings (`m.emb`), anchored cases (`:PersonalMemory`), and quantitative axiom bindings (`:Axiom`).
3. **Cypher 25 Native `relate.Vector` Hybrid Retrieval & Deterministic / Lean 4 Verification (`B75`, `B76`, `B78`)**  
   Single-query Cypher 25 `vector.similarity.cosine()` combined with graph edge traversal inside `.rl`, paired with exact rational verifiers for Base-Rate Fallacy (`B75`, including zero-key offline prose auto-extraction), Simpson's Reversal (`B76`), and Discrete Ergodicity Breaking (`B78`), plus opt-in real local **Lean 4** theorem compilation (`--lean`).
4. **Live Orthogonal State-Transition `.rl` Workbench & 3D Sphere Fiber-Bundle Linkage (`Flow.rl ⊗ Rules.rl`)**  
   Separates live instance / funding-flow / state-transition graphs (**Axis X: `flow.rl`**) from reusable domain rule packs (**Axis Y: `rules.rl`**). Evaluates every `(Instance Unit × Rule Edge)` cell independently (so refuting stream `C1` never prunes `C2`/`C3`, and ambiguous `"C1 or C2"` blocks pruning), detects cross-contract entity/subcontracting/cash-sweep cycles via native Relate Cypher `*2..6` with 1-click counterfactual edge cuts, exports separate (`flow.rl`, `rules.rl`) or composite orthogonal (`product.rl` with `:ProductState` + `:PRODUCT_TRANSITION`) binary `.rl` files, supports live `.rl` re-import, and projects orbital fiber satellites (`r = 1.18`) directly onto the 3D Mechanism Sphere (`r = 1.0`).

---

## Architecture

```mermaid
flowchart TD
    A["Past Postmortem · POST /add"] --> B["Extract fact, trigger condition, verdict & changed clause\nPreserve raw_text & source"]
    B --> C{"Admission Control\nComplete fields · Grounded mechanism · Same-scenario dedup"}
    C -->|Missing info or existing ID| D["Return needs_info or existing memory_id"]
    C -->|Passed| G[("Embedded Neo4j Relate (.rl)\nMechanismPack · Mechanisms + relate.Vector\nCONFUSABLE_WITH · EVOLVES_TO · VerificationCache")]
    Q["New Contract / Proposal\nCLI · Web UI · POST /search"] --> R["Quoted fact extraction & pack routing\n(Zero-key offline + relate.Vector, or optional BYOK/Ollama)"]
    R --> L["Cypher 25 query in user's .rl\nRecall verbatim quotes · Compare CONFUSABLE_WITH · Check EVOLVES_TO"]
    G --> L
    L -->|Reviewer confirms condition with quote| N["Follow up to 2 directed hops\nRetrieve anchored cases at each destination"]
    N --> P["Return quotes, contrasts, 2-hop warnings & missing-evidence checks"]
    L -->|Applicable quantitative axiom| V["Exact rational check (B75 / B76 / B78)\nVersioned cache · Opt-in real Lean 4 compile"]
    V --> P
    L --> P
```

---

## Relate Graph Model (Cypher 25, Embedded `.rl`)

- **Strict Per-User & Per-Pack Isolation**: Each `.rl` file binds itself to `(:MechanismPack {id, version})` and blocks accidental cross-pack overwrites (`ValueError`). Private user postmortems stay strictly in the user's local `.rl` file.
- **Typed Graph Relationships**:
  - `(:PersonalMemory)-[:ANCHORED_TO {evidence_basis}]->(:Mechanism)`: Verbatim cases (`raw_text`, `source`, `fact`, `trigger_condition`, `outcome_or_verdict`, `changed_clause`). Out-of-graph records save cleanly as `(:PendingCandidate)`.
  - `(:Mechanism)-[:CONFUSABLE_WITH {shared_surface, source_required_evidence, target_required_evidence, separator_question}]->(:Mechanism)`: Explicit directional disambiguation boundaries.
  - `(:Mechanism)-[:EVOLVES_TO {condition_id, trigger, evidence_note}]->(:Mechanism)`: Strictly directed conditional escalation edges; only non-empty triggers are loaded, and multi-hop expansion requires verbatim quoted confirmation.
  - `(:PrepaymentCase)-[:REVIEWS_PREPAYMENT]->(:Mechanism)` & `[:CONTRASTS_WITH]`: Boundary & counterexample structure for pre-signing prepayment review.
- **Cypher 25 Native `relate.Vector`**: `:Mechanism.emb` stores L2-normalized `FLOAT32` vectors (`vector($vec, $dim, FLOAT32)`) persisted inside `.rl` via zero-dependency `GraphTfIdfEmbedder` (or optional `SentenceTransformerEmbedder` / Ollama `/embeddings`). `RelateMemoryStore.hybrid_vector_graph_search()` runs `vector.similarity.cosine()` + `CONFUSABLE_WITH` + `EVOLVES_TO` in one Cypher 25 query.

---

## 3-Minute Quickstart

Tested on Windows x64, Python 3.11.5, `relate-db==1.5.0`.

```bash
pip install -r requirements.txt

# 1. Run the full test suite
python -m unittest discover -s tests -v

# 2. Flagship CLI Demo — English multi-section procurement contract (zero API keys)
python review_contract.py data/demo_prepayment_en_split.txt

# 3. Flagship Web UI
python server.py --port 8765 --demo-seed
# Open http://127.0.0.1:8765

# 4. Pluggable .rl DLC Swap Demo — Project Decisions vs English Meme-Backed Analogy DLC + relate.Vector + B75/B76/B78
python demo_dlc_swap.py
# Add --lean if local Lean 4 (`lean` on PATH) is installed for live theorem compilation:
python demo_dlc_swap.py --lean

# 5. Orthogonal State-Transition .rl Workbench Demo & 3-Arm Structural Benchmark (Flow.rl ⊗ Rules.rl)
python demo_orthogonal_rl.py
python eval_orthogonal_benchmark.py     # 12 structural tasks: flat_contract_rules (2/12) vs flat_independent_rows (4/12) vs Relate (12/12)

# 6. Agent-Native Zero-Dependency MCP Server (stdio JSON-RPC 2.0 over Relate .rl, headless / no HTML)
python structmem_mcp.py --db :memory: --pack project-decisions

# 7. Reproducible Evaluations (all work 100% offline; add --env-file .env for BYOK LLM)
python eval_contract_review.py          # 18/18 synthetic variants (6 families x base/paraphrase/counterfactual)
python eval_real_cases.py               # 6/6 verified public procurement & US FAR/SEC contract clauses (54/54 checks)
python eval_flat_baseline.py            # Flat keyword baseline vs full Relate review pipeline
python eval_dlc_analogy.py --offline-only --vector-tfidf   # 20-case English stress eval on analogy-smokescreen DLC
```

### Check a path without a full projection

In **State .rl Workbench**, load the multi-stream example and expand **Check path bounds**.
Choose `B` to `D2` and enter `PAYS, PAYS`. The same read-only query is available as
`StateFlowWorkbench.path_bounds(**query)`, HTTP `POST /workbench/path_bounds`, and MCP
`workbench_path_bounds`. For example, send this JSON to the running demo.

```json
{
  "start": "B", "target": "D2", "steps": ["PAYS", "PAYS"],
  "uncertain_edge_ids": ["e2", "e5"], "complete": false
}
```

| Change to the example | Result | What to check |
| --- | --- | --- |
| Use the JSON above | `UNKNOWN` | Only `e5` needs review. The payment on `e2` belongs to C1. |
| Clear the uncertain list | `REACHABLE` | The witness uses `e4` and `e5`, both on C2. |
| Select stream C1 | `UNKNOWN` | No C1 path is recorded. Missing evidence could change the answer. |
| Keep C1 and confirm complete coverage | `UNREACHABLE` | Even the graph of all possible enabled edges has no C1 path to D2. |

The query follows 1–32 exact, ordered relationship types. It permits revisiting nodes
and edges. A blank stream accepts any single stream. Shared edges preserve the current
stream binding. Disabled edges are excluded. All enabled edges outside the uncertain
list must be certain in every interpretation. A witness on these edges proves existence.
Otherwise the search keeps only uncertain edges on complete candidate walks, including
parallel alternatives. Mutually exclusive edges can form a possible walk, so that result
stays `UNKNOWN`. A search budget error is also inconclusive.

Leave `complete` off unless every possible relevant edge is represented. These checks
apply to the normalized graph. They cannot certify extraction completeness, infer which
claims are true, or prove a contract obligation. A caller can inspect the residual IDs
in the flow and supply more evidence. The query makes no model calls.

Normal projections also check the directed graph of enabled edges for acyclicity.
An acyclic graph skips the variable-length cycle query. Otherwise Relate still checks
the original hop limits and relationship types across streams.

### English judge walkthrough

After dependency installation, start a fresh offline demo with `python server.py --port 8765 --db :memory: --demo-packs`. Open http://127.0.0.1:8765 and select **Contract and memory tools** from the mechanism graph.

1. Select **Run example**. The synthetic contract shows **Entity Split**, with the payee and refund obligor highlighted and quoted.
2. Select **Partial Contract**. The English excerpt shows **Evidence Missing**. In **What to verify next**, **B37a → B38** ranks ahead of **B37a → B17b**. Open an edge to see **Confirm if** and **Prune if**. Both paths remain pending evidence.
3. Select **Real US SEC clause (Retained)**. The English source is a signed supply agreement. **Liability Retained** replaces the previous assessment and withdraws the evolution checks.

The optional Fujian guarantee example preserves its original Chinese clauses. To load these contracts into an earlier Project Decisions database, pass `--pack project-decisions --db PATH_TO_YOUR_RL` at startup.

```bash
python review_contract.py data/demo_prepayment_en_partial.txt --lang en --json
python demo_project_pack.py
python -m unittest discover -s tests -p test_prepayment_demo_http.py -v
```

`demo_project_pack.py` reproduces the evidence sequence. A shared ledger leaves both conditions open. Proof of an actual payout clears the first B38 condition. A separate cash forecast is required to confirm dependence on future receipts. Evidence of an available replacement then rules out B78 while retaining the confirmed B38 path.

In the web editor, **Apply reviewer evidence** accepts the same JSON as the CLI's `--evidence-file` or the optional `condition_evidence` field on `POST /review_prepayment`. The example below records a judgment about an actual payout. The quote must appear in the submitted text.

```json
{
  "current_receipts_pay_old_obligations": {
    "observations": [
      {
        "criterion_id": "prior_payout",
        "status": "confirmed",
        "quote": "New deposits for unshipped machines are paying refunds on older orders."
      }
    ]
  }
}
```

For edges with named criteria, submit `criterion_id` with each judgment. The edge inspector shows each judgment, original quote and outstanding evidence request. Reviewers judge unfamiliar wording and confirm that all passages refer to the same payment, obligation and period.

When an excerpt names a collection agent or describes remittance, withheld proceeds or cash escrow, the review attaches the applicable document request to a Relate distinction and shows the clauses that prompted it. An identified collection agent establishes where to send the payment. Its refund authority remains a separate check.

For retrieval ablation, `eval_graph_ablation.py --manifest data/real_cases/ablation/cases.json` compares **three transparent arms** on the exact same flattened `.rl` records (72 records) and Top-5 candidate / Top-3 question budget:
1. **`pure_flat`**: Pure TF-IDF over all flattened `.rl` records (no graph priorities, arrangement bindings, or retained-case gating).
2. **`flat`**: Flattened `.rl` records with shared extraction rules, clue priorities, and retained-case gating (isolating graph reachability only).
3. **`graph`**: Directed Neo4j Relate traversal (`CONTRASTS_WITH` / `CONFUSABLE_WITH` / `EVOLVES_TO` 1–2 hops) with edge provenance and 2-hop evidence gating.

Add `--env-file .env` to run the same ablation with live BYOK LLM extraction (which also extracts multi-stream `payment_streams[]` and handles unseen passive/causative phrasings with strict verbatim `quote in text` verification).

### Optional BYOK / Local Ollama Configuration
Copy `.env.example` to `.env` and set any OpenAI-compatible provider—including **local Ollama (`LLM_BASE_URL=http://127.0.0.1:11434/v1`)** for a 100% local zero-cloud stack, OpenAI, or DeepSeek (`deepseek-chat` / `deepseek-flash`). All demos, evaluations, and tests run reproducibly without any API key.

---

## Verified Benchmark & Evaluation Summary

| Suite | Mode | Verified Result | Details |
|---|---|---|---|
| **Full Unit & Integration Tests** (`tests/`) | Offline (+ real Lean 4) | **66 / 66 OK** | Persistence, user & pack isolation, English review, multi-stream `ContractReview → PaymentStream → Mechanism` Cypher subgraphs, evidence conflicts, real contracts, `relate.Vector`, `B75/B76/B78`, 3-arm ablation |
| **Verified Public Contracts** (`eval_real_cases.py`) | Offline & DeepSeek Flash | **6 / 6 PASS** (`54 / 54` checks) | 3 CN public procurement contracts (Gansu, Fujian, Hunan) + 3 US public clauses (`FAR`, `SEC Miltenyi/Bellicum`); SHA-256 & URL provenance in [docs/real-materials.md](docs/real-materials.md) |
| **3-Arm Retrieval Ablation on Real SEC Contracts** (`eval_graph_ablation.py --manifest data/real_cases/ablation/cases.json`) | Offline & DeepSeek Flash | **`graph` vs `pure_flat`**: Actions **7/7 vs 1/7** (`5–0` paired), Checks **3/4 vs 0/4** (`2–0` paired), Safe Controls **6/6 & 4/4 vs 4/6 & 2/4**; **`graph` vs `flat` (shared rules)**: equal 1-hop hits, `graph` prunes unreachable off-graph trigger (`6` vs `7`) + provides directed path provenance & 2-hop gating | 7 signed SEC EDGAR contracts from CUAD v1 (CCA/Emerson, Pharmagen/CSE, iDreamSky/Dazzle, Miltenyi/Bellicum, Azul/ATR blank L/C, El Banco/Flag Bank, Profound/Philips) + 1 existing SEC safe control + 2 synthetic counterfactuals; provenance in [data/real_cases/ablation/provenance.json](data/real_cases/ablation/provenance.json) |
| **Multi-Stream Relate Subgraph** (`structmem/streams.py`, `structmem/store.py`) | Offline & DeepSeek Flash | Persists `(:ContractReview)-[:HAS_STREAM]->(:PaymentStream)-[:MAPS_TO_MECHANISM]->(:Mechanism)` natively in Relate `.rl`, routing distinct flows independently: **non-refundable upfront carve-outs** (`B37a`) alongside refundable goods (`rebuts_split`), **split refund executor vs. bearer** (`B17b`), and **vendor-beneficiary blank L/C templates** (`B46`) alongside deposit return (`B37a`) | Per-stream `stream_assessment`, deterministic idempotency, strict `user_id` isolation across `.rl` reopen, and every quote verified verbatim (`quote in text`) |
| **Counterfactual Prepayment Suite** (`eval_contract_review.py`) | Offline | **18 / 18 PASS** (`72 / 72` facts) | 6/6 paraphrase pairs, 6/6 counterfactual pairs (CN + EN) |
| **Flat Keyword vs Relate Pipeline** (`eval_flat_baseline.py`) | Offline | **0 FP / 0 FN** vs **4 FP / 4 FN** (synth); **0 FP** vs **3 FP** (public); **5/5** vs **0/5** binary counterfactuals | Compares complete flows; honest limits documented in [docs/oab-prepayment-audit.md](docs/oab-prepayment-audit.md) |
| **Pluggable Analogy DLC** (`eval_dlc_analogy.py`) | Offline + `relate.Vector` | **17 / 20 Top-1**, **19 / 20 Top-2**, **2 / 2** out-of-graph abstention (`0.12s`) | 22 mechanisms, 18 `CONFUSABLE_WITH`, 22 `EVOLVES_TO` (incl. 4 Core→D7 bridges), 23 English meme-backed & real cases; reaches **20 / 20** with fast BYOK LLM |

### Honest Boundaries
- **Offline regex extraction vs. BYOK LLM**: Offline pattern rules exist so every demo, test, and ablation runs reproducibly with zero API keys, but offline regexes naturally miss unseen passive/causative contract syntax (e.g., `Flag Bank` *"cause the Escrow Agent to refund"*, `Profound/Philips` *"returned to Philips in exchange for a full refund"*, and unseen CUAD holdout contracts). Passing `--env-file .env` delegates open-ended legal reading to any BYOK LLM while keeping strict verbatim `quote in text`, directional payer-vs-payee checks, and Relate graph gating.
- **Ablation transparency**: In `eval_graph_ablation.py`, `pure_flat` (true flat TF-IDF) fails on both precision and safe-case retraction (`1/7` actions, `0/4` checks, `2/4` forbidden-check clean), whereas `flat` (which shares the same extraction rules, clue priorities, and retained-case gating) matches `graph` on 1-hop hits while leaking an unreachable off-graph trigger (`7` vs `6`). Relate's distinct contribution on top of shared rules is directed path provenance, pruning unreachable triggers, and strictly gating multi-hop traversal (`B37a → B38 → B78`) on verified per-criterion evidence.
- **Public contract coverage**: Real signed contracts with an explicit third-party collection agent or split parent-payee/shell-refund structure remain rare in public filings; [data/real_cases/ablation/provenance.json](data/real_cases/ablation/provenance.json) adds seven verbatim signed SEC EDGAR contracts (CUAD v1, CC BY 4.0) alongside the six court/arbitration records in [data/real_cases/supporting.json](data/real_cases/supporting.json).
- Swapping a `.rl` file hot-swaps ontology, disambiguation boundaries, evolution warnings, `relate.Vector` indices, anchored cases, and axiom bindings; domain-specific multi-slot extractors (such as `structmem/prepayment.py`) sit as thin vertical adapters on top of the `.rl` substrate.
- See [docs/DEMO_SCRIPT_90S.md](docs/DEMO_SCRIPT_90S.md) for a step-by-step 90-second Devpost video recording guide.

---

## Hackathon Disclosures

- **Prior-project reuse**: Mechanism taxonomy IDs and `B75`/`B76`/`B78` rule specifications are distilled from our prior open research repository (`abstract-map-v2`); all Neo4j Relate `.rl` storage, Cypher 25 `relate.Vector` hybrid queries, admission control, prepayment review, real-contract evaluations, English meme-backed DLC export, and verification pipelines were built for this hackathon.
- **AI usage disclosure**: AI coding assistants were used for architecture review, scaffolding, test authoring, and documentation; all tests, real public-contract checks, and Lean 4 verifications were executed and verified locally.

## License
MIT
