# 第四阶段考点覆盖、审核、入库与验收设计

## 1. 考点覆盖计算方式

覆盖矩阵以 `document_knowledge_points.status = CONFIRMED` 作为分母。覆盖状态动态查询 `generated_question_candidates` 与正式来源表，避免把派生状态重复写入数据库。

单个考点状态按优先级计算：

1. `PUBLISHED`：存在已发布候选题，且正式来源表包含该考点。
2. `APPROVED`：存在 `status = APPROVED`、`validation_status = PASSED` 且内容哈希有效的候选题。
3. `PENDING_REVIEW`：存在 `status = PENDING_REVIEW`、`validation_status = PASSED`、正确选项绑定该考点且无阻塞重复的候选题。
4. `VALIDATION_FAILED`：存在候选题但全部校验失败或内容校验失效。
5. `CANDIDATE_GENERATED`：存在候选题但尚未完成校验。
6. `UNCOVERED`：不存在可计入覆盖的候选题。

覆盖率分四层：

- 已生成覆盖率：有关联候选题的确认考点数 / 确认考点总数。
- 自动校验覆盖率：有当前内容校验通过候选题的确认考点数 / 确认考点总数。
- 人工审核覆盖率：有已批准候选题的确认考点数 / 确认考点总数。
- 正式入库覆盖率：有正式题目来源记录的确认考点数 / 确认考点总数。

同一考点多题只计一次；被驳回、失败、阻塞重复或内容哈希失效的候选题不计入高层覆盖。

## 2. 审核状态机

候选题复用并扩展现有状态：

```text
DRAFT
VALIDATING
PENDING_REVIEW
APPROVED
REJECTED
FAILED
PUBLISHED
```

允许流转：

```text
PENDING_REVIEW -> APPROVED
PENDING_REVIEW -> REJECTED
PENDING_REVIEW -> VALIDATING
APPROVED -> PUBLISHED
REJECTED -> DRAFT（通过重新生成创建新候选题，旧题保留）
```

禁止流转：

- `FAILED -> APPROVED`
- `VALIDATING -> APPROVED`
- `validation_status != PASSED -> APPROVED`
- `REJECTED -> PUBLISHED`
- `PUBLISHED -> EDIT/REJECT`

## 3. 编辑后重新校验规则

新增内容版本字段：

- `content_version`
- `content_hash`
- `validated_content_hash`
- `reviewed_content_hash`

内容哈希由题型、题干、规范化选项、正确答案、绑定考点和来源依据计算。编辑题干、选项、答案或考点绑定会：

1. `content_version + 1`；
2. 重新计算 `content_hash`；
3. 清空 `validated_content_hash` 与 `reviewed_content_hash`；
4. 将 `validation_status` 置为 `PENDING`；
5. 将状态置为 `DRAFT`；
6. 写入审计日志和校验结果中的编辑历史。

只有 `content_hash == validated_content_hash` 才能批准；只有 `content_hash == validated_content_hash == reviewed_content_hash` 才能正式入库。

## 4. 驳回和重新生成规则

驳回必须保存：

- `rejected_by`
- `rejected_at`
- `rejection_code`
- `rejection_reason`

驳回不物理删除候选题。重新生成基于旧候选题绑定的考点调用第三阶段生成服务，旧候选题保留，新候选题保存：

- `parent_candidate_id`
- `regeneration_reason`

重新生成结果重新走完整校验、修复和重复检测。

## 5. 正式入库字段映射

候选题发布到：

```text
generated_question_candidates
-> questions
-> question_versions
-> question_options
-> question_document_ai_sources
```

正式题目字段：

- `questions.source = DOCUMENT_AI`
- `questions.question_type = candidate.question_type`
- `questions.status = draft`，继续遵守现有题库审核发布流程。
- `questions.source_task_id = generation_task_id`
- `questions.source_quote` 使用第一条来源文本快照。
- `questions.knowledge_point_ids` 保存候选题绑定考点 ID。
- `questions.is_ai_generated = true`

题目版本写入题干、选项、答案、解析、来源和提示词版本。选项同时写入 `question_versions.options` 与 `question_options`。

## 6. 事务和幂等方案

发布服务在同一事务中：

1. 锁定候选题；
2. 验证状态、校验状态和内容哈希；
3. 执行阻塞级重复检查；
4. 创建正式题目；
5. 创建题目版本；
6. 创建正式选项；
7. 创建来源追溯记录；
8. 更新候选题发布映射；
9. 更新任务统计；
10. 写入审计日志。

`generated_question_candidates.published_question_id` 建唯一索引，`question_document_ai_sources.candidate_id` 建唯一索引，保证同一候选题最多发布一次。重复调用发布接口若已发布则返回既有映射，不创建第二道题。

## 7. 批量操作方案

批量批准、批量驳回和批量发布均逐题执行并返回逐题结果：

```json
{
  "successCount": 8,
  "failedCount": 2,
  "items": [
    {"candidateId": "...", "success": false, "reason": "存在阻塞级重复题"}
  ]
}
```

批量发布默认逐题事务，单题失败不影响其他候选题安全发布。

## 8. 权限和审计

继续复用 `require_permission`、`require_admin_role`、`ensure_workshop_access`。新增接口按动作区分：

- 查看覆盖：`question.generate`
- 补题：`question.generate`
- 审核候选题：`question.review`
- 编辑候选题：`question.edit`
- 发布正式题目：`question.publish`
- 批量操作：对应单项权限

所有状态变更和查询覆盖、来源追溯均写入 `audit_logs`，不保存 API Key 或模型认证信息。

## 9. 任务最终状态语义

任务继续复用 `status` 与 `stage` 表达最终语义：

- `REVIEWING`：存在待人工处理候选题。
- `READY_TO_PUBLISH`：无待审核候选题，存在可发布批准题。
- `PUBLISHING`：正在入库。
- `COMPLETED`：确认考点正式入库覆盖率 100%，无待审核、无失败未处理候选题。
- `PARTIALLY_COMPLETED`：部分入库，仍有未覆盖或被驳回未补题考点。

统计由服务端聚合，前端只展示。

## 10. 演示和验收方案

演示按真实链路执行：上传资料、解析、提取并确认考点、生成候选题、查看覆盖、补题、编辑、重新校验、批准、驳回、重新生成、正式入库、进入题库、组卷、考试和判分。

验收数据不硬编码到业务代码。自动化测试使用 Mock Provider；人工演示环境显示当前 AI 模式，真实模型不可用时展示真实错误。
