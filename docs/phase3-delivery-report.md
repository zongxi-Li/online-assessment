# 第三阶段交付报告：规范化候选题生成与自动校验

## 1. 第三阶段完成结论

结论：`COMPLETED`。

本阶段已完成从 `CONFIRMED` 原子考点生成隔离候选选择题、硬规则校验、语义审核、最多两轮定向修复、校验结果保存、任务统计维护和管理端展示。候选题最高进入 `PENDING_REVIEW`，未写入正式题库、未创建试卷、未修改考试快照或判题算法。

## 2. 候选题生成架构

- 后端编排服务：`apps/api/app/services/candidate_generation_service.py`
- API 路由：`apps/api/app/api/question.py`
- Worker 入口：`apps/api/app/worker/celery_app.py`
- 管理端页面：`apps/admin/src/views/generation/Index.vue`
- API 封装：`apps/admin/src/api/index.js`

生成入口读取同任务下 `document_knowledge_points.status = CONFIRMED` 的考点。未指定考点时自动使用全部已确认考点；指定考点时拒绝 `AUTO_EXTRACTED`、`DISABLED` 和跨任务考点。

## 3. 生成模型与审核模型分工

- 生成角色：`QuestionCandidateModelGenerator`
  - 只输出严格 JSON。
  - 只生成 `single_choice` 或 `multiple_choice` 候选题。
  - 正确项绑定确认考点和来源快照。
- 审核角色：`QuestionSemanticReviewService`
  - 独立提示词版本：`question-reviewer-v1`。
  - 只输出结构化审核结果，不修改候选题。

模型调用复用 `app.ai.gateway.gateway`。测试环境使用确定性 mock，不调用真实收费模型；真实环境通过 Worker 调用共享 gateway。

## 4. 候选题数据结构

复用 `generated_question_candidates`，新增字段：

- `knowledge_point_ids`
- `source_evidence`
- `generation_prompt_version`
- `review_prompt_version`
- `model_metadata`
- `generated_at`
- `validated_at`

`generation_attempts` 语义：初次成功生成计 1，每次定向修复成功写回加 1，最大值 3。

## 5. 数据库变更

迁移文件：

- `apps/api/alembic/versions/0019_candidate_generation_validation.py`

验证结果：

- 当前库升级到 `0019 (head)` 成功。
- 当前库 `0019 -> 0018 -> 0019` 成功。
- 临时空库 `smartexam_phase3_empty` 从零 `upgrade head` 成功。
- 临时空库 `head -> 0018 -> head` 成功。
- 当前库关键表数量升级前后保持：`questions=0`、`generated_question_candidates=0`、`document_knowledge_points=0`、`exams=0`。

## 6. 硬规则校验器

实现位置：`apps/api/app/services/candidate_generation_service.py`

错误码：

- `QUESTION_TYPE_INVALID`
- `OPTION_COUNT_INVALID`
- `OPTION_RATIO_INVALID`
- `ANSWER_CONSISTENCY_INVALID`
- `OPTION_DUPLICATED`
- `KNOWLEDGE_POINT_BINDING_INVALID`
- `SOURCE_EVIDENCE_MISSING`
- `STEM_FORMAT_INVALID`
- `DISTRACTOR_TOO_SIMILAR`

硬校验不调用模型。

## 7. AI语义审核

实现位置：`QuestionSemanticReviewService`

错误码：

- `CORRECT_OPTION_UNGROUNDED`
- `DISTRACTOR_AMBIGUOUS`
- `DISTRACTOR_TOO_CHILDISH`
- `STEM_NOT_CONCISE`

审核上下文包含当前候选题绑定考点和同任务全部已确认考点，避免把资料中其他真实要求误作错误项。

## 8. 定向修复机制

实现位置：`QuestionCandidateRepairService`

- 错误项失败：只修复对应错误选项。
- 题干失败：只改写题干。
- 结构失败：重构选项结构并重新全量校验。
- 正确项无依据：不通过语言润色伪造事实。
- 最大修复两轮，超过后接口返回 409。

修复记录保存在 `validation_result.repairHistory`。

## 9. 状态流转

候选题：

- 通过：`DRAFT/FAILED -> VALIDATING -> PENDING_REVIEW`，`validation_status = PASSED`
- 失败：`DRAFT/FAILED -> VALIDATING -> FAILED`，`validation_status = FAILED`

任务：

- `COMPLETED/PENDING_REVIEW -> PROCESSING -> VALIDATING -> PENDING_REVIEW`
- 生成失败时进入 `FAILED`

第三阶段不会把任务置为最终 `COMPLETED`。

## 10. 统计字段维护

统一方法：

- `recalculate_generation_task_counts(db, task_id)`

统计字段：

- `total_candidate_count`
- `passed_candidate_count`
- `failed_candidate_count`

