# Prepayment demo acceptance

Baseline `0959a30`, branch `real-materials`.

- Directed trigger checks are shown for transferred, backstopped and agency cases. Retained and insufficient cases keep the contrast cases and comparison questions.
- The English recording example is synthetic. It shows four quotes, the rental postmortem `pd-lease`, comparison cases, and a two-hop path to B78. A path presents questions about its conditions.
- Local HTTP returned 200 for the home page, demo input and review endpoint. Node accepted the browser script syntax.
- Full suite 27/27. Offline and uncached DeepSeek Flash each passed 18/18 synthetic variants, 72/72 fields, 6/6 paraphrase pairs and 6/6 total counterfactual pairs. The independent public-contract runner passed 3/3 contracts and 27/27 checks offline.
- The binary baseline below defines the positive label as payment and refund obligations split, with or without a backstop. It uses the presence of an advance-payment term and a refund or security term anywhere in the same input. This compares the full review pipeline to a keyword flag and does not isolate the contribution of the graph. Five of the six counterfactual pairs change that binary label. The public inputs cover three Chinese contracts. The English comparison group is synthetic, and reviewer benefit still needs independent testing.

## Commands and output

All commands below exited 0. `$ProjectEnv` refers to a local DeepSeek configuration file. Only synthetic contract text was used in the online evaluation.

### Unit tests

```powershell
python -X utf8 -B -m unittest discover -s tests -v
```

```text
test_b75_single_input_flip_cache_provenance_and_real_lean (test_milestone1.TestMilestone1Acceptance.test_b75_single_input_flip_cache_provenance_and_real_lean) ... ok
test_box_b_raw_text_auto_extraction_and_box_r_l_p_flow (test_milestone1.TestMilestone1Acceptance.test_box_b_raw_text_auto_extraction_and_box_r_l_p_flow) ... ok
test_cross_session_persistence_idempotent_duplicate_and_user_isolation (test_milestone1.TestMilestone1Acceptance.test_cross_session_persistence_idempotent_duplicate_and_user_isolation) ... ok
test_directional_confusable_and_triggered_evolves_and_out_of_graph (test_milestone1.TestMilestone1Acceptance.test_directional_confusable_and_triggered_evolves_and_out_of_graph) ... ok
test_missing_refund_role_asks_for_evidence_before_routing (test_milestone1.TestMilestone1Acceptance.test_missing_refund_role_asks_for_evidence_before_routing) ... ok
test_numeric_cache_does_not_block_a_later_audit (test_milestone1.TestMilestone1Acceptance.test_numeric_cache_does_not_block_a_later_audit) ... ok
test_example_review_and_evolution_gate (test_prepayment_demo_http.PrepaymentHTTPTests.test_example_review_and_evolution_gate) ... ok
test_backstop_status_is_read_from_the_quote_not_the_model_label (test_prepayment_review.PrepaymentReviewTests.test_backstop_status_is_read_from_the_quote_not_the_model_label) ... ok
test_conflicting_refund_clauses_prompt_for_evidence (test_prepayment_review.PrepaymentReviewTests.test_conflicting_refund_clauses_prompt_for_evidence) ... ok
test_contrast_drawn_from_graph_and_seeding_is_idempotent (test_prepayment_review.PrepaymentReviewTests.test_contrast_drawn_from_graph_and_seeding_is_idempotent) ... ok
test_deepseek_quotes_must_exist_and_cannot_reverse_negation (test_prepayment_review.PrepaymentReviewTests.test_deepseek_quotes_must_exist_and_cannot_reverse_negation) ... ok
test_explicit_clause_and_model_only_paraphrase_both_supply_evidence (test_prepayment_review.PrepaymentReviewTests.test_explicit_clause_and_model_only_paraphrase_both_supply_evidence) ... ok
test_named_party_and_its_contract_alias_are_the_same_entity (test_prepayment_review.PrepaymentReviewTests.test_named_party_and_its_contract_alias_are_the_same_entity) ... ok
test_planned_guarantee_is_not_decided_coverage (test_prepayment_review.PrepaymentReviewTests.test_planned_guarantee_is_not_decided_coverage) ... ok
test_bilingual_paragraphs_and_directed_paths (test_prepayment_traversal.PrepaymentTraversalTests.test_bilingual_paragraphs_and_directed_paths) ... ok
test_model_citation_wins_for_its_field_only (test_prepayment_traversal.PrepaymentTraversalTests.test_model_citation_wins_for_its_field_only) ... ok
test_official_client_accepts_both_configured_model_names (test_prepayment_traversal.PrepaymentTraversalTests.test_official_client_accepts_both_configured_model_names) ... ok
test_another_pack_is_data_and_does_not_overwrite_this_store (test_project_pack.ProjectDecisionPackTests.test_another_pack_is_data_and_does_not_overwrite_this_store) ... ok
test_conditions_control_direction_and_which_old_cases_are_recalled (test_project_pack.ProjectDecisionPackTests.test_conditions_control_direction_and_which_old_cases_are_recalled) ... ok
test_numeric_verification_is_selected_from_the_package (test_project_pack.ProjectDecisionPackTests.test_numeric_verification_is_selected_from_the_package) ... ok
test_package_scope_and_route_beyond_refunds (test_project_pack.ProjectDecisionPackTests.test_package_scope_and_route_beyond_refunds) ... ok
test_manifest_lists_public_cases_with_page_evidence (test_real_materials.RealMaterialTests.test_manifest_lists_public_cases_with_page_evidence) ... ok
test_normalization_maps_pdf_compatibility_radicals (test_real_materials.RealMaterialTests.test_normalization_maps_pdf_compatibility_radicals) ... ok
test_performance_bond_boilerplate_is_not_a_prepayment_backstop (test_real_materials.RealMaterialTests.test_performance_bond_boilerplate_is_not_a_prepayment_backstop) ... ok
test_prepayment_guarantee_backs_the_review_even_without_named_refund_obligor (test_real_materials.RealMaterialTests.test_prepayment_guarantee_backs_the_review_even_without_named_refund_obligor) ... ok
test_real_contracts_review_offline (test_real_materials.RealMaterialTests.test_real_contracts_review_offline) ... ok
test_supporting_judgments_cover_agency_and_transferred_families (test_real_materials.RealMaterialTests.test_supporting_judgments_cover_agency_and_transferred_families) ... ok

----------------------------------------------------------------------
Ran 27 tests in 3.931s

OK
```

