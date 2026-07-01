# 第三阶段规范化候选题生成与自动校验设计

## 候选题生成输入

第三阶段只读取 `document_knowledge_points.status = CONFIRMED` 的原子考点。生成服务会在创建候选题时保存输入快照，包含 `knowledge_point_id`、分类、检验对象、检验动作、标准、规范化考点、来源文本、来源定位、资料、页面和区域 ID。候选题后续展示和校验依赖该快照，不只依赖可变的考点 ID。

`AUTO_EXTRACTED`、`DISABLED`、跨任务或跨租户考点会被拒绝。

## 候选题结构

继续复用第一阶段的独立表 `generated_question_candidates`，不写入 `questions`、`question_versions` 或 `question_options`。本阶段补充以下扩展字段：

- `knowledge_point_ids`：生成时绑定的确认考点 ID 列表，JSON 文本。
- `source_evidence`：正确项和题目来源快照，JSON 文本。
- `generation_prompt_version`：生成提示词版本。
- `review_prompt_version`：审核提示词版本。
- `model_metadata`：生成、审核和修复调用元数据，JSON 文本。
- `generated_at`：候选题首次生成时间。
- `validated_at`：最近一次完整校验时间。

本阶段只生成两类兼容现有题型的选择题：

- AB 二选一：保存为 `single_choice`，2 个选项，1 个正确项和 1 个错误项。
- ABCD 四选二：保存为 `multiple_choice`，4 个选项，2 个正确项和 2 个错误项。

四选二只组合分类和检验对象相同或高度相邻的考点。无法安全组合时降级生成二选一，不强行补第二个正确项。

## 生成模型和审核模型职责

生成角色负责根据确认考点和来源快照输出严格 JSON 候选题，不输出 Markdown、解析、教学说明或正式题库记录。

审核角色使用独立提示词、独立结构和独立模型调用，只输出结构化审核结果，不直接修改候选题。审核范围包括正确项依据、错误项相似性、歧义和高诱错性、幼稚程度以及题干极简性。

服务复用 `app.ai.gateway.gateway`。测试环境和未配置真实模型时使用可注入的确定性 Fake/Mock 逻辑，不调用真实收费模型，不伪造正式题目。

## 硬规则校验链

硬校验由独立校验器组成，聚合为 `QuestionHardValidationService`：

- `QUESTION_TYPE_INVALID`
- `OPTION_COUNT_INVALID`
- `OPTION_RATIO_INVALID`
- `ANSWER_CONSISTENCY_INVALID`
- `OPTION_DUPLICATED`
- `KNOWLEDGE_POINT_BINDING_INVALID`
- `SOURCE_EVIDENCE_MISSING`
- `STEM_FORMAT_INVALID`
- `DISTRACTOR_TOO_SIMILAR`

硬校验不调用模型。失败项记录字段、错误码、原因和是否可修复。

## AI 语义审核链

语义审核由 `QuestionSemanticReviewService` 执行，输出结构化结果：

- `CORRECT_OPTION_UNGROUNDED`
- `DISTRACTOR_AMBIGUOUS`
- `DISTRACTOR_TOO_CHILDISH`
- `STEM_NOT_CONCISE`

审核模型不能修改题目，只能返回问题列表。模型响应无法解析或不符合 Schema 时记录错误，不标记为通过。

## 定向修复流程

`QuestionCandidateRepairService` 根据最近一次校验结果选择最小修复范围：

- 错误项相似、歧义、幼稚：只重写对应错误选项。
- 题干格式或极简失败：只改写题干。
- 正确项无依据：重新依据原考点生成正确项；不能安全修复则失败。
- 结构性失败：允许重构选项结构，并重新执行全部校验。

同一候选题最多自动修复两轮。`generation_attempts` 语义为：初次成功生成计 1，每次修复成功写回计数加 1，因此最大值为 3。超过最大修复次数后拒绝继续修复。

## 状态流转

候选题：

```text
DRAFT -> VALIDATING -> PENDING_REVIEW
DRAFT -> VALIDATING -> FAILED
FAILED -> VALIDATING -> PENDING_REVIEW
FAILED -> VALIDATING -> FAILED
```

通过全部校验后：

```text
status = PENDING_REVIEW
validation_status = PASSED
```

最终失败：

```text
status = FAILED
validation_status = FAILED
```

任务：

```text
COMPLETED -> PROCESSING -> VALIDATING -> PENDING_REVIEW
PROCESSING / VALIDATING -> FAILED
```

第三阶段结束后任务停在 `PENDING_REVIEW`，不进入 `COMPLETED`，因为候选题尚未进入第四阶段人工审核和正式入库。

## 统计字段维护方式

统一由后端 `recalculate_generation_task_counts(task_id)` 重新聚合 `generated_question_candidates`：

- `total_candidate_count`：未软删候选题数量。
- `passed_candidate_count`：`validation_status = PASSED` 数量。
- `failed_candidate_count`：`validation_status = FAILED` 数量。

统计更新与候选题状态变更处于同一事务，前端不得提交计数。

## 本阶段禁止实现的内容

- 不写入正式题库。
- 不创建 `questions`、`question_versions`、`question_options`。
- 不批准候选题入库。
- 不生成试卷、不修改考试快照、不修改判题算法。
- 不做考点覆盖率统计和自动补题。
- 不删除或限制原有判断题、四选一、人工录题和历史题目。
