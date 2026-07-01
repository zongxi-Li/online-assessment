# 第二阶段文档解析与原子考点库设计

## 现有文件处理能力

- 上传能力：`apps/api/app/api/training.py` 已有 `POST /api/training-documents/upload`，支持 multipart、文件大小限制、扩展名与内容基础校验。
- 存储能力：`apps/api/app/services/storage_service.py` 统一封装 MinIO，并在测试环境使用内存对象存储；本阶段继续复用，不引入第二套存储。
- 解析能力：`apps/api/app/services/document_parser.py` 已支持 PDF 文本、DOCX、图片 OCR 等培训资料解析；图片题链路的 `apps/api/app/services/document_image_service.py` 已支持 PyMuPDF 渲染、PDF 内嵌图片提取、页面预览和 MinIO 保存。
- 后台任务：`apps/api/app/worker/celery_app.py` 已有 Celery 任务；本阶段接口采用同步执行解析以匹配现有测试模式，状态字段仍为后续异步 Worker 预留。
- AI Provider：`apps/api/app/ai/gateway.py` 已存在统一网关。本阶段不生成题目、不生成选项；原子考点先使用确定性结构化拆分，避免把模型自由文本当作可审计事实。

## 选定解析方案

本阶段新增独立的任务资料链路，不复用课程内容中心的 `documents` 与 `knowledge_points` 语义：

- 课程 `knowledge_points` 面向课程/章节/RAG，字段是 `course_id/chapter_id/name/description`，无法表达任务、文档、页、区域和原子检验事实。
- 第一阶段 `generated_question_candidates` 是候选题隔离表，本阶段不写入候选题，候选题计数字段继续保持 0。
- 新链路绑定到 `question_generation_tasks`，接口路径统一在 `/api/question-generation-tasks/{taskId}` 下。

## 新增数据模型

- `source_documents`：任务资料，保存原始文件名、MinIO key、MIME、大小、SHA-256、资料类型、解析状态、失败信息和 metadata。
- `document_pages`：页级解析结果，统一使用 1 基页码，保存页面尺寸、渲染图 key、原始文本、规范化文本、解析通道和 metadata。
- `document_regions`：来源区域，保存页内文字、图片或表格区域；坐标使用归一化坐标并写入 `coordinate_system`。
- `document_knowledge_points`：文档原子考点，保存分类、检查对象、检查动作、标准、规范化考点文本、来源文本、来源定位、状态和置信度。

## 文档与任务关系

`source_documents.generation_task_id` 外键关联 `question_generation_tasks.id`。所有资料接口先校验任务存在、租户一致、用户有车间访问权；资料上传者写入 `created_by`，同时复用 `file_records` 记录 MinIO 对象。

## 页面、区域和考点关系

`document_pages.document_id` 关联 `source_documents.id`，`document_regions.page_id` 关联 `document_pages.id`，`document_knowledge_points` 同时关联任务、文档、页和区域。自动提取考点必须有 `source_text` 和 `source_locator`，无法从图片取得 OCR 文本时不伪造考点。

## PDF 双通道

- 通道 A `DIRECT`：使用 PyMuPDF 提取文本块、坐标、内嵌图片和页面元数据。
- 通道 B `RENDERED`：每页渲染为 PNG 保存到 MinIO，用于扫描件、扁平 PDF 或低文本密度页面。
- 通道选择综合文本字符数、文本块数量、图片数量和低文本密度；无论通道如何，输出都落到 `document_pages` 与 `document_regions`。

## DOCX 和图片

- DOCX 使用 `python-docx` 解析段落、表格和内嵌图片。DOCX 没有稳定页码，数据库中作为单页资料保存，区域 metadata 使用 `DOCX_PARAGRAPH`、`DOCX_TABLE`、`DOCX_IMAGE` 等逻辑定位。
- 图片资料支持 PNG、JPG/JPEG、WEBP，作为单页资料保存，整图区域坐标为 `IMAGE_NORMALIZED`。本阶段不伪造 OCR 结果。

## 失败重试策略

- 上传失败不创建资料记录。
- 解析开始时任务进入 `PARSING`，资料进入 `PARSING`；成功后资料为 `PARSED`，任务进入 `PENDING_REVIEW`。
- 考点提取开始时任务进入 `EXTRACTING_KNOWLEDGE`，完成后进入 `COMPLETED`。这里的 `COMPLETED` 只表示资料解析和考点提取完成，不表示题目已生成。
- 重新解析同一资料会清除该资料旧页面、区域和自动考点后重建，避免孤立区域；失败会保存真实错误到资料和任务。

## 本阶段明确不实现

- 不生成正式题目。
- 不创建新的候选题。
- 不生成正确选项或错误选项。
- 不实现选项 1:1 校验。
- 不实现错误项语义、相似性或诱错性审核。
- 不实现题干极简校验。
- 不实现考点覆盖率统计。
- 不实现候选题审核入正式题库。
- 不修改旧判题算法、考试快照或成绩统计逻辑。
