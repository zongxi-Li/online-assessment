# 第一阶段现有系统审计

更新时间：2026-07-01

## 当前架构

- 后端：`apps/api`，FastAPI + SQLAlchemy 2.x + Alembic + Pydantic，Python 3.11+。
- 管理端：`apps/admin`，Vue 3 + Vite + Element Plus + Pinia。
- 小程序：`apps/mp`，微信原生小程序。
- 数据库与基础设施：PostgreSQL 16、Redis 7、MinIO、Celery，Docker Compose 编排。
- 迁移工具：Alembic，迁移目录为 `apps/api/alembic/versions`，当前容器库版本为 `0016 (head)`。
- 测试框架：后端 pytest/pytest-asyncio，前端只有 `npm run build`，无 `test` 脚本；小程序通过 `node --check` 做 JS 语法检查。

## 主要目录

- 后端模型：`apps/api/app/models`
- 后端路由：`apps/api/app/api`
- 后端服务：`apps/api/app/services`
- 后端 Schema：`apps/api/app/schemas`
- 数据库迁移：`apps/api/alembic/versions`
- 后端测试：`apps/api/tests`
- 管理端路由和页面：`apps/admin/src/router`、`apps/admin/src/views`
- 管理端请求封装：`apps/admin/src/api`
- 小程序考试端：`apps/mp/pages/exam`

## 当前题目数据模型

- 正式题目主表：`questions`，模型为 `app.models.question.Question`。
- 题目版本表：`question_versions`，保存版本化题干、选项 JSON、答案、解析和来源快照。
- 规范化选项表：`question_options`，保存题目版本选项；部分旧流程仍回退读取 `question_versions.options`。
- 填空可接受答案表：`question_accepted_answers`。
- 当前 `questions.source` 已存在，历史语义为 `manual/ai`；本阶段将复用此字段，不新增重复来源字段。
- 图片题来源字段已存在：`source_image_asset_id`、`source_image_object_key`、`source_context_image_object_key` 等。

## 题型表示方式

- 单选：`question_type=single_choice`，答案 JSON 形如 `{"selected_keys":["A"]}`。
- 多选：`question_type=multiple_choice`，答案 JSON 形如 `{"selected_keys":["A","B"]}`。
- 判断：`question_type=true_false`，答案 JSON 形如 `{"value":true}`。
- 现有系统还保留填空、排序、情境选择和图片单选链路。本阶段不删除、不禁用任何既有题型。

## 当前题目业务流程

- 人工录题：`POST /api/questions` 创建 `questions` 和初始 `question_versions`，默认 `status=draft`。
- 编辑题目：`PATCH /api/questions/{id}` 增加 `current_version` 并写入新 `question_versions`。
- 删除题目：`DELETE /api/questions/{id}` 采用软删除，已发布或已被试卷/成绩引用时拒绝删除。
- 审核发布：`submit-review`、`approve`、`publish` 通过状态字段进入正式题库。
- 旧 AI 文本出题：`/api/ai/questions/generate-from-documents` 会直接生成草稿试卷和草稿题目，属于 `LEGACY_AI` 语义。
- 旧图片题：`/api/admin/image-questions/generate` 生成草稿图片题，审核后发布到正式题库。

## 题目进入题库的条件

- 当前正式题库读取 `questions` 表中 `deleted_at is null` 的记录，并按租户、车间、状态、题型等条件过滤。
- 试卷版本创建时通过用户传入的 `question_id` 从 `questions` 读取正式题目，并写入 `paper_questions` 快照。
- 图片题或旧资料 AI 题在当前实现中也是写入 `questions` 后成为草稿题，不存在独立候选题隔离表。

## 组卷、考试与判题流程

- 试卷版本：`POST /api/paper-versions` 根据正式 `questions` 和当前 `question_versions` 写入 `paper_questions.question_snapshot`。
- 考试下发：`POST /api/exam-tasks` 读取 `paper_questions` 快照，生成 `exams.exam_snapshot`。
- 考试加载：`/api/worker/exams/{id}/start` 读取 `exam_snapshot`，未交卷时移除答案、解析和可接受答案。
- 自动判分：`grade_snapshot_attempt()` 基于考试快照调用 `grade_objective()`，不会回读候选题。
- 客观题判分支持单选、多选、判断、填空和排序；本阶段不修改判分算法。

## 统一响应、异常、权限和审计

