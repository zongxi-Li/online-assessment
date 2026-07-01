# 第二阶段交付报告：文档解析与原子考点库

## 1. 完成结论

第二阶段已完成资料接入、文档解析、页面/区域保存、原子考点提取、来源追溯、人工修改、确认、禁用、删除、拆分和合并。未生成正式题目，未创建候选题，未修改判题算法、考试快照或成绩统计逻辑。

## 2. 文档解析最终架构

- 后端：FastAPI + SQLAlchemy + Alembic + PostgreSQL。
- 存储：复用 `apps/api/app/services/storage_service.py` 的 MinIO/测试内存存储。
- 新增模型：`apps/api/app/models/document_knowledge.py`。
- 新增服务：`apps/api/app/services/document_knowledge_service.py`。
- 新增路由：`apps/api/app/api/document_knowledge.py`，统一挂在 `/api/question-generation-tasks/{taskId}` 下。
- 管理端：在 `apps/admin/src/views/generation/Index.vue` 增量扩展。

## 3. 文件存储方案

上传文件不写入 PostgreSQL 二进制字段，保存到 MinIO key：

- 原始资料：`question-generation/{tenantId}/{taskId}/sources/{uuid}.{ext}`
- PDF 页面渲染：`question-generation/{tenantId}/{taskId}/documents/{documentId}/pages/{page}.png`
- PDF/DOCX 内嵌图片：`question-generation/{tenantId}/{taskId}/documents/{documentId}/...`

同时写入 `file_records`，purpose 为 `question_generation_source`。

## 4. PDF 双通道实现

- 通道 A `DIRECT`：PyMuPDF 提取文本块、文本坐标、内嵌图片、图片区域和页面元数据。
- 通道 B `RENDERED`：每页渲染 PNG，低文本密度或空文本页保存为 `RENDERED` 通道。
- 统一落库：`document_pages` 与 `document_regions`，对外页码统一 1 基。

## 5. DOCX 和图片实现

- DOCX：`python-docx` 解析段落、表格、内嵌图片；无稳定页码时使用 `DOCX_LOGICAL` 坐标和 locator metadata。
- 图片：支持 PNG、JPG/JPEG、WEBP；作为单页整图处理，`page_count=1`，区域为 `IMAGE_NORMALIZED`。本阶段不伪造 OCR 文本。

## 6. 数据库变更

迁移文件：

- `apps/api/alembic/versions/0018_document_parsing_knowledge_points.py`

新增表：

- `source_documents`
- `document_pages`
- `document_regions`
- `document_knowledge_points`

关键索引：

- `source_documents.generation_task_id`
- `source_documents.status`
- `document_pages.document_id`
- `document_regions.document_id`
- `document_regions.page_id`
- `document_knowledge_points.generation_task_id`
- `document_knowledge_points.document_id`
- `document_knowledge_points.page_id`
- `document_knowledge_points.status`

## 7. 后端接口

- `POST /api/question-generation-tasks/{taskId}/documents`
- `GET /api/question-generation-tasks/{taskId}/documents`
- `GET /api/question-generation-tasks/{taskId}/documents/{documentId}`
- `POST /api/question-generation-tasks/{taskId}/documents/{documentId}/parse`
- `GET /api/question-generation-tasks/{taskId}/documents/{documentId}/pages`
- `GET /api/question-generation-tasks/{taskId}/documents/{documentId}/pages/{pageId}`
- `POST /api/question-generation-tasks/{taskId}/extract-knowledge-points`
- `GET /api/question-generation-tasks/{taskId}/knowledge-points`
- `GET /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}`
- `PATCH /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}`
- `POST /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}/confirm`
- `POST /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}/disable`
- `DELETE /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}`
- `POST /api/question-generation-tasks/{taskId}/knowledge-points/{knowledgePointId}/split`
- `POST /api/question-generation-tasks/{taskId}/knowledge-points/merge`

## 8. 管理端变更

- API 封装：`apps/admin/src/api/index.js`
- 页面：`apps/admin/src/views/generation/Index.vue`
- 在现有“AI 出题任务”详情抽屉增加：
  - 资料
  - 解析结果
  - 考点库
  - 候选题

## 9. 原子考点结构

`document_knowledge_points` 保存：

- `category`
- `inspection_object`
- `inspection_action`
- `standard`
- `knowledge_text`
- `source_text`
- `source_locator`
- `status`
- `confidence`

