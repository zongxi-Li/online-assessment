# AI 图片题系统任务进度

## 2026-08-04 EASY 二选一去模式化：反义选项 + 问法混合 + 频率约束
- Status: COMPLETED
- Migration: none。
- Scope:
  - 背景：EASY 40 题实测 27 题（67.5%）选项含“判定为不合格”，且几乎总是正确项，测试人员可按固定模式全对。
  - 根因：EASY 提示词“优先生成发现问题后怎么办的现场动作题”把答案锁死在处置动作上，而标准处置多为“判定为不合格”；校验器只查题干规则，选项无模式约束。
  - EASY 提示词改为三种问法混合（处置型/判定型/条件型），两个选项必须是同一判断维度的相反结论且措辞对称；错误项写成现场真实存在、看似合理但违背标准细节的判断（例“表面脏污不影响使用，可继续检验”），禁止明显违规操作（剪掉断线继续使用、砂纸打磨划痕）与荒谬选项；整批“判定为不合格”出现频率不得超过 25%，且可出现在正确项或错误项；同知识块多题必须使用不同结论。
  - 校验器新增 warning 级 `EASY_WEAK_VERDICT_PATTERN`：检测“判定为不合格”类结论与明显违规操作配对（复用 EASY_VERDICT_TOKENS / EASY_OBVIOUS_WRONG_ACTION_TOKENS），标记人工复核，不阻断。
  - 生成服务 EASY 二选一批量统计 `binary_verdict_stats`（total / with_verdict / verdict_as_correct / verdict_ratio / verdict_correct_ratio），经 `**last_stats` 自动进入生成接口响应，供验收与管理端展示，不做硬性重生成。
  - Mock provider EASY 分支同步：三种问法模板 + 反义错误选项（“表面无异常即可放行”等），与真实链路行为一致。
  - 未修改 STANDARD、四选二、图片题、正式题判分、试卷快照或答案位置均衡逻辑。
- Verification:
  - 专项新增 4 个测试（提示词新约束、`EASY_WEAK_VERDICT_PATTERN` 触发/不触发、`_binary_verdict_stats` 计数、生成接口暴露 stats），`tests/test_text_binary_difficulty.py`: 27 passed（本机）/ 26 passed, 1 skipped（API 容器，skip 为管理端源码契约用例按设计）。
  - 文本模式回归：94 passed；后端全量：358 passed, 4 skipped。
  - `ruff check app tests alembic`: PASS（顺带清理 `test_excel_knowledge_block_import.py` 3 个未使用 import，F401）；`python -m compileall app tests`: PASS。
  - 真实链路 E2E（API + layout-worker 容器，测试样例01 PDF，20 个 V2 知识块确认后生成 40 题）：`binary_verdict_stats` = total 39, with_verdict 1, verdict_ratio 2.56% < 25%，验收 PASS；问法已混合（判定型/条件型/数值型/顺序型），错误项为合理但违背标准的判断。
  - 两个依赖 Mock 输出的集成测试（`test_easy_generation_response_exposes_binary_verdict_stats`、`test_generated_binary_answer_positions_are_balanced`）显式 monkeypatch `create_question_generation_provider` 返回 Mock，与容器内真实 Provider 配置解耦（沿用仓库既有惯例）。
  - 顺带修正演示数据缺口：`demo_seed` 未创建 `workshop_admin_scopes`，导致 demo_manager 车间列表为空；已直接向数据库补 1 条绑定（demo-manager-assembly → demo-workshop-assembly），未改产品代码。
- Known issues:
  - 容器内既有 7 个失败（`test_generate_from_knowledge_blocks.py` 5-6 个 + `test_text_generation_modes_phase2.py` 1-2 个）：这些测试依赖真实视觉解析产出质量 PASS/WARNING 的 V2 知识块，容器内 `VISUAL_MODEL_PROVIDER=minimax`（真实模型）下 `_confirmed_block` 取不到合格块而 StopIteration。已用 `git stash` 验证回到 010c443 同样失败（8 failed），与本次改动无关；本机 Mock 视觉配置下全量 358 passed。登记为既有环境依赖问题，未修。
- Commit: not created，遵从用户“不要自动创建 Git 提交”的明确要求。

## 2026-07-21 文本二选一答案位置随机与均衡修复
- Status: COMPLETED
- Migration: none。
- Scope:
  - 确认数据库现有 `TEXT_BINARY_SINGLE` 候选题答案分布严重偏向 A：STANDARD 为 A=109/B=3，EASY 为 A=30/B=0；根因是 Provider 输出顺序原样持久化，Mock 与真实 Provider schema 示例均把正确项放在首位。
  - 在知识块文本候选题生成的可信边界内，将正确答案语义与 A/B 展示位置解耦；每组首次位置随机，后续优先选择较少位置，使通过校验的批量结果 A/B 数量差不超过 1。
  - 重排时同步更新选项 key、`correct` 标记与 `correctAnswers`，不改变选项内容、解释、来源知识块或质量校验；Provider repair 保留候选题原有答案位置。
  - 仅作用于 `TEXT_BINARY_SINGLE`，STANDARD/EASY 均生效；未修改四选二、图片题、历史候选题或正式题判分。
- Verification:
  - `tests/test_text_binary_difficulty.py`: 23 passed。
  - 既有文本模式 + 难度专项：78 passed。
  - 后端全量：311 passed, 4 skipped。
  - `ruff check app tests alembic`: PASS；`python -m compileall app tests`: PASS。
  - API/worker/admin-web 镜像已重建并启动，全部 Compose 服务运行且健康；容器内难度专项 22 passed, 1 skipped（API 镜像不含管理端源码），显式 Mock 的 Phase 2 回归 25 passed。
  - 容器首次合并执行专项时，四选二 skip 用例因继承真实 Provider 配置出现 1 failure；按用例前提显式设置 Mock 后通过，未修改产品逻辑或测试断言。
- Known issues: no new open issue.
- Commit: not created，遵从用户此前“不要自动创建 Git 提交”的明确要求。

## 2026-07-21 文本二选一 STANDARD / EASY 难度选择
- Status: COMPLETED
- Migration: none；difficulty 保存于候选题 `model_metadata` 和 `validation_result`，未修改正式题浮点难度。
- Scope:
  - 新增统一 `QuestionGenerationDifficulty`：`STANDARD` / `EASY`；知识块候选题请求默认 STANDARD，非法值和 `TEXT_FOUR_CHOOSE_TWO + EASY` 返回 422。
  - `KnowledgeBlockCandidateGenerationService`、Mock/DeepSeek Provider、repair 与重新校验完整传递 difficulty；历史 metadata 无 difficulty 时按 STANDARD。
  - EASY 二选一追加独立 Prompt：单知识块、25 汉字、口语、无双重否定/反向问法/复杂条件、优先现场处置、真实错误操作、不改变质量标准；STANDARD Prompt 规则保持原样。
  - EASY 硬校验新增 `EASY_STEM_TOO_LONG`、`EASY_MULTIPLE_KNOWLEDGE_POINTS`、`EASY_DOUBLE_NEGATION`；仅统计 CJK，来源汇总全部 snake/camel/evidence/option 字段，双重否定只匹配高置信短语。
  - 后端候选覆盖与失败候选替换按 `generation_mode + difficulty` 隔离；管理端覆盖统计使用相同规则。
  - 管理端文本出题新增“标准 / 简单”，默认标准；四选二隐藏简单并自动恢复标准；候选题列表和追溯区显示难度，历史候选题显示标准。
  - 未修改图片题、正式题 `Question.difficulty`、发布、判分或试卷快照。
- Verification:
  - 新增 `tests/test_text_binary_difficulty.py`：本机 20 passed；API 容器 19 passed, 1 skipped（容器按设计不复制管理端源码；同一前端契约测试已在本机真实通过）。
  - 文本难度 + 既有文本模式 + 图片生成发布相关回归：97 passed。
  - 后端全量：308 passed, 4 skipped。
  - `ruff check app tests alembic`: PASS；`python -m compileall app tests`: PASS。
  - `cd apps/admin; npm run build`: PASS，1823 modules transformed；仅保留既有 Rollup PURE annotation 与 chunk size warnings。
  - API、document-worker、layout-worker、admin-web 镜像构建并替换成功；Compose 服务健康；OpenAPI difficulty default=`STANDARD`；Alembic 仍为 `0030 (head)`。
- Known issues: no new open issue.
- Commit: not created，遵从用户“不要自动创建 Git 提交”的明确要求。

## 2026-07-21 考试下发随机设置透传修复
- Status: COMPLETED
- Migration: none.
- Scope:
  - 确认图片二选一候选题生成已按图片绑定和知识块稳定打乱选项；当前未删除候选题答案分布为 A=3、B=8，并非生成服务全量固定 A。
  - 修复审核工作台保存随机配置后，考试下发页面既不展示随机设置、也不向 `POST /api/exam-tasks` 传递 `shuffle_questions` / `shuffle_options`，导致后端使用默认 `false` 的断链。
  - 审核工作台生成试卷与考试下发均默认开启“打乱题目 / 打乱选项”；选择试卷时优先继承试卷配置，并在创建考试任务时显式提交两个字段，两个页面均允许人工关闭。
  - 继续复用后端按作答实例 ID 稳定随机的 `_attempt_paper()`；未修改候选题答案、正式题答案、考试快照或判分算法。
- Verification:
  - `cd apps/admin; npm run build`: PASS，1823 modules transformed；仅保留既有 Rollup PURE annotation 与 chunk size warnings。
  - `docker compose exec -T api pytest -q tests/test_generate_image_candidates_from_assets.py tests/test_publish_image_candidate.py`: PASS，22 passed。
  - `docker compose up -d --build admin-web`; `docker compose up -d`: PASS；admin-web、API、document-worker、layout-worker、PostgreSQL、Redis、MinIO 均运行，带健康检查的服务均 healthy。
  - 运行容器静态资源检查：PASS，admin-web 产物包含“随机设置”。
  - API 直连与 admin-web 代理 `GET /api/system/health`: PASS，均为 `healthy`；近期容器日志未发现 ERROR/CRITICAL/Traceback/FATAL。
- Known issues: no new open issue.

## 2026-07-15 管理端文件上传 413 修复
- Status: COMPLETED
- Migration: none.
- Scope:
  - 修复 `admin-web` Nginx 未配置请求体上限、默认约 1 MiB 即拒绝上传的问题；将 `client_max_body_size` 设为 105 MiB，与 FastAPI 100 MB 文件上限对齐并为 multipart 字段保留余量。
  - 培训资料上传与 V2 审核工作台资料上传均捕获已由共享请求拦截器提示的失败，避免 rejected Promise 继续上抛到 `MainLayout` 并将整页替换为“页面加载失败”。
  - 后端文件类型、权限、存储和 100 MB 业务上限保持不变。
- Verification:
  - `cd apps/admin; npm run build`: PASS，1823 modules transformed；仅保留既有 Rollup PURE annotation 与 chunk size warnings。
  - `docker compose build admin-web`; `docker compose up -d --no-deps admin-web`: PASS。
  - `docker compose exec -T admin-web nginx -T`: PASS，生效配置包含 `client_max_body_size 105m`。
  - 5.13 MB 未认证 multipart 请求经 `http://localhost:5173/api/training-documents/upload` 返回 API 401，Nginx 无 `too large body`；证明超过旧 1 MiB 限制的请求已正常转发，且未写入业务数据。
  - `docker compose exec -T api pytest -q tests/test_phase2_document_knowledge.py`: PASS，4 passed。
  - `GET /api/system/health`: PASS，`status=healthy`。
- Known issues: no new open issue.

