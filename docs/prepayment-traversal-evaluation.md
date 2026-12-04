# 预付款两跳遍历与中英录屏验收

2026 年 12 月 5 日。当前分支从 `09fa543` 继续，原有测试断言保持原样。

- 离线及 DeepSeek Flash 无缓存评测均为 **15/15**、字段 **60/60**、换词 **5/5**、反事实 **5/5**。在线轮有 54 个字段带合法模型引文。
- 20 项 unittest 全部通过。覆盖已有契约、逐字段模型优先、无效引文兜底、括号别名、中英多段材料和 Relate 路径。
- 中英录屏样本均为 adapted-template / synthetic。中文样本命中担保条件，英文样本命中第三方代收。CLI 同时展示 B46/B17b 易混问题、B17b/B38 有向触发核查，以及 B38 → B78 的第二跳。展示的触发条件待人核查。
- 第二个本地 Relate 文件导入 103 个机制、36 条带触发条件的边。356 条无明确 trigger 的关系留在原数据。重新打开该文件可沿 B78 查到 B37a、B46、B56。两次加载使用相同引擎。
- `liability.py` 仍由通用 `/search` 调用，处理付款与退款义务分离。预付款核查的四字段、正反例和录屏路径在 `prepayment.py`。本轮移除了旧函数名 `flash_client`，调用方统一使用 `deepseek_client`。

英文 CLI 与模型配置均已验证。线上实际使用 DeepSeek Flash，DeepSeek Chat 通过配置级测试。合成样本用于验证行为，真实合同上的稳定性及图检索带来的增量仍待量化。

## 命令与完整输出

`$ProjectEnv` 指向已有的本地 DeepSeek 配置。以下各命令退出码均为 `0`。

### 单元测试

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

----------------------------------------------------------------------
Ran 20 tests in 4.183s

OK
```

### 离线评测

```powershell
python -X utf8 -B eval_contract_review.py --out .cache/traversal-offline.json
```

```text
{"source": "synthetic", "mode": "offline", "rows": 15, "families": 5, "passed": 15, "facts_correct": 60, "facts_total": 60, "model_evidence_fields": 0, "paraphrase_pairs_passed": 5, "counterfactual_pairs_passed": 5}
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
```

### DeepSeek 无缓存评测

```powershell
python -X utf8 -B eval_contract_review.py --no-cache --env-file "$ProjectEnv" --out .cache/traversal-live.json
```

```text
{"source": "synthetic", "mode": "deepseek-flash", "rows": 15, "families": 5, "passed": 15, "facts_correct": 60, "facts_total": 60, "model_evidence_fields": 54, "paraphrase_pairs_passed": 5, "counterfactual_pairs_passed": 5}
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
```

### 中文录屏

```powershell
python -X utf8 -B review_contract.py data/demo_prepayment_zh.txt
```

```text
预付款核查 · 离线规则
收款  瑞达公司
      原文 | 预付款汇入丙方
交付  光桥公司
      原文 | 交付由乙方负责
退款  光桥公司
      原文 | 乙方须返还该笔预付款
兜底  华通银行已出具覆盖该笔预付款的返还保函
      原文 | 华通银行已出具覆盖该笔预付款的返还保函

核查结论  有明确指向该笔款项的兜底
Relate  backstopped -[REVIEWS_PREPAYMENT / mitigates_split]-> B37a
同类示例（合成）  供应商负责交付与退款，银行出具涵盖该笔预付款的返还保函。
反例（合成）  集团收取该笔预付款，合同把退款义务单独分给项目公司。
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
旧案 (synthetic://project-decisions/pd-lease)  A rental parent swept customer deposits into its own cash pool. Its operating subsidiary alone owed refunds. Once that subsidiary failed, tenants could not recover the remaining rent. We required a parent refund guarantee on later deals.
待核对  核对保函原件、受益人、覆盖额、索赔触发条件和有效期。
```

### 英文录屏

```powershell
python -X utf8 -B review_contract.py data/demo_prepayment_en.txt --lang en
```

```text
Prepayment review · Offline rules
Payee  Harbour Settlement Ltd
      Quote | The Buyer shall pay the advance payment to the Payment Agent, which collects on behalf of the Seller.
Delivery  Ridgeway Equipment Ltd
      Quote | The Seller shall deliver the equipment to the Buyer's designated site.
Refund  Ridgeway Equipment Ltd
      Quote | The Seller shall refund the advance payment for undelivered goods.
Backstop  No advance payment guarantee is provided under this agreement.
      Quote | No advance payment guarantee is provided under this agreement.

Assessment  Collection through an agent
Relate  agency -[REVIEWS_PREPAYMENT / collection_boundary]-> B37a
Synthetic case  A platform collects on behalf of the supplier, which still owes delivery and any refund.
Synthetic contrast  The supplier receives payment and must refund the undelivered portion.
Synthetic contrast  A group collects the advance while its project company alone owes a refund.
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
Check  Verify the collection authorization and who must refund the advance.
```

### 导出第二机制包

```powershell
python -X utf8 -B export_analogy_pack.py "$SandboxData" analogy_pack.rl
```

```text
analogy_pack.rl: 103 mechanisms, 36 directed conditions
Skipped transitions without a stated trigger: 356
```
