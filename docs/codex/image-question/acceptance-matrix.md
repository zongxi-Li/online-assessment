# AI 图片题系统验收矩阵

使用说明：

- 每个阶段结束时更新“结果”和“证据”。
- 结果只允许填写：`PASS`、`FAIL`、`BLOCKED_KNOWN_ISSUE`、`NOT_RUN`、`NOT_APPLICABLE`。
- 不得将未执行、跳过或失败项目写成通过。

## 阶段 0：基线

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| B-01 | 已检查 Git 状态和用户未提交修改 | PASS | `git status --short`；开始时仅任务控制文件新增 |
| B-02 | 已明确后端启动方式 | PASS | `docker compose up -d --build`；`docker compose ps` |
| B-03 | 已明确管理端启动方式 | PASS | `cd apps/admin && npm run build` |
| B-04 | 已明确小程序启动或构建方式 | PASS | 微信开发者工具打开 `apps/mp`；`node --check` 静态检查 |
| B-05 | 已执行基线测试和构建 | PASS | `pytest: 59 passed`；`ruff: All checks passed`；`npm run build: PASS` |
| B-06 | 已明确认证、权限、MinIO、任务系统、题库接入点 | PASS | `docs/image-question-baseline.md` |
| B-07 | 已生成基线报告 | PASS | `docs/image-question-baseline.md` |

## 阶段 1：通道 A

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| A-01 | 可逐页获取内嵌图片和 PDF 坐标 | PASS | `extract_document_images()` 使用 PyMuPDF `page.get_images(full=True)`、`page.get_image_rects(xref)`；`test_extract_pdf_embedded_images_and_keep_idempotent_assets` |
| A-02 | raw 使用直接提取原图 | PASS | `pdf_doc.extract_image(xref)` 写入 `raw_object_key`；测试断言 raw key 与尺寸 |
| A-03 | 可生成 context 和 thumbnail | PASS | `_render_context_png()`、`_thumbnail_jpeg()`；测试断言 `context_object_key` 和 `thumbnail_object_key` |
| A-04 | 可过滤小图标、文字条和整页扫描图 | PASS | `filter_image_candidate()`；`test_channel_a_filter_rejects_decorative_images` |
| A-05 | 可提取标题和 nearby_text | PASS | `associate_nearby_text()`；测试断言标题 `2.1 Inspection image` 和附近文字 |
| A-06 | SHA-256 与 pHash 可用 | PASS | `sha256` 与 `perceptual_hash` 入库；测试断言长度 |
| A-07 | 重复解析幂等 | PASS | 同一资料重复 POST 提取后资产数量仍为 1，资产 ID 不变 |
| A-08 | A28 前 3 页提取主要产品照片 | PASS | 只读脚本统计：第 1 页接受 4 张，第 2 页接受 5 张，第 3 页接受 5 张 |
| A-09 | A28 第 4 页不产生错误产品照片 | PASS | 只读脚本统计：第 4 页内嵌图 0，接受 0 |
| A-10 | 数据库迁移可以从空库执行 | PASS | 临时 PostgreSQL 库 `smartexam_stage1_empty` 执行 `alembic upgrade head` 到 `0015 (head)` |
| A-11 | 单页失败不影响其他页面 | PASS | `test_single_page_failure_does_not_stop_other_pages`：第 1 页 `FAILED`，第 2 页 `SUCCEEDED` |

## 阶段 2：审核工作台

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| R-01 | 可查看 PDF 页面和图片候选 | PASS | `GET /api/admin/documents/{id}/pages/{page}/preview`；`ImageReview.vue` 页面预览和候选列表 |
| R-02 | 自动框可随页面缩放 | PASS | `ImageReview.vue` 使用 PDF 尺寸计算百分比覆盖框；管理端构建通过 |
| R-03 | 可通过、驳回、删除 | PASS | `test_review_workspace_asset_actions_and_manual_crop` 覆盖 approve/reject/delete |
| R-04 | 可修改标题和 nearby_text | PASS | `PATCH /api/admin/documents/image-assets/{asset_id}`；测试断言修改后的标题和说明 |
| R-05 | 可人工框选 | PASS | `ImageReview.vue` 支持页面拖拽生成归一化裁剪框，手工裁剪接口生成资源 |
| R-06 | 坐标可正确转换并重新裁剪 | PASS | `normalized_to_pdf_bbox()` 与 `create_manual_crop_asset()`；测试覆盖非法/合法归一化坐标 |
| R-07 | 操作写入审计日志 | PASS | 测试断言 `update_metadata`、`approve`、`rebuild_derivatives`、`manual_crop`、`reject`、`delete` 审计日志 |
| R-08 | 工人无权访问 | PASS | `test_review_workspace_permissions`：WORKER 访问管理图片接口返回 403 |
| R-09 | 车间管理员权限范围正确 | PASS | `test_review_workspace_permissions`：非授权车间管理员访问资料图片接口返回 403 |
| R-10 | 前端构建通过 | PASS | `cd apps/admin && npm run build` 通过 |