## 2026-07-14 管理端双 API 独立配置
- Status: COMPLETED_WITH_KNOWN_ISSUES
- Migration: none；复用 `system_configs`，新增 `ai.visual.*` 与 `ai.question.*` 配置键。
- Scope:
  - 系统设置页将原单一“共享 AI 接口”改为两张独立通道卡：视觉解析 API 用于 PDF 页面识图、版面理解和图片知识绑定；出题审核 API 用于候选题生成、答案校验和语义复核。
  - 两条通道分别展示服务商、模型、接口地址、密钥掩码、超时、接入状态和配置来源；分别提供配置弹窗、连接测试和保存入口，桌面双列、窄屏单列。
  - 新增 `GET /api/system/model-configs`、`PUT /api/system/model-configs/{channel}`、`POST /api/system/model-configs/{channel}/test`；仅 ADMIN 可访问，请求拒绝额外字段，密钥加密保存且响应不返回明文。
  - 视觉通道保存后驱动 `VISUAL_MODEL_*`；出题通道同时驱动 `QUESTION_MODEL_*` 和 `REVIEW_MODEL_*`。API 启动及 document/layout Worker 每次任务开始前从数据库加载配置，避免管理端设置仅停留在展示层。
  - 保留原 `/api/system/ai-config` 共享接口以兼容既有调用；未新增数据库迁移，未修改题库、判分、小程序或模型 Prompt。
  - 修正上一提交 `ed025a9` 遗留的测试契约：追加生成测试按 `max_candidates` 断言，来源追踪测试只生成其所需的 1 题，不回退“允许继续追加生成”行为。
- Verification:
  - `python -m compileall app`: PASS.
  - `ruff check app tests alembic`: PASS.
  - 双通道配置、Provider 和视觉配置相关测试：PASS，24 passed。
  - 最小失败回归与双通道测试：PASS，10 passed。
  - 后端全量：PASS，288 passed，4 skipped。
  - `cd apps/admin; npm run build`: PASS，1823 modules transformed；仅保留既有 Rollup PURE annotation 与 chunk size warnings。
  - Docker 镜像：API、admin-web、document-worker、layout-worker 均构建成功；API 与两个 Worker 健康。宿主 `5173` 被无关 `vitatrace-dev` 容器占用，未终止用户服务；admin-web 使用同一 Compose 网络临时映射 `5174` 启动并成功代理健康、登录和双通道配置接口。
  - 现场 `GET /api/system/model-configs`: PASS；视觉通道 `minimax / MiniMax-M3`、出题通道 `deepseek / deepseek-chat`，两者 configured=true，密钥仅返回掩码。
  - Playwright 双视口 smoke：BLOCKED_KNOWN_ISSUE；临时 `npx playwright` runner 未向项目 ESM 解析器暴露测试包，两次替代导入后仍无法加载，见 `IQ-0007`。未将浏览器自动化写成通过。
- Known issues: `IQ-0007`；不影响页面构建、接口、持久化或 Worker 运行，但桌面/移动浏览器 DOM 自动验收尚无真实通过证据。

## 2026-07-13 V2 审核工作台四步骤视觉与交互重构
- Status: COMPLETED
- Migration: none.
- Scope:
  - 将顶部四张等权统计卡收拢为“建议下一步 + 任务资料/知识块/候选题”任务概览带，减少重复信息并突出当前决策。
  - 将机器解析、人工确认、题目审核、试卷预览重构为可点击的四步骤流程轨道，补充步骤说明、完成态、当前态和关键数量；内部继续复用同一个 `activeStage` 与 `el-tabs` 状态容器，仅隐藏重复页签头。
  - 四个阶段分别增加标题、职责说明和当前数量，工具栏、生成面板、表格和表单扩大间距与字号，候选题题干/选项支持更易读的多行展示。
  - 任务资料与 PDF 原图改为可折叠资源栏；仅新增本地 UI 状态 `resourcePanelCollapsed`，上传、关联、提取、解析、确认、生成、审核、入库和组卷事件处理函数均未修改。
  - 桌面端维持双栏审核效率；移动端使用可横向浏览的步骤轨道，机器解析预览与结果表格改为上下排列，资料栏折叠后仍保留重新展开入口。
- Verification:
  - `cd apps/admin; npm run build`: PASS, 1823 modules transformed；仅保留既有 Rollup PURE annotation 与 chunk size warnings。
  - `docker compose build admin-web`; `docker compose up -d --no-deps admin-web`: PASS.
  - Headless Edge browser smoke against `http://localhost:5173/generation-review`: PASS；四步骤依次激活为机器解析/人工确认/题目审核/试卷预览，active step 始终为 1，重复 tab header 为 0，资料栏折叠成功。
  - 1920x1080 与 390x844 浏览器检查：PASS；两种视口 `documentWidth == viewportWidth`，无页面级横向溢出；移动端流程轨道使用内部横向滚动；运行时错误为空。
  - Backend tests: not rerun；本次未修改 API、数据模型、业务状态、请求参数或后端代码。
- Known issues: no new open issue.

## 2026-07-13 图片二选一 / 四选二候选题生成增量
- Status: COMPLETED
- Migration: none; 复用 `0030_text_generation_modes.py` 已增加的 `generated_question_candidates.generation_mode`、`required_selection_count`，正式题继续复用 `questions.required_selection_count` 与 `question_versions.required_selection_count`。
- Scope:
  - 在当前 V2 `generate-image-candidates-from-assets` 图片候选题链路新增显式 `IMAGE_BINARY_SINGLE` 与 `IMAGE_FOUR_CHOOSE_TWO` 模式，不恢复旧图片题接口、旧二选一服务或平行题库链路。
  - 新增图片生成模式领域规范：`IMAGE_BINARY_SINGLE -> single_choice / 2 个选项 / 1 个正确答案 / required_selection_count=1`；`IMAGE_FOUR_CHOOSE_TWO -> multiple_choice / 4 个选项 / 2 个正确答案 / required_selection_count=2`。
  - 无 `generation_mode` 且 `option_count=4` 的旧图片四选一请求继续兼容；无 `generation_mode` 的 `option_count=2` 继续 422；显式 mode 与 option_count 不一致继续 422。
  - 图片候选题生成服务按 mode 派生选项数、答案数和必选数；二选一和四选二候选题均写入 `generation_mode`、`required_selection_count`、`correct_answers` 与 `options[].correct`。
  - 图片四选二从同一张图片已确认绑定中抽取两个正确检验要求，并生成两个同主题干扰项；素材不足时跳过，不硬凑。
  - 图片硬校验不再硬编码四选项，按 mode 校验题型、选项数、正确答案数、必选数、来源图片证据、同语义域和中文输出。
  - 管理端 V2 审核工作台新增“图片二选一 / 图片四选二”模式选择与图片题生成数量输入；生成请求显式携带 `generation_mode`、`option_count` 与 `max_candidates`。
  - 候选题标签、编辑、批准和入库前校验按图片 mode 显示并校验“2 选 1”或“4 选 2”；同一图片绑定的不同图片 mode 分开覆盖和去重。
  - 图片候选题生成完成后仍可继续按当前模式和生成题数追加出题；重复判断细化到图片知识单元，已出过的单元跳过，尚未出过的同图知识块或知识块组合继续生成。
  - 发布链路继续复用 `CandidatePublishService`；图片二选一发布为正式 `single_choice`，图片四选二发布为正式 `multiple_choice`，正式题保存全部 `question_options.is_correct`、`answer.selected_keys` 和 `required_selection_count`，图片来源证据保留。
  - 删除边界改为“未进入正式组卷且无作答结果即可删除”；已入库但未组卷的候选题会同步软删除正式题、版本和选项，已组卷或已有作答结果继续由后端 409 拦截。
- Verification:
  - `python -m compileall apps/api/app apps/api/tests`: PASS.
  - `cd apps/api; pytest tests/test_generate_image_candidates_from_assets.py tests/test_publish_image_candidate.py -q`: PASS, 22 passed.
  - `cd apps/api; pytest tests/test_text_generation_modes_phase1.py tests/test_text_generation_modes_phase2.py tests/test_text_generation_modes_phase3_mvp.py -q`: PASS, 54 passed.
  - `cd apps/api; pytest tests/test_text_generation_modes_phase3_mvp.py tests/test_generate_image_candidates_from_assets.py tests/test_publish_image_candidate.py -q`: PASS, 31 passed.
  - `cd apps/api; ruff check app tests alembic`: PASS.
  - `cd apps/admin; npm run build`: PASS, existing Rollup PURE annotation and chunk size warnings only.
  - `cd apps/api; pytest -q`: PASS, 284 passed, 4 skipped.
- Known issues: no new open issue.

## 2026-07-13 文本二选一 / 四选二生成 Phase 3-MVP
- Status: COMPLETED
- Migration: none; 复用 Phase 1 `0030_text_generation_modes.py` 字段。
- Scope:
  - 管理端 V2 审核工作台只暴露 `TEXT_BINARY_SINGLE` 与 `TEXT_FOUR_CHOOSE_TWO` 两个文本生成模式，题型、选项数和必选数由显式 `generation_mode` 映射派生。
  - 文本生成请求携带 `generation_mode`、一致的 `question_types` 与 `option_count`，生成结果统计展示模式、生成数、跳过数、失败数、是否达到目标和中文 skip reason。
  - 候选题列表展示文本模式、题型、选项数与必选数；编辑弹窗按二选一固定 2 选 1、四选二固定 4 选 2，同步 `options[].correct`、`correct_answers` 与 `required_selection_count`。
  - 后端候选题编辑、批准和发布前增加显式文本模式强校验；无 `generation_mode` 的历史四选一和普通历史多选继续按旧规则兼容，不按选项数反推新模式。
  - 发布链路继续复用 `CandidatePublishService`，正式题 `questions`、`question_versions`、`question_options.is_correct` 保留题型、必选数、多答案和来源模式元数据。
  - 试卷预览支持混合题目、图片单选题和文本题范围；文本题说明保留二选一、四选二与历史四选一兼容，四选二快照保留“选 2 项”规则。
  - 本阶段未修改小程序、判分、Prompt、真实模型 Provider、Word/PDF 导出，未恢复旧二选一服务、旧图片题服务、旧接口或 `ChoiceQuestionPipelineService`。
- Verification:
  - `cd apps/api; ruff check app tests alembic`: PASS.
  - `cd apps/api; pytest tests/test_text_generation_modes_phase3_mvp.py`: PASS, 7 passed.
  - `cd apps/api; pytest tests/test_text_generation_modes_phase1.py tests/test_text_generation_modes_phase2.py tests/test_text_generation_modes_phase3_mvp.py tests/test_phase4_review_publish_coverage.py tests/test_publish_image_candidate.py`: PASS, 66 passed, 1 skipped.
  - `cd apps/api; pytest`: PASS, 271 passed, 4 skipped.
  - `cd apps/admin; npm run build`: PASS, existing Rollup comment and chunk size warnings only.
  - Browser smoke via local Vite dev server: PASS; verified generation mode radios, four-choose-two description, edit dialog “已选 2 / 2”, and paper preview mixed/text scope copy.
  - No real model provider was called in this phase.
- Known issues: no new open issue.

## 2026-07-13 文本二选一 / 四选二生成 Phase 2
- Status: COMPLETED
- Migration: none; 复用 Phase 1 `0030_text_generation_modes.py` 字段。
- Scope:
  - Knowledge Block 文本候选题生成服务接入显式 `generation_mode`，`TEXT_BINARY_SINGLE` 与 `TEXT_FOUR_CHOOSE_TWO` 不再返回 Phase 2 占位 501。
  - Provider DTO 支持 `correct_option_keys` 数组与 `SKIPPED` 状态；旧四选一兼容路径继续接受 `correct_option_key` 单值。
  - DeepSeek prompt 根据统一 `TextGenerationModeSpec` 输出二选一、四选二或旧四选一结构化 schema，并声明稳定 skip reasons。
  - 新增文本模式硬校验器：校验题型、选项数、正确答案数、必选数、选项 key、答案 key、来源证据、二选一低质量反向题、四选二聚合选项和独立事实数量。
  - 候选题生成只写 `generated_question_candidates`；通过 `options[].correct`、`correct_answers`、`generation_mode`、`required_selection_count` 和 metadata 保存模式信息，不写正式题表。
  - 失败候选题显式写入 FAILED；Provider `SKIPPED` 不创建候选题但写入响应统计；repair 最多按既有限制调用 provider 重试，不静默修正答案数量。
  - 本阶段未修改管理端、小程序、判分、组卷或导出，未恢复旧二选一服务、旧图片题接口或 `ChoiceQuestionPipelineService`。