统计由后端聚合候选题表维护，前端不提交计数。

## 11. 后端接口

新增接口：

- `POST /api/question-generation-tasks/{taskId}/generate-candidates`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/validate`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/repair`

扩展接口：

- `GET /api/question-generation-tasks/{taskId}/candidates`
- `GET /api/question-generation-tasks/{taskId}/candidates/{candidateId}`

候选题返回新增：考点 ID、来源依据、模型元数据、提示词版本、生成/校验时间、完整校验结果。

## 12. 管理端变更

修改文件：

- `apps/admin/src/api/index.js`
- `apps/admin/src/views/generation/Index.vue`

在现有“AI出题任务”详情的“候选题”区域新增：

- 选择已确认考点。
- 选择 AB 二选一或 ABCD 四选二。
- 启动候选题生成。
- 展示选项、正确项、来源文本、校验分组、失败字段、失败原因、修复记录。
- 重新校验。
- 定向修复。
- 明确提示“当前题目仅为候选题，尚未进入正式题库。”

未新增第二套入口，未引入新 UI 框架。

## 13. 来源追溯

每个候选题保存：

- `knowledge_point_ids`
- `source_evidence`
- 考点生成时快照
- `documentId`
- `pageId`
- `regionId`
- `sourceText`

考点后续修改不会破坏候选题生成依据展示。

## 14. 隔离验证

新增测试验证：

- 第三阶段生成后正式题库 `/api/questions` 数量不变。
- 候选题仍保存于 `generated_question_candidates`。
- 不创建 `questions`、`question_versions`、`question_options`。
- 手工候选题创建接口不能直接设置 `PASSED` 或 `PENDING_REVIEW`。

## 15. 数据库迁移验证

命令和结果：

- `docker compose exec -T api alembic current`：`0019 (head)`
- `docker compose exec -T api alembic downgrade 0018`：通过
- `docker compose exec -T api alembic upgrade head`：通过
- 临时库 `DATABASE_URL=.../smartexam_phase3_empty alembic upgrade head`：通过
- 临时库 `downgrade 0018` 和再次 `upgrade head`：通过

第一次尝试用 PowerShell 执行带 `&&` 的组合命令失败，原因是当前 PowerShell 不支持该分隔符；随后改为单条命令顺序执行，迁移本身无失败。

## 16. 自动化测试

新增文件：

- `apps/api/tests/test_phase3_question_generation_validation.py`

覆盖：

- 只使用确认考点。
- 拒绝未确认和跨任务考点。
- 二选一生成。
- 四选二生成。
- 不安全组合降级二选一。
- 手工候选题不能绕过校验。
- 硬校验错误码。
- 语义审核结构化结果。
- 修复范围和最大次数。
- 不写入正式题库。

## 17. 全量回归结果

- 本地：`cd apps/api; pytest -q`：`97 passed`
- 容器：`docker compose exec -T api pytest -q`：`97 passed`
- 阶段组合：`pytest -q tests/test_phase1_ai_generation_tasks.py tests/test_phase2_document_knowledge.py tests/test_phase3_question_generation_validation.py`：`16 passed`
- 第三阶段：`pytest -q tests/test_phase3_question_generation_validation.py`：`8 passed`

## 18. 构建和Docker结果

- `cd apps/api; ruff check app tests alembic`：通过
- `docker compose exec -T api ruff check app tests alembic`：通过
- `cd apps/admin; npm run build`：通过，存在既有 Rollup 注释和 chunk size 警告
- `docker compose up -d --build api worker admin-web`：通过
- `Get-ChildItem -Path apps/mp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }`：通过
- `Invoke-RestMethod http://localhost:8000/api/system/health`：`status=healthy`
- `docker compose ps`：api、worker、admin-web、postgres、redis、minio 均运行，postgres/redis/minio healthy

## 19. Git提交记录

- `feat: 完成规范化候选题生成与自动校验`（最终提交哈希以 Git HEAD 为准）

## 20. 已知问题

本阶段未新增开放已知问题。

继承既有问题：

- `IQ-0001`
- `IQ-0002`
- `IQ-0003`

## 21. 连续两次修复仍失败的问题

无。

## 22. 第四阶段可以直接使用的入口

- `GET /api/question-generation-tasks/{taskId}/candidates`
- `GET /api/question-generation-tasks/{taskId}/candidates/{candidateId}`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/validate`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/repair`

第四阶段可在 `validation_status = PASSED` 且 `status = PENDING_REVIEW` 的候选题基础上实现人工审核和正式入库。

## 23. 本阶段明确没有实现的功能

- 未批准候选题入正式题库。
- 未创建正式题目、版本或选项记录。
- 未生成试卷。
- 未修改考试快照。
- 未修改判题算法。
- 未实现考点覆盖率统计。
- 未自动补充未覆盖考点。
- 未实现第四阶段人工批准入库。
