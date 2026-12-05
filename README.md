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

## 3-Minute Quickstart (100% Zero-Key Offline Out of the Box)

Tested on Windows x64, Python 3.11.5, `relate-db==1.5.0`.

```bash
pip install -r requirements.txt

# 1. Run full unified test suite (37 tests — persistence, isolation, real contracts, DLC, relate.Vector, Lean 4)
python -m unittest discover -s tests -v

# 2. Flagship CLI Demo — English multi-section procurement contract (zero API keys)
python review_contract.py data/demo_prepayment_en_split.txt

# 3. Flagship Web UI — click "Run example" for instant English prepayment review + graph paths
python server.py --port 8765 --demo-seed
# Open http://127.0.0.1:8765

# 4. Pluggable .rl DLC Swap Demo — Project Decisions vs English Meme-Backed Analogy DLC + relate.Vector + B75/B76/B78
python demo_dlc_swap.py
# Add --lean if local Lean 4 (`lean` on PATH) is installed for live theorem compilation:
python demo_dlc_swap.py --lean

# 5. Reproducible Evaluations (all work 100% offline; add --env-file .env for BYOK LLM)
python eval_contract_review.py          # 18/18 synthetic variants (6 families x base/paraphrase/counterfactual)
python eval_real_cases.py               # 6/6 verified public procurement & US FAR/SEC contract clauses (54/54 checks)
python eval_flat_baseline.py            # Flat keyword baseline vs full Relate review pipeline
python eval_dlc_analogy.py --offline-only --vector-tfidf   # 20-case English stress eval on analogy-smokescreen DLC
```

### Optional BYOK / Local Ollama Configuration
Copy `.env.example` to `.env` and set any OpenAI-compatible provider—including **local Ollama (`LLM_BASE_URL=http://127.0.0.1:11434/v1`)** for a 100% local zero-cloud stack, OpenAI, or DeepSeek (`deepseek-chat` / `deepseek-flash`). All demos, evaluations, and tests run reproducibly without any API key.

---

## Verified Benchmark & Evaluation Summary

| Suite | Mode | Verified Result | Details |
|---|---|---|---|
| **Full Unit & Integration Tests** (`tests/`) | Offline (+ real Lean 4) | **37 / 37 OK** (`7.3s`) | Persistence, dedup, user & pack isolation, real contracts, `relate.Vector`, `B75/B76/B78` |
| **Verified Public Contracts** (`eval_real_cases.py`) | Offline | **6 / 6 PASS** (`54 / 54` checks) | 3 CN public procurement contracts (Gansu, Fujian, Hunan) + 3 US public clauses (`FAR`, `SEC Miltenyi/Bellicum`); SHA-256 & URL provenance in [docs/real-materials.md](docs/real-materials.md) |
| **Counterfactual Prepayment Suite** (`eval_contract_review.py`) | Offline | **18 / 18 PASS** (`72 / 72` facts) | 6/6 paraphrase pairs, 6/6 counterfactual pairs (CN + EN) |
| **Flat Keyword vs Relate Pipeline** (`eval_flat_baseline.py`) | Offline | **0 FP / 0 FN** vs **4 FP / 4 FN** (synth); **0 FP** vs **3 FP** (public); **5/5** vs **0/5** binary counterfactuals | Compares complete flows; honest limits documented in [docs/oab-prepayment-audit.md](docs/oab-prepayment-audit.md) |
| **Pluggable Analogy DLC** (`eval_dlc_analogy.py`) | Offline + `relate.Vector` | **17 / 20 Top-1**, **19 / 20 Top-2**, **2 / 2** out-of-graph abstention (`0.12s`) | 22 mechanisms, 18 `CONFUSABLE_WITH`, 22 `EVOLVES_TO` (incl. 4 Core→D7 bridges), 23 English meme-backed & real cases; reaches **20 / 20** with fast BYOK LLM |

### Honest Boundaries
- Real signed contracts with an explicit third-party collection agent or split parent-payee/shell-refund structure remain rare in public filings; [data/real_cases/supporting.json](data/real_cases/supporting.json) registers six verified public court/arbitration records proving those structures occur in practice, while the corresponding extractor tests remain transparently labeled `synthetic`.
- Swapping a `.rl` file hot-swaps ontology, disambiguation boundaries, evolution warnings, `relate.Vector` indices, anchored cases, and axiom bindings; domain-specific multi-slot extractors (such as `structmem/prepayment.py`) sit as thin vertical adapters on top of the `.rl` substrate.
- See [docs/DEMO_SCRIPT_90S.md](docs/DEMO_SCRIPT_90S.md) for a step-by-step 90-second Devpost video recording guide.

---

## Hackathon Disclosures

- **Prior-project reuse**: Mechanism taxonomy IDs and `B75`/`B76`/`B78` rule specifications are distilled from our prior open research repository (`abstract-map-v2`); all Neo4j Relate `.rl` storage, Cypher 25 `relate.Vector` hybrid queries, admission control, prepayment review, real-contract evaluations, English meme-backed DLC export, and verification pipelines were built for this hackathon.
- **AI usage disclosure**: AI coding assistants were used for architecture review, scaffolding, test authoring, and documentation; all tests, real public-contract checks, and Lean 4 verifications were executed and verified locally.

## License
MIT