- Verification:
  - `cd apps/api; python -m compileall app tests`: PASS.
  - `cd apps/api; ruff check app tests alembic`: PASS.
  - `pytest tests/test_text_generation_modes_phase2.py tests/test_text_generation_modes_phase1.py tests/test_generate_from_knowledge_blocks.py -q`: PASS, 53 passed.
  - Old image API / publish regression: PASS, 5 passed.
  - `cd apps/api; pytest -q`: PASS, 264 passed, 4 skipped.
  - No real model provider was called; Phase 2 tests use mock provider / JSON parser fixtures.
- Known issues: no new open issue.
## 2026-07-13 文本二选一 / 四选二生成 Phase 1
- Status: COMPLETED
- Migration: `apps/api/alembic/versions/0030_text_generation_modes.py`.
- Scope:
  - 新增文本生成模式领域枚举与唯一映射：`TEXT_BINARY_SINGLE` 和 `TEXT_FOUR_CHOOSE_TWO`。
  - `generated_question_candidates` 增加 nullable `generation_mode` 与 `required_selection_count`，历史候选题不回填、不按 `option_count` 猜测模式。
  - `questions` 与 `question_versions` 增加 nullable `required_selection_count`，为正式题版本快照承载四选二规则做准备。
  - 候选题生成请求新增 `generation_mode`；显式 mode 与 `question_types` / `option_count` 冲突时返回 422；无 mode 仅兼容旧四选一。
  - 候选题响应增加 `generation_mode`、`option_count`、`required_selection_count`；继续复用 `correct_answers`、`options[].correct`、`answer.selected_keys` 与 `question_options.is_correct`。
  - Phase 1 不修改 Prompt、管理端、小程序、判分或导出；显式新模式到达服务层后返回 Phase 2 接入提示，不调用模型生成。
- Verification:
  - `python -m compileall apps/api/app apps/api/tests`: PASS.
  - `cd apps/api; ruff check app tests/test_text_generation_modes_phase1.py tests/test_generate_from_knowledge_blocks.py`: PASS.
  - `pytest tests/test_text_generation_modes_phase1.py tests/test_generate_from_knowledge_blocks.py::test_generate_from_knowledge_blocks_writes_only_candidates tests/test_generate_from_knowledge_blocks.py::test_generate_from_knowledge_blocks_requires_confirmed_and_four_options -q`: PASS, 22 passed.
  - Related publish/old API regression: PASS, 14 passed.
  - `alembic heads; alembic current; alembic upgrade head; alembic current`: PASS, `0029 -> 0030`.
  - `cd apps/api; pytest -q`: PASS, 241 passed, 4 skipped.
- Known issues: no new open issue.

## 2026-07-13 数据库模型、Alembic Head 与生产代码访问一致性修复
- Status: COMPLETED
- Migration: none; 未修改历史 Alembic，未新增 drop 迁移。
- Scope:
  - 将旧 learning、grading、exam 与 paper API 收口为稳定 410 tombstone，错误码分别为 `LEGACY_LEARNING_FEATURE_DISABLED`、`LEGACY_GRADING_FEATURE_DISABLED`、`LEGACY_EXAM_FEATURE_DISABLED`、`LEGACY_PAPER_FEATURE_DISABLED`。
  - 删除仅服务 Head 已删除表的 `models/learning.py`、`models/grading.py` 和 `services/learning_service.py`；`models/__init__.py` 不再向 Alembic metadata 注册这些旧表。
  - 删除旧提交阅卷、AI 阅卷任务、错题更新和练习判题服务函数；正式判分保留 `grade_snapshot_attempt()`，继续基于 `exam_snapshot` 写入 `exam_results` 和 `question_results`。
  - 旧 `paper_blueprints/paper_items` 入口收口为 410，ORM 不再声明 `PaperBlueprint` / `PaperItem`。
  - 移除管理端和小程序未注册/未挂载的旧 learning、practice、wrong-question、legacy exam 和 legacy paper 页面及 API 封装。
  - 新增 `docs/architecture/database-model-consistency.md`，更新冻结链路文档。
- Verification:
  - `python -m compileall apps/api/app apps/api/tests`: PASS.
  - `cd apps/api; ruff check app tests alembic`: PASS.
  - `pytest tests/test_database_model_consistency.py tests/test_exam.py tests/test_auth.py -q`: PASS, 13 passed.
  - `pytest tests/test_workshop_training_flow.py tests/test_publish_image_candidate.py -q`: PASS, 18 passed.
  - OpenAPI generation: PASS, 180 paths; legacy paths remain as deprecated tombstones.
  - `pytest -q`: PASS, 221 passed, 4 skipped.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - mini-program JavaScript syntax check: PASS.
  - isolated empty PostgreSQL database `smartexam_consistency_20260713` `alembic upgrade head`: PASS; final head `0029`; removed legacy tables query returned 0 rows; temp DB dropped after verification.
  - `docker compose config --quiet`: PASS.
  - `docker compose up -d --build api document-worker layout-worker admin-web`: PASS; services healthy.
  - `docker compose logs --tail=200 api`: PASS; no `relation does not exist`, mapper initialization, import, or OpenAPI schema errors observed.
- Known issues: no new open issue.

## 2026-07-12 工号即工人登录账号邀请注册改造
- Status: COMPLETED
- Migration: `apps/api/alembic/versions/0029_worker_employee_no_login.py`.
- Scope:
  - 工号统一 `strip + upper` 并提升为全系统唯一；管理员新增工人时同事务创建并绑定无密码的 `PENDING_ACTIVATION` WORKER User。
  - 工人初始邀请改为激活既有 User，激活时原子更新 User、WorkerProfile 和 Invitation；管理员邀请注册保持原字段兼容。
  - 新增邀请预览接口，工人只返回脱敏档案；过期、撤销、已使用和锁定状态可预览且不消费 Token。
  - 管理端和小程序的工人邀请表单仅提交邀请码与两次密码；账号文案统一为工号。
  - Demo 工人改为 `username == employee_no` 且各自绑定唯一 WorkerProfile，连续执行两次保持幂等。
- Verification:
  - `alembic upgrade head`, `0029 -> 0028 -> 0029`: PASS; final head `0029`.
  - `pytest tests/test_invitations.py tests/test_auth.py tests/test_workshop_training_flow.py -q`: PASS, 41 passed.
  - full backend with test executor/provider overrides: PASS, 218 passed, 4 skipped.
  - targeted Ruff and compileall: PASS.
  - admin build: PASS; mini-program JavaScript syntax check: PASS.
  - demo seed executed twice and database identity/profile query: PASS.
- Known issues: no new open issue.

## 2026-07-12 培训资料上传移除旧解析并接入 V2
- Status: COMPLETED
- Migration: none.
- Scope:
  - 培训资料上传只接受 V2 视觉解析可直接读取的 PDF。
  - 上传只做文件校验、对象存储和资料元数据入库，不再创建旧 DocumentVersion、ParseJob 或 DocumentChunk。
  - 删除培训资料旧解析接口、解析状态接口、管理端“重新解析”和“上传并解析”入口。
  - V2 工作台“关联已有”只展示 PDF，并复用培训资料的 storage_key 创建 SourceDocument。
  - 历史旧解析表不做破坏性迁移，仅在删除历史资料时保留兼容清理。
- Verification:
  - targeted Ruff and compileall: PASS.
  - V2 upload/attach/parse regression: PASS.
  - pytest tests/test_workshop_training_flow.py tests/test_pdf_visual_parse_v2.py tests/test_phase2_document_knowledge.py -q: PASS, 38 passed.
  - cd apps/admin; npm run build: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue.

## 2026-07-12 文本知识块动态 1–3 题与完整覆盖修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 现场任务 `4794c61a-932e-445c-9a60-545df92938de` 有 15 个已确认知识块、13 道图片题和 2 道文本题；旧后端覆盖统计未区分题型，把 13 道图片题也计为文本知识块已覆盖，因此实际只把剩余 2 个块交给 DeepSeek。
  - DeepSeek 原始响应确为 2 题，`finish_reason=stop`、completion tokens 484/4096；不是校验失败或 token 截断。两道文本题均 `PASSED`，文本校验失败为 0。
  - 旧服务以集合记录 generated/covered block ID，明确禁止同一知识块生成多题；Prompt 和 JSON schema 也未要求每块完整返回目标数量。
- Scope:
  - 文本覆盖只统计 `source=document_knowledge_blocks` 的可用文本候选，图片题不再占用文本覆盖名额。
  - 按标准/验收要求/source text 中独立的分号、句号、逗号条目为每个知识块确定 1–3 道题，并按已有可用文本题数量补足缺口。
  - Provider Prompt 携带每个知识块 ID 的精确目标题量；服务按块计数接收，数量不足时补调一次，仍不足则写入 `PROVIDER_INCOMPLETE` 失败候选，不再静默成功。
  - 大批量计划每批最多 6 题、最多 3 批并发，避免 4096 token 单响应截断；请求上限不足时明确返回 422。
  - 管理端展示预计题数，并按动态缺口提交 `max_candidates`；确认弹窗显示知识块数和预计题数。
- Verification:
  - targeted compileall and Ruff: PASS.
  - related pytest: PASS, 46 passed, 1 skipped (existing SQLite concurrency skip).
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - deployed service read-only calculation for the现场 task: 15 blocks, target 42 text questions, existing 2, remaining 40; distribution 3 blocks x 2 questions and 12 blocks x 3 questions.
- Known issues: no new open issue.

## 2026-07-12 V2 审核工作台多余空白移除
- Status: COMPLETED
- Migration: none.
- Scope: 移除双栏容器及面板的固定 `586px` 最小高度，并取消 Grid 等高拉伸和面板 `height: 100%`；左右面板分别按真实内容结束，右侧不再被较高的资产栏撑出空白。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - `docker compose up -d --build admin-web`: PASS; admin-web and API recreated, API healthy.
  - Edge headless at 2048x1100: machine parse panel measured `485px`, knowledge gate `555px`, content-to-panel bottom gap both `15px`; left asset panel remains `571px` independently.
- Known issues: no new open issue.

## 2026-07-12 V2 审核工作台交互与底部对齐
- Status: COMPLETED
- Migration: none.
- Scope:
  - 四个审核流程节点改为可点击导航，支持键盘焦点、悬停、按下、当前阶段和完成阶段反馈，并与原有页签双向保持一致。
  - 强化“下一步”视觉层级，收紧顶部概览和流程条密度，使页面主题聚焦于“解析 -> 确认 -> 审核 -> 组卷”。
  - 桌面端左右工作面板统一高度和底线；PDF 原图资产改为左栏内部滚动，资产数量不再单独撑长页面。
  - 980px 以下改为单列，资料区移到主操作区之后；760px 下流程导航与资产卡片均为两列，无横向溢出。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - `docker compose up -d --build admin-web`: PASS; admin-web and API recreated, API healthy.
  - Edge headless at 1920x1080: PASS; left/right panel top and bottom coordinates match, bottom delta `0px`, no horizontal overflow.
  - Edge headless at 760x1000: PASS; no horizontal overflow; workflow and asset grids render as two columns.
  - Four workflow buttons navigated to their matching tabs; browser console and page errors: none.
- Known issues: no new open issue.

## 2026-07-12 图片题按图片知识范围动态出题
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 旧实现对每个图片绑定固定尝试“标准要求 / 检验对象 / 检验动作”三类题，没有按图片信息密度控制题量。
  - 旧干扰项从整份文档的其他已确认知识块中抽取，导致图片部位题混入“检视人员视力 1”等跨对象、跨语义类型内容。