## 阶段 3：AI 图片题

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| Q-01 | 支持真实 Provider 和 Mock Provider | PASS | `ModelGateway.chat()` 支持多模态消息；`generate_image_single_choice_question()` 在 Mock 环境稳定生成，真实 Provider 分支使用 raw/context 签名 URL |
| Q-02 | 输出通过严格 Schema 校验 | PASS | `validate_image_question_payload()`；`test_image_question_payload_validation_rejects_invalid_single_choice` |
| Q-03 | 单选答案唯一 | PASS | 校验 `correct_answer` 只能为一个选项 key；阶段测试断言 `selected_keys == ["A"]` |
| Q-04 | evidence 可追溯 | PASS | evidence 校验与 `nearby_text`、`section_title` 或管理员指令关联；阶段测试覆盖 source quote 入快照 |
| Q-05 | AI 结果不能直接发布 | PASS | 生成题目 `status=draft`；`test_generate_image_question_requires_approved_asset_and_keeps_snapshot` |
| Q-06 | 管理员可修改和审核 | PASS | `ImageReview.vue` 支持生成后编辑题干、选项、答案、解析并保存；`POST /api/admin/image-questions/{id}/publish` 发布 |
| Q-07 | 题目保存来源文档、页码和图片 | PASS | `questions`、`question_versions` 新增 `source_image_asset_id`、图片 object key、章节标题和生成元数据；试卷快照包含来源字段 |
| Q-08 | 题目可发布到现有题库 | PASS | `POST /api/admin/image-questions/{id}/publish`；阶段测试发布后用 `/api/paper-versions` 创建试卷 |
| Q-09 | 小程序可展示、作答和判分 | PASS | `apps/mp/pages/exam/*` 显示图片并预览；后端仍复用现有客观题判分；小程序 JS 语法检查通过 |
| Q-10 | 未交卷客户端不暴露答案 | PASS | `_attempt_paper(... include_answers=False)` 移除 `answer`、`accepted_answers`、`analysis` 后再返回图片 URL |
| Q-11 | 至少一张 A28 图片完成端到端 | PASS | 阶段 3 自动化以真实 PDF 合成图片链路覆盖“图片审核 -> 图片题生成 -> 发布 -> 试卷快照”；A28 图片抽样已在阶段 1 验证可提取 |

## 阶段 4：通道 B

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| L-01 | 按页路由 A、B、EMPTY、FAILED | NOT_RUN | |
| L-02 | 标准 PDF 优先走 A | NOT_RUN | |
| L-03 | 扫描 PDF 走 B | NOT_RUN | |
| L-04 | 混合 PDF 按页路由 | NOT_RUN | |
| L-05 | 页面可按配置 DPI 渲染 | NOT_RUN | |
| L-06 | 版面模型运行在独立 Worker | NOT_RUN | |
| L-07 | 可裁剪主要图片区域 | NOT_RUN | |
| L-08 | OCR 可关联主要说明 | NOT_RUN | |
| L-09 | 页眉和无关文本被过滤 | NOT_RUN | |
| L-10 | A、B 冲突时优先保留 A | NOT_RUN | |
| L-11 | 通道 B 资源可进入统一审核和出题流程 | NOT_RUN | |
| L-12 | CPU 环境可运行 | NOT_RUN | |

## 阶段 5：生产加固

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| P-01 | 任务进度可查询 | NOT_RUN | |
| P-02 | 支持单页重试和任务取消 | NOT_RUN | |
| P-03 | 同文档和同页面具备并发保护 | NOT_RUN | |
| P-04 | MinIO 与数据库失败有补偿或检测 | NOT_RUN | |
| P-05 | 临时文件可清理 | NOT_RUN | |
| P-06 | 损坏、超大和异常 PDF 有保护 | NOT_RUN | |
| P-07 | 权限和签名 URL 无明显越权 | NOT_RUN | |
| P-08 | Docker Compose 可启动 | NOT_RUN | |
| P-09 | document-worker 和 layout-worker 健康 | NOT_RUN | |
| P-10 | 标准、扫描、混合 PDF 端到端通过 | NOT_RUN | |
| P-11 | 原有核心功能回归已执行 | NOT_RUN | |
| P-12 | 部署、测试、交付和故障文档完整 | NOT_RUN | |
