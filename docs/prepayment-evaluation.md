# 预付款收回核查验收

2026 年 12 月 5 日，Python 3.11、Relate 1.5.0。测试从 5 组 `synthetic` 场景构造原版、等义换词和单条件反事实，共 15 份文本。五组分别覆盖同一主体收款并退款、第三方代收、责任外移、有担保兜底、材料不足。

- 离线与 DeepSeek Flash 无缓存路径各 **15/15**。两条路径各核对 **60/60** 个事实或应留空的字段，换词 **5/5**，反事实 **5/5**。
- 每条通过记录都同时满足分类、四字段、引文可回指、Relate 正反例边和追问检查。在线终轮有 **50/60** 个字段带有效的模型证据，显式条款规则与模型结果共同进入证据归并。
- 单测 **17/17**，包含真实 Relate 文件、Lean 编检、冲突条款、否定、别名与模型证据约束。录屏 CLI 实跑正常。
- 迭代中，模型曾将 13 个明确无担保条款省略，修正提示后又在一次无缓存运行中漏掉一整条材料。最终实现从原文解析显式条款，允许模型补充自由表述，并在冲突时保留追问。以下记录来自最终无缓存运行。

## 录屏

`python -X utf8 -B review_contract.py data/demo_prepayment.txt`

输入合同 → 抽取四事实并保留原文 → Relate 查询 B37a 命中边和反例 → 核查结论与缺项追问。

## 当前边界

现有合成材料是短篇片段，未覆盖扫描件、跨附件冲突、主体变更、跨币种或多份保函的实际履行。引文校验确认文本可回指，复杂语义及保函的实际可执行性仍需人工核对。样本用于闭环验收。真实评审的收益和相对固定清单或平面检索的增量有待独立验证。

2026-12-05 起另有 3 份真实公开合同材料（甘肃 30% 预付款/3% 尾款/不收取履约保证金、福建 80% 预付款保证金 + 独立履约保证金、湖南 80% 预付款对应预付款保函）。材料来源、页级证据、两个混淆陷阱与已知边界见 [真实公开合同材料](real-materials.md)；对应评测脚本为 `eval_real_cases.py`，离线与 DeepSeek Flash 均 3/3、27/27 检查项通过。

## 命令和完整输出

先按 README 安装依赖。`$ProjectEnv` 指向现有的 DeepSeek 配置文件。下列命令退出码均为 `0`。

### 全量单元测试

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
test_another_pack_is_data_and_does_not_overwrite_this_store (test_project_pack.ProjectDecisionPackTests.test_another_pack_is_data_and_does_not_overwrite_this_store) ... ok
test_conditions_control_direction_and_which_old_cases_are_recalled (test_project_pack.ProjectDecisionPackTests.test_conditions_control_direction_and_which_old_cases_are_recalled) ... ok
test_numeric_verification_is_selected_from_the_package (test_project_pack.ProjectDecisionPackTests.test_numeric_verification_is_selected_from_the_package) ... ok
test_package_scope_and_route_beyond_refunds (test_project_pack.ProjectDecisionPackTests.test_package_scope_and_route_beyond_refunds) ... ok

----------------------------------------------------------------------
Ran 17 tests in 3.452s

OK
```

### 离线评测

```powershell
python -X utf8 -B eval_contract_review.py --out .cache/prepayment-offline.json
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

### DeepSeek Flash 无缓存评测

```powershell
python -X utf8 -B eval_contract_review.py --no-cache --env-file "$ProjectEnv" --out .cache/prepayment-flash-cold.json
```

```text
{"source": "synthetic", "mode": "deepseek-flash", "rows": 15, "families": 5, "passed": 15, "facts_correct": 60, "facts_total": 60, "model_evidence_fields": 50, "paraphrase_pairs_passed": 5, "counterfactual_pairs_passed": 5}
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

### 录屏入口

```powershell
python -X utf8 -B review_contract.py data/demo_prepayment.txt
```

```text
预付款核查 · 离线规则
收款  瑞达公司
      原文｜收款账户户名：瑞达公司
交付  光桥公司
      原文｜交付主体：光桥公司
退款  光桥公司
      原文｜退款义务方：光桥公司
兜底  华通银行已出具覆盖该笔预付款的返还保函
      原文｜预付款担保：华通银行已出具覆盖该笔预付款的返还保函

核查结论  有明确指向该笔款项的兜底
Relate 路径  backstopped -[REVIEWS_PREPAYMENT / mitigates_split]-> B37a
同类示例（合成）  供应商负责交付与退款，银行出具涵盖该笔预付款的返还保函。
反例（合成）  集团收取该笔预付款，合同把退款义务单独分给项目公司。
旧案（synthetic://project-decisions/pd-lease）  A rental parent swept customer deposits into its own cash pool. Its operating subsidiary alone owed refunds. Once that subsidiary failed, tenants could not recover the remaining rent. We required a parent refund guarantee on later deals.
待核对  核对保函原件、受益人、覆盖额、索赔触发条件和有效期。
```