- Scope:
  - 按 sourceImageOccurrenceId 聚合同一张展示图片及其已确认绑定，每张图片根据有效且不重复的检验对象生成 1–3 道题。
  - 每道题只聚焦一个图片绑定知识块，题干明确检验对象和动作；正确答案只引用当前知识块。
  - 干扰项由当前正确要求做同主题错误扰动，不再读取文档内其他知识块。
  - 图片题校验新增 OPTION_OUTSIDE_IMAGE_KNOWLEDGE 与 OPTION_TOPIC_MISMATCH；已有图片题重新校验时同样生效。
  - 管理端按图片 occurrence 展示“最多 N 道”，不再按绑定数固定乘三。
- Verification:
  - targeted Ruff and compileall: PASS.
  - pytest tests/test_generate_image_candidates_from_assets.py -q: PASS, 9 passed.
  - pytest tests/test_publish_image_candidate.py tests/test_phase4_review_publish_coverage.py -q: PASS, 16 passed, 1 skipped.
  - cd apps/admin; npm run build: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue.

## 2026-07-12 图片题同图多绑定重复误判修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 现场任务 `e0bbb248-8d47-4997-9d42-523a9753f6a0` 有 13 个 `CONFIRMED/PASS` 知识块，分布在第 1/2/3/4 页。
  - 8 道待审 IMAGE_TO_TEXT 图片题本身 `validation_status=PASSED`，但批量批准时全部被 `EXACT_DUPLICATE` 拦截。
  - 第 1 页 5 条图片绑定共用同一个 `sourceImageAssetId`，第 3 页 3 条图片绑定共用另一个 `sourceImageAssetId`；旧重复检测优先按 asset 作为图片身份，导致同一原图下不同 `sourceImageReferenceId` / `sourceKnowledgeBlockId` 的图片题互相误判为重复。
- Scope:
  - `QuestionDuplicateDetectionService` 的图片身份优先使用 `sourceImageReferenceId`；缺失引用时回退到 `asset + knowledgeBlock`、`occurrence + knowledgeBlock`，最后才回退到纯 asset。
  - 保留普通文本题重复检测语义；保留同一图片绑定重复题的阻塞能力。
  - 不修改候选题生成、正式发布、判分、小程序、旧图片题 API 或二选一限制。
- Verification:
  - `python -m compileall app/services/candidate_review_publish_service.py tests/test_publish_image_candidate.py`: PASS.
  - `ruff check app/services/candidate_review_publish_service.py tests/test_publish_image_candidate.py`: PASS.
  - `pytest tests/test_publish_image_candidate.py tests/test_generate_image_candidates_from_assets.py -q`: PASS, 15 passed.
  - `pytest tests/test_phase4_review_publish_coverage.py -q`: PASS, 9 passed, 1 skipped.
  - `docker compose up -d --build api`: PASS; api container recreated.
- Known issues: no new open issue.
## 2026-07-12 候选题生成入口互斥修复
- Status: COMPLETED
- Migration: none.
- Scope:
  - 管理端 V2 候选题闸门拆分文本候选题生成与图片候选题生成的 loading 状态，避免点击文本生成时图片入口同步显示处理中。
  - 增加候选题生成入口互斥保护，文本生成、图片绑定确认和图片候选题生成期间不能并发触发另一个生成入口。
  - 两个按钮继续调用各自原有 API：文本题使用 `generate-from-knowledge-blocks`，图片题使用 `generate-image-candidates-from-assets`；未修改后端、判分、发布链路或小程序。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue.
## 2026-07-12 V2 候选题闸门体验重构
- Status: COMPLETED
- Migration: none.
- Scope:
  - 管理端 V2 工作台“候选题闸门”拆分为文本候选题与图片候选题两张准备卡，分别展示可生成数量、已覆盖数量和当前候选数量。
  - 图片候选题入口根据待确认绑定、可生成绑定和已有图片题自动切换为“去确认图片绑定并生成 / 生成图片候选题 / 查看图片候选题”，减少旧按钮并列造成的歧义。
  - 候选题列表增加题目类型与状态筛选；批量批准、入库和驳回操作仅在选中候选题后出现。
  - 下一步提示优先暴露“确认图片绑定”，再进入“生成候选题”，保留既有生成、批准、发布和驳回逻辑。
  - 未修改后端发布链路、旧图片题 API、`single_choice` 判分语义、二选一限制、正式题发布逻辑或小程序端。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - `docker compose up -d --build admin-web`: PASS; admin-web running on port 5173, API dependency recreated and healthy.
- Known issues: no new open issue.
## 2026-07-11 PDF Visual Parse V2 视觉模型切换 MiniMax
- Status: COMPLETED
- Migration: none.
- Scope:
  - 视觉模型 Provider 从Minimax M3配置切换为 MiniMax，保留 `VisualPageUnderstandingService`、PDF Visual Parse V2 编排、Celery 任务、数据库结构和 JSON Schema 校验逻辑。
  - `VISUAL_MODEL_PROVIDER=minimax`，`VISUAL_MODEL_BASE_URL=https://api.minimax.chat/v1`，`VISUAL_MODEL_NAME=MiniMax-M3`；`api` 和 `worker` 均从同一组环境变量读取。
  - 现有 HTTP OpenAI-compatible `/chat/completions` 调用路径继续复用，不新增 `MiniMaxPdfVisualParseService`，不新增复杂模型网关或双 Provider 运行时。
  - 请求体将视觉模型输出 token 字段从 `max_tokens` 调整为 MiniMax 兼容的 `max_completion_tokens`，移除 `response_format`，通过 prompt + JSON schema 校验保证结构化输出；保留 `thinking={"type":"disabled"}` 避免思考内容污染 JSON。
  - JSON 解析兼容模型偶发返回的 fenced JSON block。
  - 新增 `tests/test_minimax_visual_connectivity.py`，提供 opt-in 的真实 MiniMax 文本、小图片和单页视觉解析联通测试。
- Verification:
  - `python -m compileall app tests`: PASS.
  - targeted Ruff: PASS.
  - `pytest tests/test_model_providers.py tests/test_visual_parse_config.py tests/test_pdf_visual_parse_v2.py -q`: PASS, 33 passed.
  - `pytest tests/test_minimax_visual_connectivity.py -q`: PASS as opt-in skipped by default, 3 skipped.
  - First `RUN_MINIMAX_CONNECTIVITY_TESTS=1 pytest tests/test_minimax_visual_connectivity.py -q`: FAIL, 3 failed because MiniMax returned `402 insufficient_balance_error (1008)` for text, image and single-page calls.
  - After updating the MiniMax account/API key: `RUN_MINIMAX_CONNECTIVITY_TESTS=1 pytest tests/test_minimax_visual_connectivity.py -q`: PASS, 3 passed.
  - MiniMax `/models` probe with the configured key and base URL: PASS, HTTP 200 and `MiniMax-M3` listed.
  - `docker compose config --quiet`: PASS.
  - `docker compose up -d --build api worker`: PASS; API and worker healthy.
  - Runtime config check: API and worker both report `provider=minimax`, `base_url=https://api.minimax.chat/v1`, `model=MiniMax-M3`, key present; worker factory creates MiniMax provider and consumes `document,layout` queues.
- Known issues: `IQ-0006` resolved after the MiniMax account/API key update; real text, image and single-page visual parsing connectivity tests now pass.

## 2026-07-11 PDF Visual Parse V2 停止解析
- Status: COMPLETED
- Migration: none.
- Scope:
  - 新增 `POST /api/source-documents/parse-tasks/{task_id}/cancel`，仅管理员/车间管理员在当前租户和车间权限内可停止自己的 V2 解析任务。
  - `DocumentParseTask` 取消复用既有 `CANCELLED` 终态和 metadata，不新增状态表；保存 `cancel_requested=true`、`error_code=USER_CANCELLED` 和取消人/时间。
  - `PdfVisualParseV2Service` 在页间、重试退避、知识块组装和图片绑定前检查取消信号；正在等待模型响应时采用协作式退出，当前请求返回或超时后停止后续页面。
  - 出题任务资料列表返回 `active_parse_task`，V2 工作台刷新后可恢复进度卡和“停止解析”按钮。
  - 管理端 V2 解析页签新增“停止解析”按钮、二次确认和取消提示；不修改候选题发布、旧图片题 API、二选一限制或判分逻辑。
- Verification:
  - `python -m compileall apps/api/app apps/api/tests/test_pdf_visual_parse_v2.py`: PASS.
  - targeted Ruff: PASS.
  - `pytest tests/test_pdf_visual_parse_v2.py -q`: PASS, 16 passed.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
- Known issues: `IQ-0003` updated; V2 任务取消已完成，单页重试和 MinIO 孤儿对象巡检仍保留为后续生产增强。

## 2026-07-11 题库选题弹窗题型展示补全
- Status: COMPLETED
- Migration: none.
- Scope:
  - 题库组卷和草稿追加弹窗将 IMAGE_TO_TEXT 正式题显示为“图片单选题”，普通 `single_choice` 显示为“单选题”。
  - 题型筛选新增“全部单选题 / 普通单选题 / 图片单选题”，前端按正式题动态图片字段过滤，不改变后端 `single_choice` 语义。
  - 试卷编辑左侧题目列表同步显示图片单选题标签。
  - 题库选题弹窗不再强制只拉取已发布题；草稿试卷可从当前车间题库选择草稿图片题，后续仍走试卷提交审核/发布流程。
  - 对缺少显式图片元数据但题干以“根据图片/看图”等开头的 `single_choice` 题目增加前端兜底识别，避免现场历史图片题仍显示为普通单选。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - targeted backend paper-picker regression: PASS, 2 passed.
  - targeted Ruff: PASS.
- Known issues: no new open issue.
## 2026-07-11 从当前题库人工选题组卷
- Status: COMPLETED
- Migration: none.
- Scope:
  - 试卷管理页新增“从题库组卷”入口，可按车间、题型和题干搜索已发布正式题，勾选后创建草稿试卷。
  - 试卷草稿编辑页新增“从题库添加”入口，可继续从当前车间题库追加未入卷题目。
  - 新增 `POST /api/paper-versions/{version_id}/questions`，仅草稿试卷可追加题目，追加时复用正式题当前版本和 `question_snapshot_with_image()`，因此 IMAGE_TO_TEXT 图片题快照与预览链路保持一致。
  - 后端追加接口校验题目存在、已发布、车间权限、重复题目和重复排序；不修改候选题发布、判分或旧图片题 API。
- Verification:
  - `python -m compileall app tests/test_workshop_training_flow.py`: PASS.
  - targeted Ruff: PASS.
  - `pytest tests/test_workshop_training_flow.py::test_add_published_question_to_draft_paper -q`: PASS, 1 passed.
  - paper/image regression: PASS, 2 passed.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue.

## 2026-07-11 知识块候选题校验误判与修复路由修正
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - `CORRECT_OPTION_LENGTH_BIAS` 会拒绝正确操作步骤比干扰项更长的有效题目。
  - `ANSWER_NOT_GROUNDED` 使用正向文本相似度判断，无法正确处理“下列哪项不属于”类反向题。
  - 知识块候选题点击修复或重新校验时误入 Phase 3 考点校验器，因 `knowledge_point_ids=[]` 被错误标记为 `KNOWLEDGE_POINT_BINDING_INVALID` 和 `SOURCE_EVIDENCE_MISSING`。
- Scope:
  - 从知识块候选题校验器删除 `CORRECT_OPTION_LENGTH_BIAS` 和 `ANSWER_NOT_GROUNDED` 两项要求，其余来源、确认状态、选项数量、唯一答案和弱干扰项规则保持不变。
  - 根据 `model_metadata.source=document_knowledge_blocks` 将知识块候选题的修复和重新校验路由回 `KnowledgeBlockCandidateValidationService`。
  - IMAGE_TO_TEXT 图片候选题与普通考点候选题继续使用原有校验链路。