### Synthetic offline

```powershell
python -X utf8 -B eval_contract_review.py
```

```text
{"source": "synthetic", "mode": "offline", "rows": 18, "families": 6, "passed": 18, "facts_correct": 72, "facts_total": 72, "model_evidence_fields": 0, "paraphrase_pairs_passed": 6, "counterfactual_pairs_passed": 6}
同一主体 base retained facts=4/4 quote=True graph=True questions=True PASS
同一主体 paraphrase retained facts=4/4 quote=True graph=True questions=True PASS
同一主体 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
第三方代收 base agency facts=4/4 quote=True graph=True questions=True PASS
第三方代收 paraphrase agency facts=4/4 quote=True graph=True questions=True PASS
第三方代收 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 base transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 paraphrase transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 counterfactual retained facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 base backstopped facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 paraphrase backstopped facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
材料不足 base insufficient facts=4/4 quote=True graph=True questions=True PASS
材料不足 paraphrase insufficient facts=4/4 quote=True graph=True questions=True PASS
材料不足 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
English split base transferred facts=4/4 quote=True graph=True questions=True PASS
English split paraphrase transferred facts=4/4 quote=True graph=True questions=True PASS
English split counterfactual retained facts=4/4 quote=True graph=True questions=True PASS
```

### Synthetic DeepSeek Flash

```powershell
python -X utf8 -B eval_contract_review.py --no-cache --env-file "$ProjectEnv"
```

