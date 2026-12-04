# StructMem on Neo4j Relate

**Structural memory for project, contract and partnership decisions**

*Built for the [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) (Submission Deadline: Dec 11, 2026 18:00 PST / Dec 12, 2026 10:00 Beijing Time)*

---

## Who This Is For & What It Does

StructMem is for teams that review projects, contracts, and partnerships across industries. It links the team's own postmortems to reusable mechanisms, so a past failure can help a reviewer ask a more specific question before committing to a new decision.

The engine loads a versioned **mechanism package** into an embedded **Neo4j Relate (`.rl`)** file. The first package, [Project Decisions](data/project_decisions.json), includes 13 mechanisms across accountability and authorization, incentives and financing, and metrics and alerts. Every mechanism has a labeled synthetic postmortem for the demo.

For example, a machinery proposal can recall a rental postmortem about proceeds and refund liabilities landing in different entities. If the reviewer confirms that deposits now fund older refunds, the graph brings in a ticketing postmortem about rollover financing. Evidence of an irreversible funding deadline brings in a studio shutdown postmortem. Documenting independent continuation funding removes that second hop. Prepayment review is one scenario in the package. A metrics review can independently load the Simpson's reversal rule and check pooled rates against strata.

---

## Architecture: How One Memory Enters the Next Decision

```mermaid
flowchart TD
    A["Past Postmortem · POST /add"] --> B["Extract fact, trigger condition, verdict & changed clause\nPreserve raw_text & source"]
    B --> C{"Admission Control\nComplete fields · Grounded mechanism · Same-scenario dedup"}
    C -->|Missing info or existing ID| D["Return needs_info or existing memory_id"]
    C -->|Passed| G[("User's local Neo4j Relate .rl\nMechanisms · Private Memories · Verification Cache")]
    Q["New Proposal · POST /search"] --> R["Route to a mechanism in the selected package\nUse quoted evidence or surface a missing fact"]
    R --> L["Cypher 25 query in current user's .rl\nRecall quotes · Compare CONFUSABLE_WITH · Check EVOLVES_TO triggers"]
    G --> L
    L --> P["Return verbatim quotes, boundary checks & missing-evidence questions"]
    L -->|Reviewer confirms a condition with a quote| N["Follow up to two directed hops\nRetrieve past cases anchored at each destination"]
    N --> P
    L -->|Applicable quantitative rule| V["Exact numerical check\nB75 Lean audit is opt-in"]
    V --> P
    P --> F["Fast models: cite high-confidence past lessons directly"]
    P --> S["Strong models: receive quotes & boundaries, choose whether to cite"]
```

---

## Relate Graph Model (Cypher 25, Single `.rl` File per User)

- **Storage isolation**: Single-user local service. Each `.rl` file records the selected mechanism package ID and version. Use a separate file when selecting a different package. The published packages contain curated mechanism definitions and labeled synthetic records. Private postmortems live in the user's local file.
- **Three distinct graph relationships**:
  1. `(:PersonalMemory)-[:ANCHORED_TO {evidence_basis}]->(:Mechanism)`: Links verbatim postmortems (`raw_text`, `source`, `fact`, `trigger_condition`, `outcome_or_verdict`, `changed_clause`) to structural mechanisms. Out-of-graph user paths can be stored cleanly as `(:PendingCandidate)` without forcing a match.
  2. `(:Mechanism)-[:CONFUSABLE_WITH {shared_surface, source_required_evidence, target_required_evidence, separator_question}]->(:Mechanism)`: Forward and reverse queries explicitly compare the required evidence of both mechanisms.
  3. `(:Mechanism)-[:EVOLVES_TO {condition_id, trigger, evidence_note}]->(:Mechanism)`: Directed conditions. A quoted observation confirmed by the reviewer permits the next hop. The package contains hypotheses about when mechanisms connect, with no frequency estimates on those edges.