- Verification:
  - knowledge block and Phase 3 regression: 43 passed.
  - image candidate/publish regression: 13 passed.
  - targeted Ruff and compileall: PASS.
- Known issues: no new open issue.

## 2026-07-11 PDF Visual Parse V2 重试降级透传修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - `PdfVisualParseV2Service.parse_page_with_retry()` 维护外层 attempt，但 facade 和Minimax M3 Provider 每次都按 attempt 1 构造请求，导致重试没有降低图片、token、prompt 和 read timeout。
  - Provider 单次 metadata 会覆盖任务侧观测字段，现场发生两次 90 秒超时但仅保存一次 attempt。
- Scope:
  - `attempt/max_attempts` 从编排层传入 `VisualPageUnderstandingService`、Mock Provider 和Minimax M3 Provider；Provider SDK 保持单次调用，不自行重试。
  - 默认两档为 1400/75/1536/90 秒与 1100/70/1024/75 秒，第二档视觉块/知识块上限约缩减 40%。
  - 默认总尝试数改为 2，退避 15 秒；四页最坏模型等待 720 秒，低于 Celery 900/1200 秒限制。
  - 外层累计 `attempt_history`，保存尺寸、bytes、质量、token、timeout、时间和错误码，并据此计算 retry/timeout 统计。
  - 软删除资料或所属任务不可用时快速写 `CANCELLED + SOURCE_DOCUMENT_UNAVAILABLE`，不调用 Provider。
- Verification:
  - First targeted run: 24 passed, 4 failed; failures were legacy assertions for provider-internal retry and three attempts. Tests were migrated to the new outer two-attempt contract without removing coverage.
  - `python -m compileall app tests`: PASS.
  - targeted Ruff: PASS.
  - related regression: 41 passed.
  - final core retry suite (`pytest tests/test_model_providers.py tests/test_pdf_visual_parse_v2.py tests/test_visual_parse_config.py -q`): 31 passed.
  - `docker compose config --quiet`: PASS.
  - six-container runtime verified: max attempts 2, retry delays `[15]`, max tokens 1536, read timeout 90s, Celery limits 900/1200s, page concurrency 1.
- Known issues: no new open issue. `IQ-0004` still tracks repeated real-provider acceptance after deployment.

## 2026-07-11 混合组卷数量与题干对外表述修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 混合组卷此前只有一个总题量，无法表达“普通文字题 N 道、图片题 M 道”，只能按当前候选顺序截取。
  - 模型提示词允许生成“根据知识块”等内部流水线表述，并且历史候选题发布后已复制到正式题、题目版本和试卷快照，单纯修改页面显示会造成多处数据不一致。
- Scope:
  - 混合、图片、文字三种组卷模式分别使用普通题数量和图片题数量；实际预览与提交题目严格按两个数量组合。
  - 新生成题目在 provider 提示词和候选入库边界同时禁止/清理“根据知识块、基于资料”等内部过程措辞。
  - 候选题批准前再次规范题干，防止旧待审题继续带内部措辞入库。
  - 工作台增加显式“规范题干表述”操作，在用户确认后同步候选题、正式题、题目版本和既有试卷快照，保留答案、选项和来源证据，并写审计日志。
- Verification:
  - `pytest -q apps/api/tests/test_question_stem_normalization.py`: PASS, 6 passed.
  - 组合回归：15 passed, 1 skipped, 3 failed；失败均为旧 PDF 夹具调用真实Minimax M3后无 PASS/WARNING 知识块，与本次逻辑无关，真实日志已保留。
  - targeted Ruff and compileall: PASS.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - `docker compose build api admin-web` and `docker compose up -d --no-deps api admin-web`: PASS; API healthy, admin HTTP 200, normalization endpoint present in runtime OpenAPI.
- Known issues: no new open issue; provider-dependent legacy fixture failures are recorded as environment verification evidence, not marked passed.
- Commit: `41ae314 fix: separate paper counts and normalize question stems`.

## 2026-07-11 图片题重复调用提示与前端路由恢复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 现场图片题生成返回 `skippedDuplicate=4`、`skippedInsufficientDistractors=0`，表示 4 个图片绑定均已有候选题；旧提示把正常幂等跳过混入“未生成”警告。
  - 截图仍显示旧版按钮文案，而当前构建已使用新文案；多次容器更新后，已打开页面继续引用旧哈希懒加载模块，点击“题库”时无法完成动态路由加载。
- Scope:
  - 当全部跳过项均为已存在候选题时显示普通信息，明确引导审核现有图片题；真实缺绑定、缺知识块或干扰项不足仍显示警告。
  - Vue Router 捕获旧动态模块加载错误，对目标路由执行一次自动整页刷新恢复。
  - Nginx 对 `index.html` 禁止缓存，对哈希 assets 使用 immutable 缓存，缺失 assets 返回 404 而不是 SPA HTML。
- Verification:
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
  - `docker compose config --quiet`: PASS.
  - rebuilt `admin-web`: PASS; container running.
  - runtime headers: `index.html` returns `no-cache, no-store`; current hashed asset returns `immutable`; obsolete asset returns HTTP 404.
- Known issues: no new open issue.
- Commit: `4e0b971 fix: recover admin navigation after frontend updates`.

## 2026-07-11 图片题审批与组卷数量修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - 现场 4 道 `IMAGE_TO_TEXT` 候选题使用相同通用题干但分别绑定不同图片，重复检测仅比较题干，导致四题互相命中 `EXACT_DUPLICATE`；审计日志记录两次批量批准均为 `successCount=0, failedCount=4`。
  - 现场有 9 条已发布候选记录，按来源去重后工作台应提供 8 道组卷题；从图片题空集合切回混合题时，`questionCount` 被保留为 1，且页面把当前截取数量误标为可组卷总数。
- Scope:
  - 重复检测区分文字题与图片题；图片题进一步按源图片资产（缺失时按绑定）区分。不同图片可复用通用看图题干，同一图片的真实重复仍执行原规则。
  - 批量批准、入库和驳回提示同时展示成功数、失败数及去重后的失败原因，不再把 `0/4` 显示成成功提示。
  - 组卷模式切换时按当前可用题重置题量；异步从 0 变为有题时恢复合理默认值，并分别显示可组卷总数和当前题量。
- Verification:
  - `pytest tests/test_publish_image_candidate.py tests/test_phase4_review_publish_coverage.py tests/test_generate_image_candidates_from_assets.py -q`: 22 passed, 1 skipped.
  - targeted Ruff: PASS.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue.
- Commit: `96d5f86 fix: approve distinct image questions and restore paper counts`.

## 2026-07-11 V2 工作台图片题独立入口
- Status: COMPLETED
- Migration: none.
- Root cause:
  - 后端已支持 `generate-image-candidates-from-assets` 和 `IMAGE_TO_TEXT` 正式题，但工作台只按 `single_choice` 展示组卷类型。
  - 候选题列表此前仅按知识块折叠，同一知识块的普通文字题会遮蔽图片题，图片题入口也没有按图片绑定精确传参。
  - 现场任务的 4 条图片绑定全部为 `PENDING_REVIEW`，而当前工作台没有提供图片绑定确认入口，导致“生成图片题”一直禁用。
- Scope:
  - 候选题闸门增加醒目的“生成图片题”按钮，仅使用已确认且尚未生成的图片绑定。
  - 普通文字题按知识块去重，图片题按图片绑定 ID 去重；同一知识块允许同时生成一条文字题和一条图片题。
  - 试卷预览增加“混合单选题 / 图片单选题 / 普通文字题”独立按钮和数量，图片题仍复用现有四选单选判分。
  - 图片题组卷只选 `IMAGE_TO_TEXT` 已入库题，并保留题干图片预览与图片题分组名称。
  - 知识块闸门展示绑定图片、审核状态、置信度及确认/驳回操作；候选题页显示待确认数量，点击生成可在明确确认后批量确认绑定并继续生成。
- Verification:
  - `pytest tests/test_generate_image_candidates_from_assets.py tests/test_publish_image_candidate.py -q`: 12 passed.
  - `pytest tests/test_visual_image_knowledge_binding.py tests/test_generate_image_candidates_from_assets.py -q`: 17 passed.
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only.
- Known issues: no new open issue; `IQ-0005` remains limited to Word/PDF export image embedding.
- Commit: `192a31e feat: expose image question workflow in V2 workbench`.
- Follow-up: `c824599 fix: unblock image question generation review`.

## 2026-07-10 V2 工作台轮询与候选题幂等修复
- Status: COMPLETED
- Migration: none.
- Root cause evidence:
  - Recent real parse tasks completed as 3/4-page partial success in about 114, 191 and 211 seconds; the workbench stopped polling after 180 seconds, leaving the last response rendered as RUNNING even when the backend later completed.
  - Runtime `.env` still overrode `VISUAL_MODEL_MAX_RETRIES=2`; local runtime settings are now aligned with the requested timeout/retry defaults.
  - The affected task had 14 candidate history rows for 10 unique knowledge-block sources, with only 8 sources currently covered by a usable candidate. The UI sent all 10 confirmed blocks again on every generation click.
- Scope:
  - Extended workbench polling to the Celery hard-time-limit window and reused an existing active parse task for the same document.
  - Added visible `BINDING_IMAGES` progress before the optional image/knowledge model request.
  - Added backend knowledge-block candidate idempotency: covered sources are skipped, duplicate drafts from one provider response are ignored, and replaced failed/rejected attempts are soft-deleted.
  - Workbench candidate counts and rows are now collapsed by knowledge-block source; generation only sends uncovered confirmed blocks and paper preview deduplicates published questions by source.
- Verification:
  - `python -m compileall apps/api/app apps/api/tests`: PASS
  - targeted Ruff: PASS
  - related backend regression: 34 passed
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only
  - `docker compose up -d --build api worker admin-web`: PASS; rebuilt services are healthy.
  - API and worker effective settings: page concurrency 1, connect/read timeout 10/90 seconds, max retries 3, retry delays `[15,30,60]`, Celery soft/hard limits 900/1200 seconds.
  - API health: PASS; Celery worker inspect ping: one node online.
- Known issues: no new open issue.
- Commit: `ea55a5a fix: keep V2 parsing and candidate flow progressing`.

## 2026-07-10 PDF Visual Parse V2：Minimax M3限流可见状态修复
- Status: COMPLETED
- Migration: none.
- Scope:
  - Kept `parse_visual_document_v2` as one Celery task and made PDF visual page calls strictly serial.
  - Moved production page retry/backoff ownership to `PdfVisualParseV2Service.parse_page_with_retry()` so every 429, request timeout, and malformed model JSON wait writes persisted task progress metadata before sleeping.
  - Added 10s connect / 90s read request defaults, three total attempts with `15,30,60` retry delays, validation for visual parse limits, and 120 DPI / 1400 px / 75 JPEG / 2048-token defaults.
  - A permanent non-429 4xx response fails only its page; subsequent pages continue and already committed blocks are retained. All failed pages mark the overall parse task failed; mixed outcomes are `PARTIAL_SUCCEEDED` with failed page numbers.
  - The V2 progress panel now shows current stage, page, attempt, status message, and success/failure page counts, including partial-completion guidance.
- Verification:
  - `python -m compileall apps/api/app apps/api/tests`: PASS
  - `cd apps/api; ruff check app tests/test_pdf_visual_parse_v2.py tests/test_visual_parse_config.py tests/test_model_providers.py`: PASS
  - `cd apps/api; pytest tests/test_container_refactor.py tests/test_pdf_visual_parse_v2.py tests/test_model_providers.py tests/test_visual_parse_config.py -q`: 28 passed
  - `cd apps/admin; npm run build`: PASS, existing Rollup pure-comment and chunk-size warnings only
  - `docker compose config --quiet`: PASS
- Known issues:
  - No new open issue. `IQ-0004` remains a separate real-provider multi-run verification item.