状态支持 `AUTO_EXTRACTED`、`CONFIRMED`、`DISABLED`。

## 10. 来源追溯与人工修正

自动考点必须有 `source_text` 和 `source_locator`。人工操作支持修改、确认、禁用、删除、拆分和合并，并通过 `add_audit_log` 接入既有审计日志。

## 11. 任务状态流转

- 上传后：任务保持 `PENDING` 或进入 uploaded stage。
- 解析中：`PARSING`
- 解析完成：`PENDING_REVIEW`
- 提取考点中：`EXTRACTING_KNOWLEDGE`
- 提取完成：`COMPLETED`
- 失败：`FAILED`

`COMPLETED` 只表示本阶段资料解析和考点提取完成，不表示题目已生成。

## 12. 数据库迁移验证

- 当前库升级：`0017 -> 0018` 成功。
- `docker compose exec -T api alembic current`：`0018 (head)`。
- 临时库 `smartexam_phase2_migration`：
  - 空库 `alembic upgrade head` 成功；
  - `alembic downgrade 0017` 成功；
  - 再次 `alembic upgrade head` 成功；
  - 孤立页面、区域、考点检查均为 0。
- 当前库升级前后旧表数量：`questions=0`、`generated_question_candidates=0`、`exams=0`，升级后保持不变。

## 13. 原功能回归结果

- 本地后端全量：`cd apps/api; pytest -q`，结果 `89 passed`。
- 容器后端全量：`docker compose exec -T api pytest -q`，结果 `89 passed`。
- 第一阶段候选题隔离：`cd apps/api; pytest -q tests/test_phase2_document_knowledge.py tests/test_phase1_ai_generation_tasks.py`，结果 `8 passed`。

## 14. 新增测试结果

新增文件：

- `apps/api/tests/test_phase2_document_knowledge.py`

覆盖：

- PDF 上传、解析、文本块、内嵌图片、页面渲染；
- DOCX 上传、段落/表格解析；
- 图片上传、单页整图解析；
- 空文件、MIME 不一致、超限、重复上传；
- 原子考点提取、来源追溯；
- 修改、确认、禁用、删除、拆分、合并；
- 跨任务拒绝；
- 未解析资料不能提取；
- 本阶段不创建候选题。

## 15. 构建和 Docker 结果

- `cd apps/api; ruff check app tests alembic`：All checks passed。
- `cd apps/admin; npm run build`：通过，存在既有 chunk size 警告。
- 小程序 JS：`Get-ChildItem -Path apps/mp -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }`，通过。
- `docker compose up -d --build api worker admin-web`：通过。
- `docker compose ps`：api、worker、admin-web、postgres、minio、redis 均运行；postgres/minio/redis healthy。
- `Invoke-RestMethod http://localhost:8000/api/system/health`：`status=healthy`。

## 16. 已知问题

本阶段未新增开放已知问题。

既有问题仍为：

- `IQ-0001`
- `IQ-0002`
- `IQ-0003`

## 17. 连续两次修复仍失败的问题

无。

本阶段中途修复过两类实现问题：

- SQLAlchemy 服务端时间戳字段在响应序列化时触发异步上下文外隐式 IO，已通过 flush 后显式 refresh 修复。
- 合并考点来源快照包含 datetime，已通过 JSON 序列化 `default=str` 修复。

两类问题均已通过新增测试和全量回归验证。

## 18. 第三阶段可直接使用的入口

- 已解析资料：`GET /api/question-generation-tasks/{taskId}/documents`
- 页面与区域：`GET /api/question-generation-tasks/{taskId}/documents/{documentId}/pages/{pageId}`
- 已确认考点：`GET /api/question-generation-tasks/{taskId}/knowledge-points?status=CONFIRMED`
- 任务状态：`GET /api/question-generation-tasks/{taskId}`

## 19. 本阶段明确没有实现的功能

- 没有生成题目；
- 没有生成正确选项；
- 没有生成错误选项；
- 没有实现 1:1 选项校验；
- 没有实现错误项语义审核；
- 没有实现覆盖率统计；
- 没有自动修复候选题；
- 没有候选题批准入库；
- 没有修改判题算法或考试快照。

## 20. Git 提交记录

本报告生成时第二阶段提交尚未创建；最终提交哈希见最终交付回复。