```text
{"source": "synthetic", "mode": "deepseek-flash", "rows": 18, "families": 6, "passed": 18, "facts_correct": 72, "facts_total": 72, "model_evidence_fields": 70, "paraphrase_pairs_passed": 6, "counterfactual_pairs_passed": 6}
同一主体 base retained facts=4/4 quote=True graph=True questions=True PASS
同一主体 paraphrase retained facts=4/4 quote=True graph=True questions=True PASS
同一主体 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
第三方代收 base agency facts=4/4 quote=True graph=True questions=True PASS
第三方代收 paraphrase agency facts=4/4 quote=True graph=True questions=True PASS
第三方代收 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 base transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 paraphrase transferred facts=4/4 quote=True graph=True questions=True PASS
责任外移 counterfactual retained facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 base backstopped facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 paraphrase backstopped facts=4/4 quote=True graph=True questions=True PASS
有担保兜底 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
材料不足 base insufficient facts=4/4 quote=True graph=True questions=True PASS
材料不足 paraphrase insufficient facts=4/4 quote=True graph=True questions=True PASS
材料不足 counterfactual transferred facts=4/4 quote=True graph=True questions=True PASS
English split base transferred facts=4/4 quote=True graph=True questions=True PASS
English split paraphrase transferred facts=4/4 quote=True graph=True questions=True PASS
English split counterfactual retained facts=4/4 quote=True graph=True questions=True PASS
```

### Public contracts

```powershell
python -X utf8 -B eval_real_cases.py
```

```text
{"source": "public-contracts", "mode": "offline", "rows": 3, "passed": 3, "checks_correct": 27, "checks_total": 27}
gansu-qyzc-2025-0438-02 insufficient checks=9/9 PASS
fujian-350001-fjxfzb-gk-2026017 backstopped checks=9/9 PASS
hunan-cscg-gk-202211210063-1 backstopped checks=9/9 PASS
```

### Flat keyword comparison

```powershell
python -X utf8 -B eval_flat_baseline.py
```

```text
{
  "synthetic": {
    "n": 18,
    "flat": {
      "false_positives": 4,
      "false_negatives": 4
    },
    "relate": {
      "false_positives": 0,
      "false_negatives": 0
    }
  },
  "public_contracts": {
    "n": 3,
    "flat": {
      "false_positives": 1,
      "false_negatives": 0
    },
    "relate": {
      "false_positives": 0,
      "false_negatives": 0
    }
  },
  "binary_counterfactuals": {
    "n": 5,
    "flat": 0,
    "relate": 5
  }
}
```

### English CLI

```powershell
python -X utf8 -B review_contract.py data/demo_prepayment_en_split.txt
```

```text
Prepayment review · Offline rules
Payee  Ridgeway Holdings Ltd
      Quote | Payment recipient: Ridgeway Holdings Ltd
Delivery  Ridgeway Equipment Ltd
      Quote | The Seller shall deliver and install the equipment at the designated site.
Refund  Ridgeway Equipment Ltd
      Quote | The Seller shall refund the advance payment for undelivered equipment after termination.
Backstop  No advance payment guarantee
      Quote | No advance payment guarantee is provided under this agreement.

Assessment  Payment and refund obligations are split
Relate  transferred -[REVIEWS_PREPAYMENT / supports_split]-> B37a
Past case (synthetic://project-decisions/pd-lease)  A rental parent swept customer deposits into its own cash pool. Its operating subsidiary alone owed refunds. Once that subsidiary failed, tenants could not recover the remaining rent. We required a parent refund guarantee on later deals.
Synthetic case  A group collects the advance while its project company alone owes a refund.
Synthetic contrast  A platform collects on behalf of the supplier, which still owes delivery and any refund.
Synthetic contrast  The supplier owes delivery and refunds, and a bank guarantee covers the advance.
Synthetic contrast  The supplier receives payment and must refund the undelivered portion.
Relate  B37a -> CONFUSABLE_WITH -> B17b
  Does the evidence concern payment and liability, or who actually controls the operation?
Relate  B37a -> CONFUSABLE_WITH -> B46
  Did responsibility move, or did a backstop induce a new increase in risk taking?
Relate  B37a -> EVOLVES_TO -> B17b
  Verify trigger: The named refund obligor has no operational authority and a separate entity controls execution or funds.
  Evidence: Check signing powers, ownership of the payout account and who directs performance.
Relate  B37a -> EVOLVES_TO -> B38
  Verify trigger: Current customer receipts are used to settle earlier outstanding obligations and repayment requires continued new receipts.
  Evidence: Trace incoming receipt batches to the vintage of the obligations paid.
Relate  B37a -> EVOLVES_TO -> B38 -> EVOLVES_TO -> B78
  Follow-on trigger: A missed funding cycle triggers an irreversible shutdown and no independent funding or replacement capacity is available.
  Evidence: Find the minimum liquidity threshold, deadline and restart capability.
Check  Check direct recourse against the payee and the refund obligor's ability to pay.
```