- Commit: `ea92750 fix: report PDF visual parse retry progress`.

## 2026-07-10 Phase C3：IMAGE_TO_TEXT 正式发布、试卷快照与考试展示兼容
- Status: COMPLETED
- Migration: none.
- Scope:
  - Added `QuestionImageEvidenceService` to centralize IMAGE_TO_TEXT recognition, candidate evidence parsing, source image validation, stable formal image copy, trace payload construction, dynamic preview URL generation, and snapshot image fields.
  - `CandidatePublishService.publish()` now copies confirmed source image bytes to a stable `question-bank/{tenant_id}/questions/{question_id}/versions/{question_version_id}/media/{sha256}.{ext}` key before writing image evidence into `QuestionSourceTrace`.
  - `QuestionSourceTrace.evidence_snapshot_json` now stores the formal `questionImage.storageKey`, image mode, mime type, sha256, source image IDs, source knowledge block ID, page and bbox evidence. Presigned URLs are not persisted.
  - Knowledge-block trace creation now recognizes `sourceKnowledgeBlockId` / `source_knowledge_block_id` while keeping normal text knowledge-block candidates compatible.
  - Formal question APIs dynamically add `image_preview`, `imagePreview`, `source_image_url`, and `sourceImageUrl` from trace evidence.
  - `question_snapshot_with_image()` adds stable `question_image.storage_key` and `image_question_mode` to paper snapshots without saving temporary URLs.
  - Paper version detail and exam delivery dynamically add image URLs from stable snapshot keys; unsubmitted exam payloads still strip answers.
  - Admin question list/edit, paper version editor, exam answer and exam result pages display stem images through a shared `QuestionImagePreview` component.
  - Mini-program exam and report pages now also recognize `image_preview.image_url` / `imagePreview.imageUrl`, while preserving existing `source_image_url` handling.
  - `single_choice` answer shape and grading logic remain unchanged; `grading_service.py::grade_objective()` was not modified.
- Verification:
  - `python -m compileall apps/api/app`: PASS
  - `cd apps/api; ruff check app tests/test_publish_image_candidate.py`: PASS
  - `cd apps/api; pytest tests/test_publish_image_candidate.py -q`: 4 passed
  - `cd apps/api; pytest tests/test_generate_image_candidates_from_assets.py -q`: 7 passed
  - `cd apps/api; pytest tests/test_generate_from_knowledge_blocks.py -q`: 2 passed
  - `cd apps/api; pytest tests/test_visual_image_knowledge_binding.py -q`: 9 passed
  - `cd apps/api; pytest tests/test_source_document_image_assets.py -q`: 3 passed
  - `cd apps/api; pytest tests/test_pdf_visual_parse_v2.py -q`: 8 passed
  - Combined C3 regression: 33 passed
  - `cd apps/admin; npm run build`: PASS, existing Rollup pure-comment and chunk-size warnings only
  - `apps/mp` JavaScript syntax check via `node --check`: PASS
- Known issues:
  - `IQ-0005` records the deliberate C3 boundary: Word/PDF export does not yet embed IMAGE_TO_TEXT stem images. Future export work must read bytes from `question_image.storage_key`, not presigned URLs.
- Commit: pending final working tree review.

## 2026-07-10 容器重构：document-worker / layout-worker 分离
- Status: COMPLETED
- Migration: none.
- Scope:
  - Refactored `docker-compose.yml` with shared anchors and default role-based services: `api`, `document-worker`, `layout-worker`, `admin-web`, `postgres`, `redis`, `minio`.
  - Added independent `infra/docker/Dockerfile.layout-worker` for layout/OCR CPU fallback work and a `layout_model_cache` volume mounted at `/models`.
  - Kept legacy `worker` service behind the `legacy-worker` profile for old commands.
  - Added settings for Celery queues, worker concurrency, layout-worker mode, and `PDF_VISUAL_PARSE_EXECUTOR`.
  - Split Celery routing into `document` and `layout` queues; added `parse_visual_document_v2` task.
  - Changed `parse-v2` to use `background` executor by default and Docker `celery` executor via Compose.
  - Added `GET /api/admin/documents/layout-worker/health` with executor, queue, mode, concurrency and Celery diagnostics.
  - Updated `.env.example`, deployment guide, architecture doc, test report, acceptance matrix and known issues.
- Verification:
  - `python -m compileall apps/api/app`: PASS
  - `cd apps/api; ruff check app tests/test_container_refactor.py tests/test_pdf_visual_parse_v2.py`: PASS
  - `cd apps/api; pytest tests/test_container_refactor.py -q`: 2 passed
  - `cd apps/api; pytest tests/test_pdf_visual_parse_v2.py -q`: 8 passed
  - `cd apps/api; pytest tests/test_container_refactor.py tests/test_pdf_visual_parse_v2.py -q`: 10 passed
  - `docker compose config --quiet`: PASS
  - `docker compose build api document-worker layout-worker admin-web`: initially failed while `layout-worker` downloaded Debian packages from `deb.debian.org`; root cause was transient network timeout, not code compilation.
  - First repair: added apt download retry/timeout options in `infra/docker/Dockerfile.layout-worker`.
  - `docker compose build layout-worker`: PASS after first repair.
  - `docker compose up -d api document-worker layout-worker admin-web`: PASS
  - `docker compose ps`: PASS; `api`, `document-worker`, `layout-worker`, `postgres`, `redis`, `minio` healthy; `admin-web` running.
  - `Invoke-RestMethod http://localhost:8000/api/system/health`: PASS, `status=healthy`.
  - `docker compose exec -T document-worker celery -A app.worker.celery_app inspect ping`: PASS, `document-worker` and `layout-worker` pong.
  - `docker compose exec -T document-worker celery -A app.worker.celery_app inspect active_queues`: PASS, `document-worker` consumes `document`, `layout-worker` consumes `layout`.
  - `docker compose exec -T api alembic current`: PASS, `0028 (head)`.
- Known issues:
  - `IQ-0002` changed from `OPEN` to `PARTIALLY_RESOLVED`: independent layout-worker and layout queue are implemented; professional layout model remains future work.
- Commit: pending final working tree review.

## 2026-07-09 Phase B：基于标注页面图的图片资产与知识块绑定
- Status: COMPLETED
- Migration: `apps/api/alembic/versions/0028_source_document_image_references.py`
- Scope:
  - Added `source_document_image_references` for reviewable bindings between V2 embedded image assets/occurrences and `document_knowledge_blocks`.
  - Added image binding configuration defaults: `IMAGE_BINDING_MODE`, confidence thresholds, candidate limit, debug image options, model timeout and output token limit.
  - Added `ImageBindingCandidateService`, `AnnotatedPageImageService`, `VisualImageBindingProvider`, and `ImageKnowledgeBindingService`.
  - Added APIs for running/listing/confirming/rejecting image-knowledge bindings and manual binding creation.
  - Enhanced `GET /api/source-documents/{document_id}/knowledge-blocks` with `related_images` from the new reference table, not old `related_image_asset_id`.
  - `parse-v2` now records `image_reference_count` / `image_binding_status` metadata after knowledge block assembly; binding failure is recorded as metadata and does not fail the whole parse.
  - Management V2 page now shows an "自动绑定知识块" action and per-knowledge-block related image thumbnails with confirm/reject controls.
  - No image candidates or formal questions are generated in this phase; old image-question API remains absent; `option_count=2` remains rejected.
- Verification:
  - `python -m compileall apps/api/app`: PASS
  - `cd apps/api; ruff check app tests/test_visual_image_knowledge_binding.py alembic/versions/0028_source_document_image_references.py`: PASS
  - `cd apps/api; pytest tests/test_source_document_image_assets.py -q`: 3 passed
  - `cd apps/api; pytest tests/test_visual_image_knowledge_binding.py -q`: 9 passed
  - `cd apps/api; pytest tests/test_pdf_visual_parse_v2.py -q`: 8 passed
  - `cd apps/api; pytest tests/test_generate_from_knowledge_blocks.py -q`: 2 passed
  - Combined related pytest: 22 passed
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only
  - Old-chain scan: PASS, only docs/history, protective `option_count=2` tests, old API 404 tests, and current option_count=4 logic matched.
- Commit: not created in this turn because the worktree already contains unrelated uncommitted changes from previous UI/task work, including files also touched by this phase. Suggested message: `feat: bind source document images with annotated visual model`.

## 2026-07-08 PDF Visual Parse V2 Doubao timeout hardening
- Status: COMPLETED_WITH_PARTIAL_REAL_ACCEPTANCE
- Migration: none.
- Scope:
  - Added split visual model timeout settings: connect/write/read/pool, retry backoff, page concurrency, max output tokens.
  - Changed V2 page rendering to compressed JPEG using `PDF_VISUAL_RENDER_DPI`, `PDF_VISUAL_IMAGE_MAX_SIDE`, `PDF_VISUAL_IMAGE_FORMAT`, and `PDF_VISUAL_IMAGE_QUALITY`.
  - Doubao visual provider now sends rendered page images as multimodal `image_url` payloads, uses split `httpx.Timeout`, and records per-attempt observability metadata.
  - Retry attempts progressively reduce image max side/quality and reduce prompt/output budget on later attempts.
  - `PdfVisualParseV2Service` now guards page model calls with `asyncio.Semaphore` and records `success_page_count`, `failed_page_count`, `retry_count`, and `provider_timeout_count`.
  - Failed pages still create `FAILED` visual blocks; no fallback and no false success pages.
  - Old binary choice and old image question chains remain removed; `option_count=2` remains rejected.
- Verification:
  - `python -m compileall apps/api/app`: PASS
  - `cd apps/api; ruff check app tests alembic`: PASS
  - `cd apps/api; pytest -q`: 150 passed, 1 skipped
  - `cd apps/admin; npm run build`: PASS, existing Rollup/chunk warnings only
  - Old-chain scan: PASS, only docs/history and protective `option_count=2` tests matched
- Real A28 run:
  - First pre-prompt-tightening run reproduced page 2 `ReadTimeout` after three 180s attempts, while pages 1 and 3 produced DETECTED visual blocks.
  - After prompt/output tightening, one full A28 run completed with 4/4 successful pages, 19 visual blocks, 16 knowledge blocks, 0 failed pages, 0 provider timeouts.
  - Rendered JPEG sizes were about 60KB to 302KB per page, below the 1.5MB target.
  - Three consecutive real A28 runs were not completed in this turn because one full real Doubao run takes about 6-7 minutes; an earlier 3-run script exceeded the tool timeout before the final fix.
## 2026-07-07 PDF Visual Parse V2 Phase 4：真实模型 Provider 接入与质量验收

- 状态：COMPLETED
- 提交：本阶段提交
- 迁移：无新增 Alembic 迁移
- 完成内容：
  - 新增 `apps/api/app/services/model_providers/`，包含 provider 抽象、mock provider、Doubao visual adapter、DeepSeek question/review adapter 和 factory。
  - 新增配置项 `VISUAL_MODEL_*`、`QUESTION_MODEL_*`、`REVIEW_MODEL_*`，默认全部为 `mock`，真实 provider 需要显式配置 base url 和 API key。
  - `VisualPageUnderstandingService` 改为 provider facade，mock 继续可用；Doubao adapter 负责 JSON 解析、schema 校验、bbox 归一化校验和空文本拒绝，不直接生成题。
  - `KnowledgeBlockCandidateGenerationService` 改为通过 question provider 生成四选候选题；默认 mock，配置 DeepSeek 后走 DeepSeek adapter；仍只读取 `CONFIRMED document_knowledge_blocks`，只写 `generated_question_candidates`。
  - 强化 knowledge block 候选题校验：四选项、题干非空、选项长度、重复、弱干扰项、题干泄露答案、source_knowledge_block_ids 和 CONFIRMED 来源约束。
  - provider 失败、非法 JSON 或截断 JSON 进入失败候选题/失败分支，并写入 `validation_result` / `model_metadata`。
  - 未恢复旧二选一、旧图片题 API 或旧图片审核页面；`option_count=2` / `optionCount=2` 继续拒绝。
