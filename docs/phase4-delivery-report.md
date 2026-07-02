# 第四阶段交付报告：考点覆盖、审核、正式入库与验收演示

## 1. 完成结论

第四阶段已完成后端覆盖矩阵、重复检测、人工编辑、重新校验、批准、驳回、重新生成、单题和批量正式入库、来源追溯、管理端审核工作台和自动化回归。候选题仍与正式题库物理隔离，只有 `APPROVED` 且内容哈希一致的候选题可以事务化入库。

## 2. 核心实现

- 覆盖服务：`apps/api/app/services/candidate_review_publish_service.py`
- 重复检测服务：`QuestionDuplicateDetectionService`
- 审核服务：`CandidateReviewService`
- 发布服务：`CandidatePublishService`
- 统计服务：`CandidateStatisticsService`
- API 路由：`apps/api/app/api/question.py`
- 管理端：`apps/admin/src/views/generation/Index.vue`
- API 封装：`apps/admin/src/api/index.js`

## 3. 数据库变更

迁移文件：`apps/api/alembic/versions/0020_candidate_review_publish.py`

扩展 `generated_question_candidates`：

- `content_version`
- `content_hash`
- `validated_content_hash`
- `reviewed_content_hash`
- `reviewed_by`
- `reviewed_at`
- `review_comment`
- `rejected_by`
- `rejected_at`
- `rejection_code`
- `rejection_reason`
- `parent_candidate_id`
- `regeneration_reason`
- `published_question_id`
- `published_question_version_id`
- `published_by`
- `published_at`
- `duplicate_check_result`

新增表：`question_document_ai_sources`

用于保存正式题目到生成任务、候选题、考点、文档、页面、区域和来源文本的不可变追溯快照。

## 4. 后端接口

- `GET /api/question-generation-tasks/{taskId}/coverage`
- `GET /api/question-generation-tasks/{taskId}/coverage/knowledge-points`
- `POST /api/question-generation-tasks/{taskId}/coverage/generate-missing`
- `PATCH /api/question-generation-tasks/{taskId}/candidates/{candidateId}`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/approve`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/reject`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/regenerate`
- `POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/publish`
- `POST /api/question-generation-tasks/{taskId}/candidates/batch-approve`
- `POST /api/question-generation-tasks/{taskId}/candidates/batch-reject`
- `POST /api/question-generation-tasks/{taskId}/candidates/batch-publish`
- `GET /api/questions/{questionId}/document-ai-source`

## 5. 自动化测试

新增测试：`apps/api/tests/test_phase4_review_publish_coverage.py`

覆盖：

- 多级覆盖率；
- 未覆盖考点补题；
- 编辑后内容哈希变化和校验失效；
- 重新校验后批准；
- 驳回原因必填；
- 驳回后重新生成；
- 批量审核逐题返回；
- 重复检测阻塞批准；
- 单题正式入库；
- 幂等重复发布；
- 正式来源追溯；
- 正式题进入题库；
- 正式题用于组卷；
- 多选判分规则保持不变；
- 批量发布和正式入库覆盖率。

已执行结果：

- `cd apps/api; pytest -q tests/test_phase4_review_publish_coverage.py`：6 passed, 1 skipped（SQLite 并发写限制）
- PostgreSQL 临时库并发发布：`TEST_DATABASE_URL=postgresql+psycopg://... pytest -q tests/test_phase4_review_publish_coverage.py::test_phase4_concurrent_publish_is_idempotent`：1 passed
- `cd apps/api; pytest -q tests/test_phase1_ai_generation_tasks.py tests/test_phase2_document_knowledge.py tests/test_phase3_question_generation_validation.py tests/test_phase4_review_publish_coverage.py`：23 passed, 1 skipped
- `cd apps/api; pytest -q`：104 passed, 1 skipped（SQLite 并发写限制）
- `cd apps/api; ruff check app tests alembic`：All checks passed
- `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告

## 6. 已知问题

本阶段未新增代码级开放已知问题。继承既有：

- `IQ-0001`
- `IQ-0002`
- `IQ-0003`

真实人工资料演示需要在管理端按 `docs/phase4-demo-script.md` 执行并记录现场数据；自动化测试已经覆盖 Mock Provider 下的端到端业务闭环。