- 统一响应：`app.schemas.common.success()`，返回 `{code,message,data}`。
- 异常：路由中使用 FastAPI `HTTPException`。
- 认证：`app.core.deps.get_current_user` 使用 JWT Bearer。
- 权限：`require_roles`、`require_permission`、`ensure_workshop_access`、`apply_workshop_scope`。
- 审计：`app.services.audit_service.add_audit_log` 写入 `audit_logs`。

## 已存在的相似概念

- 草稿题：`questions.status=draft`。
- 题目来源：`questions.source`，但旧值为小写 `manual/ai`。
- 审核状态：`questions.status`、`paper_versions.status`。
- AI 生成记录：`question_generation_tasks`、`ai_tasks`。
- 批处理任务：`parse_jobs`、`question_generation_tasks`、`ai_tasks`。
- JSON 扩展字段：大量使用 `Text` 存 JSON，例如 `config`、`knowledge_point_ids`、`tags`。

## 本阶段兼容方案

- 复用 `questions.source` 作为题目来源字段，迁移历史值：
  - `manual`、空值、未知旧值按 `MANUAL` 处理；
  - `ai` 按 `LEGACY_AI` 处理；
  - 后续文档规范化出题使用 `DOCUMENT_AI`。
- 复用并扩展 `question_generation_tasks`，新增阶段一需要的状态、计数和元数据字段，不新增第二套任务模型。
- 选择方案 A：新增独立候选题表 `generated_question_candidates`。理由是隔离最可靠，对题库、组卷、考试、判分和成绩统计零侵入，不需要给所有正式题目查询追加新过滤条件。

## 本阶段准备修改的文件

- `apps/api/app/models/question.py`
- `apps/api/app/models/__init__.py`
- `apps/api/app/schemas/business.py`
- `apps/api/app/api/question.py`
- `apps/api/app/services/question_service.py`
- `apps/api/alembic/versions/0017_document_ai_task_candidates.py`
- `apps/api/tests/test_question.py`
- `apps/api/tests/test_phase1_ai_generation_tasks.py`
- `apps/admin/src/api/index.js`
- `apps/admin/src/views/generation/Index.vue`
- 阶段交付文档和进度文档。

## 本阶段明确不修改的文件和逻辑

- 不修改 `grade_objective()` 判分算法。
- 不修改判断题、单选题、多选题的答案结构。
- 不修改考试快照结构和已发布试卷快照读取逻辑。
- 不删除旧的人工录题、题库列表、试卷版本、考试下发、成绩统计、小程序答题能力。
- 不实现 PDF 解析、OCR、考点提取、大模型调用、错误选项语义校验、覆盖率计算和自动修复。

## 数据兼容风险

- `questions.source` 从旧小写值迁移为大写规范值，前端和测试如果直接断言小写需要同步兼容。
- 旧 `question_generation_tasks.status` 使用 `queued/running/succeeded/failed/cancelled`，本阶段新增接口使用 `PENDING/PROCESSING/VALIDATING/PENDING_REVIEW/COMPLETED/FAILED`；迁移会保留历史任务并将状态映射到新集合。
- 新增候选题表不被正式业务读取，因此不会改变历史题目数量、历史答案或历史判题结果。
- 本地 Python 环境缺少 `fitz`，本地后端测试基线有 8 个图片提取测试失败；容器环境测试通过。

## 基线测试结果

| 类型 | 命令 | 结果 |
|---|---|---|
| Docker 状态 | `docker compose ps` | PASS：api、worker、admin-web、postgres、redis、minio 均运行 |
| 后端测试（本地） | `cd apps/api; pytest -q` | FAIL：73 passed，8 failed；失败原因为本地缺少 `fitz` |
| 后端测试（容器） | `docker compose exec -T api pytest -q` | PASS：81 passed |
| Ruff | `cd apps/api; ruff check app tests alembic` | PASS |
| 管理端构建 | `cd apps/admin; npm run build` | PASS；存在既有 chunk size 警告 |
| 小程序 JS 检查 | `Get-ChildItem -Path apps/mp -Recurse -Filter *.js \| ForEach-Object { node --check $_.FullName }` | PASS |
| Alembic 当前版本 | `docker compose exec -T api alembic current; alembic heads` | PASS：`0016 (head)` |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS：`status=healthy` |

## 回滚方式

- 数据库：如需回滚本阶段迁移，执行 `alembic downgrade 0016`，将删除候选题表和新增任务字段，并尝试把 `questions.source`、`question_generation_tasks.status` 恢复为旧语义。
- 代码：回退本阶段 Git 提交即可恢复路由、模型、前端页面和测试。
- 业务：候选题独立保存，不进入正式题库；回滚不会修改历史题目的答案、选项顺序、考试快照或成绩。
