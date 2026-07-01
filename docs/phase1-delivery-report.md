# 第一阶段交付报告：现有功能冻结与兼容改造

更新时间：2026-07-01

## 1. 第一阶段完成结论

第一阶段已完成，结论为 `COMPLETED`。

本阶段完成了现有题库、组卷、考试和判分链路保护；新增了规范化题目来源、AI 文档出题任务基础字段、独立候选题隔离表、任务与候选题查询接口，以及管理端“AI 出题任务”最小页面。没有实现 PDF 解析、OCR、考点提取、大模型调用、题目自动生成、候选题批准入库或自动修复。

## 2. 实际技术栈

- 后端：FastAPI、SQLAlchemy、Alembic、Pydantic、pytest。
- 数据库：PostgreSQL 16，测试环境支持 SQLite create_all。
- 异步与基础设施：Celery、Redis、MinIO、Docker Compose。
- 管理端：Vue 3、Vite、Element Plus、Pinia。
- 小程序：微信原生小程序。

## 3. 原有功能回归结果

容器内全量后端测试通过：`docker compose exec -T api pytest -q`，结果 `86 passed`。

覆盖范围包含人工录题、题库查询、审核发布、试卷版本、考试下发、考试加载、判断题/单选/多选/填空/排序等客观题判分、成绩统计、图片题旧链路、资料出题旧链路和权限回归。

本地环境在安装项目依赖前失败于 `fitz` 缺失；执行 `cd apps/api; pip install -e ".[dev]"` 后本地 `pytest -q` 也通过，结果 `86 passed`。

## 4. 新增数据表和字段

迁移文件：`apps/api/alembic/versions/0017_document_ai_task_candidates.py`

复用并规范化字段：

- `questions.source`
  - 新规范值：`MANUAL`、`LEGACY_AI`、`DOCUMENT_AI`
  - 旧 `manual` 映射为 `MANUAL`
  - 旧 `ai`、`ai_image` 映射为 `LEGACY_AI`

扩展 `question_generation_tasks`：

- `total_candidate_count`
- `passed_candidate_count`
- `failed_candidate_count`
- `metadata`
- 新增索引：`status`、`created_by`

新增表 `generated_question_candidates`：

- `id`
- `tenant_id`
- `generation_task_id`
- `source_document_id`
- `question_type`
- `stem`
- `options`
- `correct_answers`
- `status`
- `validation_status`
- `validation_result`
- `generation_attempts`
- `created_at`
- `updated_at`
- `created_by`
- `updated_by`
- `deleted_at`

## 5. 数据库迁移验证

执行过以下真实验证：

- 当前库升级：`cd apps/api; alembic upgrade head; alembic current`，结果 `0017 (head)`。
- 本次迁移回滚再升级：`alembic downgrade 0016; alembic upgrade head; alembic current`，结果 `0017 (head)`。
- 空库迁移：临时库 `smartexam_phase1_empty` 从 `0001` 到 `0017 (head)` 成功。
- 历史兼容临时库：`0016` 插入 3 道旧题后升级到 `0017`，题目数量仍为 3，答案字符串不变，来源从 `ai/ai_image/manual` 映射为 `LEGACY_AI/LEGACY_AI/MANUAL`。

## 6. 新增接口

- `POST /api/question-generation-tasks`
  - 创建空任务，默认 `PENDING`，不调用模型。
- `GET /api/question-generation-tasks`
  - 按现有分页结构返回任务列表。
- `GET /api/question-generation-tasks/{taskId}`
  - 查询任务详情。
- `GET /api/question-generation-tasks/{taskId}/candidates`
  - 查询任务下候选题。
- `GET /api/question-generation-tasks/{taskId}/candidates/{candidateId}`
  - 查询候选题详情。
- `POST /api/question-generation-tasks/{taskId}/candidates`
  - 开发验证接口，用于创建隔离候选题；不会写入正式题库。

旧 `POST /api/question-generation-tasks/{taskId}/retry` 保留路由但返回 `501`，明确第一阶段不实现重新生成。

## 7. 新增前端页面

修改页面：`apps/admin/src/views/generation/Index.vue`