- 真实测试结果：
  - `python -m compileall apps/api/app`：PASS
  - `cd apps/api; ruff check app tests alembic`：PASS
  - `cd apps/api; pytest -q tests/test_model_providers.py tests/test_pdf_visual_parse_v2.py tests/test_knowledge_block_cleaning.py tests/test_generate_from_knowledge_blocks.py tests/test_question_source_trace_publish.py tests/test_phase4_review_publish_coverage.py`：25 passed, 1 skipped
  - `cd apps/api; pytest -q`：144 passed, 1 skipped
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
  - 旧链路防复活扫描：PASS，仅命中文档历史、保护性测试和 `option_count=4` 普通候选题逻辑；未发现旧服务 import、旧图片题 API 注册或二选一成功生成逻辑
- 已知问题：本次未新增开放已知问题。管理端本轮未强行修改 V2 表格，provider/model/prompt/failure 已写入后端 metadata，后续可在 UI 中稳定展示。
## 2026-07-06 PDF Visual Parse V2 Phase 3：正式题发布追溯与证据链闭环

- 状态：COMPLETED
- 提交：本阶段提交
- 迁移：`apps/api/alembic/versions/0025_question_source_traces.py`
- 完成内容：
  - 新增 `question_source_traces`，保存正式题 / 题目版本 / 候选题 / knowledge block / visual blocks / source document / PDF 页码与 bbox 的发布时证据快照。
  - 新增 `QuestionSourceTrace` 模型并加入模型导出，测试环境 `Base.metadata.create_all` 可建表。
  - 改造 `CandidateReviewService`：knowledge block 来源候选题在批准时校验知识块必须属于当前任务资料、当前租户且为 `CONFIRMED`。
  - 改造 `CandidatePublishService`：候选题发布为正式题后，若来源为 `document_knowledge_blocks`，同步写入 `question_source_traces`；无来源或旧手工题不强制创建 trace。
  - 新增 `GET /api/questions/{question_id}/source-traces`，返回 trace.source_kind、candidate_id、source_document_id、source_page、knowledge_block_id、visual_block_ids、source_text、source_locator、evidence_snapshot。
  - 管理端题目编辑页新增“来源证据”，可查看 source_document_id、source_page、source_text、knowledge_block 快照、visual block IDs 与 bbox 信息。
  - 未接入真实多模态 API；未要求 API Key；未恢复旧图片题 API、旧图片审核页面或旧二选一生成。
- 真实测试结果：
  - `python -m compileall apps/api/app`：PASS
  - `cd apps/api; ruff check app tests alembic`：PASS
  - `cd apps/api; pytest -q tests/test_question_source_trace_publish.py tests/test_generate_from_knowledge_blocks.py tests/test_phase4_review_publish_coverage.py`：12 passed, 1 skipped
  - `cd apps/api; pytest -q`：137 passed, 1 skipped
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
  - `cd apps/api; alembic upgrade head`：PASS，已执行 `0024 -> 0025`
  - 旧链路防复活扫描：PASS，仅命中文档历史、保护性测试和 `option_count=4` 普通候选题逻辑；未发现旧服务 import、旧图片题 API 注册或二选一成功生成逻辑
- 已知问题：本次未新增开放已知问题。

## 2026-07-06 PDF Visual Parse V2 Phase 2：知识块清洗与四选候选题生成闭环

- 状态：COMPLETED
- 提交：本阶段提交
- 迁移：`apps/api/alembic/versions/0024_knowledge_block_quality_fields.py`
- 完成内容：
  - `document_knowledge_blocks` 新增 `quality_status`、`quality_issues_json`、`normalized_key`、`cleaned_at`。
  - 新增 `KnowledgeBlockCleaningService`，支持噪声识别、同页相邻标准块合并、字段补全、重复知识块禁用、质量状态与质量问题生成。
  - `GET /api/source-documents/{document_id}/knowledge-blocks` 支持 `quality_status`、`has_warning`、`missing_standard` 筛选。
  - 新增 `POST /api/source-documents/{document_id}/knowledge-blocks/clean` 重新执行清洗。
  - 新增 `POST /api/source-documents/{document_id}/knowledge-blocks/batch-disable` 批量禁用知识块。
  - 新增 `KnowledgeBlockCandidateGenerationService`，仅从当前任务资料下 `CONFIRMED` 的 `document_knowledge_blocks` 生成 `option_count=4` 的普通候选题。
  - 新增 `POST /api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks`，生成结果只写 `generated_question_candidates`，最高状态 `PENDING_REVIEW`，不写正式题库。
  - 新增 `WeakQuestionValidator`、`SourceGroundingValidator`、`OptionQualityValidator`、`KnowledgeBlockGroundingValidator`，拦截弱干扰项、选项复制题干、选项过短、来源缺失、选项类型不一致、题干泄露答案和缺少辨析价值。
  - 管理端视觉解析 V2 页签新增质量状态、质量问题展示，支持质量筛选、清洗、批量确认、批量禁用、来源页高亮和基于已确认知识块生成四选候选题。
  - 未恢复旧图片题 API、旧图片审核页面、旧二选一生成；`optionCount=2` / `option_count=2` 继续拒绝。
- 真实测试结果：
  - `python -m compileall apps/api/app`：PASS
  - `cd apps/api; ruff check app tests alembic`：PASS
  - `cd apps/api; pytest -q tests/test_knowledge_block_cleaning.py tests/test_generate_from_knowledge_blocks.py tests/test_pdf_visual_parse_v2.py`：8 passed
  - `cd apps/api; pytest -q`：134 passed, 1 skipped
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
  - `cd apps/api; alembic upgrade head`：PASS，当前 `0024 (head)`
- 已知问题：本次未新增开放已知问题。

## 2026-07-06 PDF 视觉解析 V2 基础链路

- 状态：COMPLETED
- 提交：本阶段提交
- 迁移：`apps/api/alembic/versions/0023_pdf_visual_parse_v2_blocks.py`
- 完成内容：
  - 新增 `document_visual_blocks`，保存 PDF 页面视觉结构块、bbox、置信度、标签和原始模型输出。
  - 新增 `document_knowledge_blocks`，从视觉结构块组装待审核知识块，默认 `PENDING_REVIEW`，不自动确认。
  - 新增 `PdfPageRenderService`，复用现有对象存储，将 PDF 页面渲染为页面预览图并回写 `document_pages`。
  - 新增 `VisualPageUnderstandingService`，提供可测试的 mock 视觉理解输出和 JSON schema 校验，失败时生成 `FAILED` 视觉块。
  - 新增 `KnowledgeBlockAssemblerService`，将标题、图片说明、标准文本等视觉块组装为可人工确认的结构化知识块。
  - 新增 `PdfVisualParseV2Service` 编排：页面渲染 -> 视觉理解 -> 视觉块入库 -> 知识块组装 -> 待审核。
  - 新增 `POST /api/source-documents/{document_id}/parse-v2`、`GET /api/source-documents/{document_id}/visual-blocks`、`GET /api/source-documents/{document_id}/knowledge-blocks`、`POST /api/source-documents/{document_id}/knowledge-blocks/batch-confirm`、`PATCH /api/knowledge-blocks/{block_id}`。
  - 管理端 AI 出题页面新增“视觉解析 V2”入口、页面预览、Visual Blocks 列表、知识块列表、确认和编辑能力。
  - V2 解析链路不写入 `generated_question_candidates`、`questions`、`question_versions`、`paper_questions`。
  - 未恢复旧图片题生成、旧图片候选题入口、旧二选一生成链路；`optionCount=2` 继续返回 422。
- 真实测试结果：
  - `python -m compileall apps/api/app`：PASS
  - `cd apps/api; ruff check app tests alembic`：PASS
  - `cd apps/api; pytest -q tests/test_pdf_visual_parse_v2.py`：4 passed
  - `cd apps/api; pytest -q tests/test_phase2_document_knowledge.py tests/test_phase3_question_generation_validation.py tests/test_phase4_review_publish_coverage.py`：46 passed, 1 skipped
  - `cd apps/api; pytest -q`：130 passed, 1 skipped
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
- 已知问题：本次未新增开放已知问题。

## 2026-07-06 旧二选一题与旧图片题链路清洗

- 状态：COMPLETED
- 提交：本次清洗提交
- 完成内容：
  - 删除旧 `ChoiceQuestionPipelineService`、旧图片候选题/图片题生成服务和相关测试。
  - 移除旧图片题 API、旧媒体资产上传 API、旧图片审核前端入口和路由注册。
  - 普通候选题生成保留为 4 选项候选题链路，`optionCount=2` 返回明确 422，不恢复旧二选一。
  - 修复候选题结构重建中遗留的 2 选项回退，统一重建 4 选项。
  - 保留资料上传、解析、考点库、候选题审核发布和正式题库入库基础能力。
  - 不新增破坏性数据库迁移；`DocumentImageAsset`、`DocumentPageExtraction`、`QuestionCandidateMediaLink` 等基础模型暂保留以维持模型/迁移兼容。
- 真实测试结果：
  - `python -m compileall apps/api/app`：PASS
  - `cd apps/api; pytest -q`：126 passed, 1 skipped
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 chunk size 与 Rollup 注释警告
- 已知问题：本次未新增开放已知问题。

更新时间：2026-07-01

## 当前状态

- 当前阶段：第一阶段现有功能冻结与兼容改造已完成
- 当前阶段文件：`docs/phase1-existing-system-audit.md`、`docs/phase1-delivery-report.md`
- 总体状态：COMPLETED_WITH_KNOWN_ISSUES
- 当前分支：`feat/v1.0-full-delivery`
- 最近已完成阶段：阶段 5 生产加固与完整回归
- 当前负责人：Codex

## 2026-07-01 第一阶段兼容改造

- 状态：COMPLETED
- 迁移：`apps/api/alembic/versions/0017_document_ai_task_candidates.py`
- 审计文档：`docs/phase1-existing-system-audit.md`
- 交付文档：`docs/phase1-delivery-report.md`
- 完成内容：
  - 复用 `questions.source`，将历史 `manual` 映射为 `MANUAL`，历史 `ai/ai_image` 映射为 `LEGACY_AI`，预留 `DOCUMENT_AI`。
  - 扩展 `question_generation_tasks`，新增候选题计数和 `metadata`，创建任务默认 `PENDING`，不触发模型调用。
  - 新增独立 `generated_question_candidates` 表，候选题不进入正式题库、组卷、考试或成绩统计。
  - 新增任务创建、列表、详情、候选题列表和候选题详情接口。
  - 管理端 `AI 出题` 页面新增任务列表、创建空任务、详情和候选题列表；保留旧版资料生成入口。