- **Numerical verification**:
  - `B75` (`AbstractMap.B75_FalsePositivesDominate`): exact rational comparison of true-positive count (`tp`) vs false-positive count (`fp`). Missing parameters return `CONDITIONAL` with exact `missing_slots`.
  - Versioned cache (`VerificationCache` node in Relate) reuses computation **only** when `(rule_id, rule_version, normalized_inputs)` match, while always preserving the current request's `input_source`.
  - **Lean 4 audit**: Use `python server.py --lean` to request Lean for numeric checks. The audit uses a separate witness cache. Only a successful local compile yields `lean_verified: true` and a witness.
  - `B76` calculates exact within-stratum and pooled rates. Use `strata` with `a_success`, `a_total`, `b_success` and `b_total` per stratum.
  - `B78` takes `outcomes` with `prob` and `mult` per outcome. It compares the exact population mean and representative multiplicative path, checks the probability sum, and reports when the exact cycle exceeds the computation budget.

---

## 3-Minute Quickstart (Works Offline or BYOK)

Tested on Windows x64, Python 3.11.5, `relate-db==1.5.0`.

```bash
pip install -r requirements.txt

# 1. Run Milestone 1 acceptance tests (persistence, idempotent dedup, user isolation, directional edges, B75 + Lean)
python -m unittest discover -s tests -v

# 2. Replay package traversal and the earlier end-to-end scenarios
python demo_project_pack.py
python demo_replay.py

# 3. Start the local server (/add, /search, /verify, /graph/stats) & web UI
python server.py --port 8765 --demo-seed
# Open http://127.0.0.1:8765
# Choose a JSON package explicitly for a custom store
python server.py --pack project-decisions --db my_project.rl

# 4. Record a prepayment review against the included synthetic contract
python review_contract.py data/demo_prepayment.txt
# Multisection demos. Both are adapted-template/synthetic.
python review_contract.py data/demo_prepayment_zh.txt
python review_contract.py data/demo_prepayment_en_split.txt
# Evaluate five scenario families with paraphrases and counterfactuals
python eval_contract_review.py
# Optional DeepSeek Flash extraction against the same fixtures
python eval_contract_review.py --env-file .env --no-cache
python eval_flat_baseline.py

# 5. Review the verified public-contract materials (provenance in docs/real-materials.md)
python review_contract.py data/real_cases/fujian-350001-fjxfzb-gk-2026017.txt
python eval_real_cases.py
# Optional DeepSeek Flash extraction on the real contracts
python eval_real_cases.py --env-file .env --no-cache
# Re-download the original PDFs/JSON and verify their SHA-256
python tools/fetch_real_materials.py
```

### Optional BYOK LLM Configuration
Copy `.env.example` to `.env` and set an OpenAI-compatible provider (`LLM_BASE_URL`, `LLM_API_KEY`, `FAST_MODEL`, `STRONG_MODEL`). The provider receives the active proposal or postmortem text when it is used for extraction or routing. Offline mode uses package-defined routing groups with the same Relate store. It supports reproducible examples and may abstain when a free-form paraphrase lacks those cues.

The prepayment CLI accepts UTF-8 contract text and shows the quoted payee, delivery party, refund obligor and refund backstop. It queries the B37a boundary case, its contrasting cases, and the outgoing comparison and evolution edges. The preview extends one more directed evolution hop and prints the trigger and evidence check at each step. In model mode a field with a valid source quotation is taken from the model; the rule extractor supplies fields lacking such a citation. The official DeepSeek client accepts `deepseek-chat` and `deepseek-flash`. See the [prepayment evaluation](docs/prepayment-evaluation.md) for the commands and results.

`data/real_cases/` holds three verified public procurement contracts (Gansu, Fujian, Hunan) with page-level provenance and two confusion traps: a template performance-bond refund clause that must not be read as prepayment coverage, and a contract where an 80% prepayment guarantee coexists with a separate 5% performance bond. `eval_real_cases.py` scores the same four facts, boundary decision, Relate edge and questions against the human-verified reading; see [real materials](docs/real-materials.md) for evidence, limits and the still-missing real families. `data/real_cases/supporting.json` additionally registers six verified public supporting materials for the third-party-collection and refund-liability-transfer families (two signed/judged collection arrangements plus four court/arbitration documents with verbatim quotes); they are evidence that the structures occur in practice and are deliberately not fed to the contract extractor as if they were contract text.

To open a second pack with the same store and search service, export a local sandbox bundle and point the server to the resulting file:

```bash
python export_analogy_pack.py /path/to/abstract-map-v2/web_sandbox/sandbox_data.json analogy_pack.rl
python server.py --db analogy_pack.rl
```

The export carries mechanism definitions and directed edges whose source supplies a trigger. It does not include scenario cards, private memories or locally authored condition details. Query the loaded file through `POST /search`, and pass a known `mechanism_id` for directed inspection.

### Directed checks in `POST /search`

Each direct check returns a `condition_id`, the trigger, and the evidence to look for. The reviewer can submit `condition_evidence` when the proposal supports or refutes the condition. The quote must occur verbatim in the active proposal and the status is the reviewer's judgment. Confirmed paths carry their quotes and destination memories. A missing or refuted condition stops that branch.

```json
{
  "query": "The marketplace collects payments. Refund liability stays with the supplier. New deposits are paying earlier refunds.",
  "condition_evidence": {
    "current_receipts_pay_old_obligations": {
      "status": "confirmed",
      "quote": "New deposits are paying earlier refunds."
    }
  }
}
```

---

## Evidence Status & Honest Boundaries

- **Verified in Milestone 1 (this repository)**:
  - Real `relate-db==1.5.0` `.rl` persistence across shutdown/restart, idempotent duplicate detection returning the exact existing `memory_id`, per-user `.rl` isolation, directional `CONFUSABLE_WITH` / triggered `EVOLVES_TO` Cypher 25 queries, out-of-graph `PendingCandidate` preservation, and `B75` exact numerical verification (with real local Lean 4 compilation when `lean` is on `PATH`).
- **Real public contracts (`data/real_cases/`, added 2026-12-05)**:
  - Three public procurement documents were downloaded and read page by page: a Gansu hospital equipment contract (30% prepayment, 3% retention, no performance bond collected), a Fujian university equipment contract (80% prepayment guarantee plus a separate 21,400 CNY performance bond), and a Hunan hospital contract announcement preview (80% prepayment against a prepayment guarantee). The manifest records announcement/attachment URLs, PDF SHA-256, clause pages and how each quote was checked (text layer vs. page image).
  - `eval_real_cases.py` reports `3/3` contracts and `27/27` checks in both offline and DeepSeek Flash modes. The real set deliberately keeps two failure modes visible: model quotes that are not verbatim are dropped, and a performance-bond boilerplate clause must not be reported as prepayment coverage.
  - Still absent as real material: a signed contract with an explicit third-party collection arrangement, and one where the refund obligation is explicitly assigned to a different entity from the payee. Those two families remain synthetic and are listed as open items in [real materials](docs/real-materials.md).
- **Context from prior research (`abstract-map-v2`)**:
  - In a prior 8-case analogy blind evaluation, bare frontier reasoning scored `0.706` while injecting legacy uncurated cards scored `0.606`; on DeepSeek, `0.363` vs `0.509` also changed thinking settings. That finding directly motivated **Admission Control** and our **non-coercive strong-model policy** (presenting verbatim quotes + boundaries so strong models and users choose whether to cite).
  - The English recording example is available from **Run example** on the home page. Start with `--demo-seed` to show the rental postmortem alongside the contract. The panel uses local rules and calls `POST /review_prepayment`.
  - On 18 synthetic variants, a keyword flag made 4 false positives and 4 false negatives. The full review pipeline made zero of either. On three public contracts the keyword flag made one false positive and the full pipeline made zero. For the five synthetic pairs that changed the binary risk label, the keyword flag got both sides right in zero pairs and the full pipeline in five. This compares complete flows. It does not isolate the effect of graph retrieval or measure reviewer decisions. [Reproduction and limits](docs/oab-prepayment-audit.md)

---

## Hackathon Disclosures

- **Prior-project reuse**: Mechanism taxonomy concepts and the `B75`/`B76`/`B78` rule specifications are distilled from our prior open research repository (`abstract-map-v2`), refactored here into a clean, single-file Neo4j Relate memory architecture with new storage, admission, isolation, and verification code.
- **AI usage disclosure**: AI coding assistants were used to assist with architecture review, scaffolding, test authoring, and documentation; all Relate `.rl` integration tests and numerical verifications were executed and verified locally.

## License
MIT
