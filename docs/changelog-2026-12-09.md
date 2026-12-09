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