- 真实测试结果：
  - `cd apps/api; pytest -q tests/test_question.py tests/test_phase1_ai_generation_tasks.py`：12 passed
  - `cd apps/api; pytest -q`：86 passed
  - `docker compose exec -T api pytest -q`：86 passed
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `docker compose exec -T api ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 chunk size 警告
  - 小程序 JS 语法检查：PASS
  - `docker compose up -d --build api worker admin-web`：PASS
  - Alembic 当前库、回滚再升级、空库迁移、旧数据兼容升级：PASS，当前 `0017 (head)`
- 本阶段未新增开放已知问题。
## 2026-07-05 图片选择题候选生成 MVP 增量

- 状态：COMPLETED
- 迁移：`apps/api/alembic/versions/0022_image_candidate_media_links.py`
- 提交：
  - `59904ce feat: 增加图片候选题关联基础`
  - `522a1de feat: 增加图片候选题生成校验`
  - `fcee2be feat: 展示图片候选题审核信息`
- 完成内容：
  - 复用既有 `document_image_assets` 作为图片资产主表，新增 `visual_summary`、`quality_score`、`ocr_text` 字段。
  - 新增 `document_image_regions` 预留图片区域能力；新增 `question_candidate_media_links` 保存候选题与图片、视觉证据、标准依据的关联。
  - 新增 `POST /api/system/ai-config/probe-vision`，通过真实多模态请求判断当前 OpenAI-Compatible API 是否具备识图能力；Mock 或探测失败时明确返回不支持。
  - 新增 `POST /api/media-assets/upload`、`PUT /api/media-assets/{id}/visual-summary`、`POST /api/question-candidates/generate/image`。
  - 新增 `ImageFactCard`、图片题 Prompt、`ImageQuestionHardValidator` 与图片候选题生成服务；题型使用 `IMAGE_SINGLE_CHOICE`，生成结果只进入 `generated_question_candidates`。
  - 图片题硬校验覆盖图片绑定、题干图片依赖词、视觉证据、标准依据、ABCD 四选项、选项同质、弱干扰项、答案泄露和伪图片题。
  - 候选题列表和详情新增 `mediaLinks`，管理端候选题审核页可上传图片、填写视觉描述/标准依据、探测识图能力、生成图片候选题，并展示图片预览、视觉证据和标准依据。
  - 图片候选题发布时兼容现有客观题判分结构，同时保存正式题图片来源字段；未通过审核前不进入正式题库。
- 真实测试结果：
  - `cd apps/api; pytest -q tests/test_image_question_candidates.py`：11 passed
  - `cd apps/api; pytest -q tests/test_phase3_question_generation_validation.py tests/test_phase4_review_publish_coverage.py tests/test_image_question_candidates.py`：51 passed, 1 skipped
  - `cd apps/api; pytest -q tests/test_phase1_ai_generation_tasks.py tests/test_phase2_document_knowledge.py tests/test_phase3_question_generation_validation.py tests/test_phase4_review_publish_coverage.py tests/test_image_question_candidates.py tests/test_ai_config.py tests/test_ai_gateway.py`：69 passed, 1 skipped
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
- 说明：
  - 当前 API 若未通过识图探测，图片题生成要求管理员填写 `visualSummary`，不伪造图片识别结果。
  - 本次未新增开放已知问题。

## 阶段状态

| 阶段 | 名称 | 状态 | 提交 | 测试结果 |
|---:|---|---|---|---|
| 0 | 基线审计 | COMPLETED_WITH_KNOWN_ISSUES | `57c9664` | 后端 59 passed；ruff 通过；管理端构建通过；小程序 JS 语法检查通过 |
| 1 | 通道 A | COMPLETED | `4e47a40` | 后端 62 passed；ruff 通过；PostgreSQL 当前库与空库迁移到 `0015 (head)`；A28 前 4 页抽样通过 |
| 2 | 审核工作台 | COMPLETED | `ad86492` | 后端 64 passed；ruff 通过；管理端构建通过；API 健康检查通过 |
| 3 | AI 图片题 | COMPLETED | `ea81b9d` | 后端 66 passed；ruff 通过；Alembic `0016 (head)`；管理端构建通过；小程序 JS 检查通过 |
| 4 | 通道 B 与 OCR | COMPLETED_WITH_KNOWN_ISSUES | 本阶段提交 | 通道 B CPU fallback 已完成；独立 layout-worker 未完成，见 `IQ-0002` |
| 5 | 生产加固 | COMPLETED_WITH_KNOWN_ISSUES | 本阶段提交 | 后端 68 passed；ruff 通过；管理端构建通过；小程序 JS 检查通过；Docker 服务健康 |

## 阶段 4/5 已完成内容

- 通道 B 页面级 fallback：
  - A 成功页优先保留 `CHANNEL_A`；
  - 整页扫描/扁平页在 A 无有效局部图时进入 `CHANNEL_B`；
  - 纯空白页或无可用视觉内容标记 `EMPTY`；
  - 页面异常标记 `FAILED`，不阻断其他页。
- 新增 CPU fallback 版面检测：
  - 按配置 DPI 渲染页面；
  - 检测非白主要区域；
  - 裁剪 raw JPEG；
  - 生成 context PNG 和 thumbnail JPEG；
  - 写入统一 `document_image_assets`，`extraction_method=LAYOUT_DETECTION`。
- OCR fallback：
  - 无文本层页面使用 Tesseract OCR；
  - OCR 文本拆分为 `section_title` 和 `nearby_text`；
  - OCR 警告与置信度写入 `model_metadata`。
- 生产保护：
  - `DOCUMENT_IMAGE_RENDER_DPI`
  - `DOCUMENT_IMAGE_MAX_PAGES`
  - `DOCUMENT_IMAGE_MAX_PIXELS`
  - 损坏 PDF 上传入口校验；
  - 加密 PDF 提取拒绝；
  - 页面渲染像素限制；
  - 任务摘要增加 `route_counts` 与 `approved_image_count`。
- 新增健康接口：
  - `GET /api/admin/documents/layout-worker/health`
  - 当前明确返回 `mode=cpu-fallback`、`worker=shared-worker`。
- 新增文档：
  - `docs/图片题系统总体架构.md`
  - `docs/图片题系统部署指南.md`
  - `docs/图片题系统故障排查.md`
  - `docs/图片题系统测试报告.md`
  - `docs/图片题系统交付报告.md`

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Docker 构建 | `docker compose up -d --build api worker admin-web` | PASS | API、worker、admin-web 镜像重建成功 |
| Docker 状态 | `docker compose ps` | PASS | api、worker、admin-web、postgres、minio、redis 均运行；postgres/minio/redis healthy |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy` |
| Alembic 当前版本 | `docker compose exec -T api alembic current` | PASS | `0016 (head)` |
| Alembic heads | `docker compose exec -T api alembic heads` | PASS | `0016 (head)` |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `68 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| 管理端构建 | `cd apps/admin && npm run build` | PASS | Vite 构建通过；存在既有 chunk size 警告 |
| 小程序 JS 检查 | `Get-ChildItem -Path apps/mp -Recurse -Filter *.js \| ForEach-Object { node --check $_.FullName }` | PASS | 无语法错误 |

## 已知限制

- `IQ-0001`：旧学习/阅卷接口仍引用已清理旧表，图片题主链路不依赖。
- `IQ-0002`：通道 B 当前为 CPU fallback，共享现有 API/worker 镜像，尚非独立 layout-worker。
- `IQ-0003`：任务取消、单页重试和 MinIO 孤儿对象巡检未完整实现。

## 2026-07-01 第二阶段：文档解析与原子考点库

- 状态：COMPLETED
- 迁移：`apps/api/alembic/versions/0018_document_parsing_knowledge_points.py`
- 设计文档：`docs/phase2-document-knowledge-design.md`
- 交付文档：`docs/phase2-delivery-report.md`
- 完成内容：
  - 新增 `source_documents`、`document_pages`、`document_regions`、`document_knowledge_points`。
  - 新增任务资料上传、解析、页面查询、考点提取、考点列表/详情/修改/确认/禁用/删除/拆分/合并接口。
  - PDF 使用 PyMuPDF 直接提取文本块和内嵌图片，并渲染页面图片作为低文本密度兜底通道。
  - DOCX 解析段落、表格和内嵌图片；图片资料作为单页整图保存，不伪造 OCR 文本。
  - 管理端 `AI 出题任务` 详情增加资料、解析结果、考点库页签。
  - 本阶段未生成正式题目，未创建候选题，未修改判题和考试快照。
- 真实测试结果：
  - `cd apps/api; pytest -q tests/test_phase2_document_knowledge.py tests/test_phase1_ai_generation_tasks.py`：8 passed
  - `cd apps/api; pytest -q`：89 passed
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 chunk size 警告
  - 小程序 JS 检查：PASS
  - `docker compose up -d --build api worker admin-web`：PASS
  - `docker compose exec -T api pytest -q`：89 passed
  - `docker compose exec -T api ruff check app tests alembic`：All checks passed
  - `docker compose exec -T api alembic current`：`0018 (head)`
  - 临时库空库升级、`0018 -> 0017` 降级、再升级到 `0018`：PASS
- 本阶段未新增开放已知问题。

## 2026-07-01 第三阶段：规范化候选题生成与自动校验
- 状态：COMPLETED
- 迁移：`apps/api/alembic/versions/0019_candidate_generation_validation.py`
- 设计文档：`docs/phase3-question-generation-validation-design.md`
- 交付文档：`docs/phase3-delivery-report.md`
- 完成内容：
  - 新增 `generated_question_candidates` 的生成快照、来源依据、模型元数据、提示词版本、生成时间和校验时间字段。
  - 新增候选题生成、硬规则校验、语义审核、定向修复和统计聚合服务。
  - 新增 `POST /api/question-generation-tasks/{taskId}/generate-candidates`、`POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/validate`、`POST /api/question-generation-tasks/{taskId}/candidates/{candidateId}/repair`。
  - 管理端在现有 AI 出题任务详情中扩展候选题生成、校验报告、来源依据和修复展示。
  - 第三阶段只生成隔离候选题，任务停在 `PENDING_REVIEW`，不写入正式题库。
- 真实测试结果：
  - `cd apps/api; pytest -q`：97 passed
  - `docker compose exec -T api pytest -q`：97 passed
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `docker compose exec -T api ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 chunk size 警告
  - 小程序 JS 检查：PASS
  - `docker compose up -d --build api worker admin-web`：PASS
  - `docker compose exec -T api alembic current`：`0019 (head)`
  - 当前库与临时空库 `0018 -> 0019`、`0019 -> 0018`、再次 `0018 -> 0019`：PASS
- 本阶段未新增开放已知问题。

## 2026-07-02 第四阶段：考点覆盖、人工审核、正式入库与验收演示
- 状态：COMPLETED_WITH_MANUAL_DEMO_PENDING
- 迁移：`apps/api/alembic/versions/0020_candidate_review_publish.py`
- 设计文档：`docs/phase4-review-publish-acceptance-design.md`
- 交付文档：`docs/phase4-delivery-report.md`
- 演示脚本：`docs/phase4-demo-script.md`
- 验收报告：`docs/phase4-acceptance-report.md`
- 完成内容：
  - 新增候选题内容版本、内容哈希、校验哈希、审核哈希、审核/驳回/发布映射和重复检测结果字段。
  - 新增 `question_document_ai_sources`，保存正式题目到任务、候选题、考点、文档、页面、区域和来源文本的不可变追溯。
  - 新增覆盖矩阵、多级覆盖率、未覆盖考点查询和补题接口。
  - 新增候选题编辑、重新校验、批准、驳回、重新生成、单题发布和批量操作接口。
  - 正式入库写入 `questions`、`question_versions`、`question_options`，来源为 `DOCUMENT_AI`，不修改原判题算法。
  - 管理端 AI 出题任务详情增加覆盖情况、审核与入库、批量操作、编辑、驳回、正式入库确认和批量结果展示。
- 真实测试结果：
  - `cd apps/api; pytest -q tests/test_phase4_review_publish_coverage.py`：6 passed, 1 skipped（SQLite 并发写限制）
  - PostgreSQL 临时库并发发布测试：1 passed
  - `cd apps/api; pytest -q tests/test_phase1_ai_generation_tasks.py tests/test_phase2_document_knowledge.py tests/test_phase3_question_generation_validation.py tests/test_phase4_review_publish_coverage.py`：23 passed, 1 skipped
  - `cd apps/api; pytest -q`：104 passed, 1 skipped（SQLite 并发写限制）
  - `cd apps/api; ruff check app tests alembic`：All checks passed
  - `cd apps/admin; npm run build`：PASS，存在既有 Rollup 注释和 chunk size 警告
- 说明：
  - Mock Provider 自动化端到端已覆盖候选题、覆盖补齐、审核、发布、题库、组卷和判分。
  - 甲方真实资料现场人工演示需按 `docs/phase4-demo-script.md` 执行后补充真实数据；当前未伪造人工现场数字。
- 本阶段未新增开放已知问题。
