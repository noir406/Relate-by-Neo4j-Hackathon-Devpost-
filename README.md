# StructMem on Neo4j Relate

**Single-File Structural Agent Memory for Proposal & Contract Decision Reviews**  
*Built for the [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) (Submission Deadline: Dec 11, 2026 18:00 PST / Dec 12, 2026 10:00 Beijing Time)*

---

## Who This Is For & What It Does

Our first target user is someone who repeatedly reviews different project proposals and contracts.

In Session 1, a past postmortem records **who collected money first, who actually bore the loss, and what clause was changed afterward** — preserving the original verbatim wording and provenance inside the user's own local **Neo4j Relate (`.rl`)** file.

In Session 2, when reviewing a new proposal with different wording in a completely different industry, the agent retrieves that original quote through the Relate graph, compares confusable sibling mechanisms to prevent false analogies, points out **which concrete evidence is missing in the new contract**, and lets the user decide whether to reuse the past lesson.

---

## Architecture: How One Memory Enters the Next Decision

```mermaid
flowchart TD
    A["Past Postmortem · POST /add"] --> B["Extract fact, trigger condition, verdict & changed clause\nPreserve raw_text & source"]
    B --> C{"Admission Control\nComplete fields · Grounded mechanism · Same-scenario dedup"}
    C -->|Missing info or existing ID| D["Return needs_info or existing memory_id"]
    C -->|Passed| G[("User's local Neo4j Relate .rl\nMechanisms · Private Memories · Verification Cache")]
    Q["New Proposal · POST /search"] --> R["Check who receives payment and bears refund liability\nUse verbatim evidence or ask for the missing role"]
    R --> L["Cypher 25 query in current user's .rl\nRecall quotes · Compare CONFUSABLE_WITH · Check EVOLVES_TO triggers"]
    G --> L
    L --> P["Return verbatim quotes, boundary checks & missing-evidence questions"]
    L -->|Numerical rule B75| V["Exact tp vs fp check (Lean audit is opt-in)\nVersioned cache · Preserves current input_source"]
    V --> P
    P --> F["Fast models: cite high-confidence past lessons directly"]
    P --> S["Strong models: receive quotes & boundaries, choose whether to cite"]
```

---

## Relate Graph Model (Cypher 25, Single `.rl` File per User)

- **Storage isolation**: Single-user local service. Each user has an isolated `.rl` file seeded from `structmem/seed.py`. Public repo contains only curated mechanism definitions and clearly labeled synthetic demo records; real users' raw postmortems stay strictly in their local `.rl` file.
- **Three distinct graph relationships**:
  1. `(:PersonalMemory)-[:ANCHORED_TO {evidence_basis}]->(:Mechanism)`: Links verbatim postmortems (`raw_text`, `source`, `fact`, `trigger_condition`, `outcome_or_verdict`, `changed_clause`) to structural mechanisms. Out-of-graph user paths can be stored cleanly as `(:PendingCandidate)` without forcing a match.
  2. `(:Mechanism)-[:CONFUSABLE_WITH {shared_surface, source_required_evidence, target_required_evidence, separator_question}]->(:Mechanism)`: Forward and reverse queries explicitly compare the required evidence of both mechanisms.
  3. `(:Mechanism)-[:EVOLVES_TO {prob, trigger, evidence_note}]->(:Mechanism)`: Directed questions about possible next steps. Matching wording helps a reviewer find the relevant condition to check.
- **Numerical Verification (`B75` implemented first)**:
  - `B75` (`AbstractMap.B75_FalsePositivesDominate`): exact rational comparison of true-positive count (`tp`) vs false-positive count (`fp`). Missing parameters return `CONDITIONAL` with exact `missing_slots`.
  - Versioned cache (`VerificationCache` node in Relate) reuses computation **only** when `(rule_id, rule_version, normalized_inputs)` match, while always preserving the current request's `input_source`.
  - **Lean 4 audit**: Use `python server.py --lean` to request Lean for numeric checks. The audit uses a separate witness cache. Only a successful local compile yields `lean_verified: true` and a witness.
  - `B76` (Simpson's Reversal) and `B78` (Discrete Ergodicity Breaking, where probability sum = 1 is an input check) are declared with accurate metadata in the public seed for Milestone 2 expansion.

---

## 3-Minute Quickstart (Works Offline or BYOK)

Tested on Windows x64, Python 3.11.5, `relate-db==1.5.0`.

```bash
pip install -r requirements.txt

# 1. Run Milestone 1 acceptance tests (persistence, idempotent dedup, user isolation, directional edges, B75 + Lean)
python -m unittest discover -s tests -v

# 2. Replay the 3 end-to-end scenarios against real Relate .rl files
python demo_replay.py

# 3. Start the local server (/add, /search, /verify, /graph/stats) & web UI
python server.py --port 8765 --demo-seed
# Open http://127.0.0.1:8765

# 4. Compare payment/refund decisions on six synthetic scenario groups
python eval_contract_review.py
# Optional model-backed extraction against the same fixtures
python eval_contract_review.py --env-file .env
```

### Optional BYOK LLM Configuration
Copy `.env.example` to `.env` and set any OpenAI-compatible provider (`LLM_BASE_URL`, `LLM_API_KEY`, `FAST_MODEL`, `STRONG_MODEL`). Only the minimal text needed for the routing step is sent to the LLM. Without an API key, offline mode still runs against the real Neo4j Relate `.rl` database with a fixed deterministic router for reproducible replay.

The payment/refund workflow shows quoted party roles from the current proposal. It recalls a risk-transfer case when the evidence assigns payment and liability to different parties. If one role is unclear, it asks who bears that obligation. The synthetic replay checks wording changes, responsibility changes, and missing terms. Its cases measure retrieval and evidence handling. A reviewer study is needed to measure contracts improved in practice.

---

## Evidence Status & Honest Boundaries

- **Verified in Milestone 1 (this repository)**:
  - Real `relate-db==1.5.0` `.rl` persistence across shutdown/restart, idempotent duplicate detection returning the exact existing `memory_id`, per-user `.rl` isolation, directional `CONFUSABLE_WITH` / triggered `EVOLVES_TO` Cypher 25 queries, out-of-graph `PendingCandidate` preservation, and `B75` exact numerical verification (with real local Lean 4 compilation when `lean` is on `PATH`).
- **Context from prior research (`abstract-map-v2`)**:
  - In a prior 8-case analogy blind evaluation, bare frontier reasoning scored `0.706` while injecting legacy uncurated cards scored `0.606`; on DeepSeek, `0.363` vs `0.509` also changed thinking settings. That finding directly motivated **Admission Control** and our **non-coercive strong-model policy** (presenting verbatim quotes + boundaries so strong models and users choose whether to cite).
  - Whether personal structural memory measurably improves contract-review decisions over *no-memory* and *vector-memory* baselines under identical model and token budgets is scheduled for **Milestone 2** controlled evaluation.

---

## Hackathon Disclosures

- **Prior-project reuse**: Mechanism taxonomy concepts and the `B75`/`B76`/`B78` rule specifications are distilled from our prior open research repository (`abstract-map-v2`), refactored here into a clean, single-file Neo4j Relate memory architecture with new storage, admission, isolation, and verification code.
- **AI usage disclosure**: AI coding assistants were used to assist with architecture review, scaffolding, test authoring, and documentation; all Relate `.rl` integration tests and numerical verifications were executed and verified locally.

## License
MIT