- 默认标签页：`AI 出题任务`
  - 查看任务列表；
  - 查看状态、创建时间、创建人、候选题总数、通过数量、失败数量；
  - 创建空任务；
  - 查看任务详情；
  - 查看候选题列表；
  - 明确提示“任务已创建，尚未开始资料解析和题目生成。”
- 保留标签页：`旧版生成`
  - 原有资料出题生成草稿试卷能力保留，未删除。

请求封装：`apps/admin/src/api/index.js`

## 8. 候选题隔离方案

采用方案 A：新增独立表 `generated_question_candidates`。

原因：

- 不需要修改正式题库查询条件；
- 不会被题库列表、试卷组题、考试加载、错题本或成绩统计读取；
- 只有后续阶段显式审核入库时才可能转为正式 `questions`；
- 对历史题目、试卷快照和判分结果零侵入。

自动化验证：

- 候选题创建后，`GET /api/questions?keyword=候选题隔离验证题干` 返回总数 0。
- 用候选题 ID 调用 `POST /api/paper-versions` 组卷返回 400，提示“部分题目不存在”。
- 考试只读取 `paper_questions`/`exam_snapshot`，候选题无法进入考试。

## 9. 测试命令和真实结果

| 类型 | 命令 | 结果 |
|---|---|---|
| 后端受影响测试 | `cd apps/api; pytest -q tests/test_question.py tests/test_phase1_ai_generation_tasks.py` | PASS：12 passed |
| 后端本地全量 | `cd apps/api; pytest -q` | PASS：86 passed |
| 后端容器全量 | `docker compose exec -T api pytest -q` | PASS：86 passed |
| Ruff 本地 | `cd apps/api; ruff check app tests alembic` | PASS |
| Ruff 容器 | `docker compose exec -T api ruff check app tests alembic` | PASS |
| 管理端构建 | `cd apps/admin; npm run build` | PASS；存在既有 chunk size 警告 |
| 小程序 JS 检查 | `Get-ChildItem -Path apps/mp -Recurse -Filter *.js \| ForEach-Object { node --check $_.FullName }` | PASS |
| Docker 构建启动 | `docker compose up -d --build api worker admin-web` | PASS |
| Docker 状态 | `docker compose ps` | PASS：api、worker、admin-web、postgres、redis、minio 运行 |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS：`status=healthy` |
| Alembic 当前版本 | `docker compose exec -T api alembic current; docker compose exec -T api alembic heads` | PASS：`0017 (head)` |

## 10. 未完成内容

按阶段要求明确未实现：

- PDF 解析；
- 图片识别；
- OCR；
- 考点提取；
- 大模型调用；
- AI 生成具体题目；
- 错误选项语义校验；
- 考点覆盖率计算；
- 自动修复题目；
- 候选题批准入库。

## 11. 已知问题

本阶段未新增开放已知问题。

继承既有问题：

- `IQ-0001`：旧学习/阅卷接口仍引用已清理旧表。
- `IQ-0002`：通道 B 尚未运行在独立 layout-worker。
- `IQ-0003`：任务取消、单页重试和 MinIO 孤儿对象巡检未完整实现。

## 12. 连续两次修复失败的问题

无。

本阶段出现过一次临时 SQL 命令行引号错误，重建临时库并改用标准输入执行后完成验证，不属于代码缺陷，也没有进入两次修复失败流程。

## 13. 下一阶段可以使用的基础能力

- 正式题目来源可区分 `MANUAL`、`LEGACY_AI`、`DOCUMENT_AI`。
- 文档 AI 出题任务可以创建、分页查询、详情查询。
- 任务具备候选题计数字段、状态字段和扩展元数据。
- 候选题可独立保存、查询，并与任务建立外键关联。
- 候选题默认不会进入正式题库、组卷或考试。
- 前端已有最小任务列表和详情入口。

## 14. 本阶段明确没有实现的第二阶段功能

- 没有资料解析流水线；
- 没有考点或文档规范化生成；
- 没有调用模型生成选择题；
- 没有正确选项与错误选项 1:1 规则；
- 没有候选题审核通过后入库；
- 没有候选题自动校验、自动修复或覆盖率计算。

## 15. Git 提交记录

本阶段提交：

- `feat(): 第一阶段AI出题兼容基础`
