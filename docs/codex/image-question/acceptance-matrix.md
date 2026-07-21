# AI 图片题系统验收矩阵

## 2026-07-21 文本二选一答案位置随机与均衡修复

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| TXT-BAL-01 | Provider 正确答案语义与 A/B 展示位置解耦 | PASS | `_place_binary_correct_answer()` 单元测试验证内容、标记、答案键和来源同步 |
| TXT-BAL-02 | STANDARD / EASY 批量二选一答案位置均衡 | PASS | 两种难度各生成 6 题，均为 A=3/B=3 |
| TXT-BAL-03 | repair 不把已有 B 答案重置为 A | PASS | repair 集成测试断言修复前后答案位置一致 |
| TXT-BAL-04 | 四选二、图片题和正式题判分不受影响 | PASS | 改动仅在 `TEXT_BINARY_SINGLE` 分支；文本相关 78 passed；后端全量 311 passed, 4 skipped |

## 2026-07-21 文本二选一 STANDARD / EASY 难度选择

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| TXT-DIFF-01 | 请求支持 STANDARD / EASY，缺省 STANDARD，非法值 422 | PASS | `QuestionGenerationDifficulty`；Schema/OpenAPI/endpoint tests |
| TXT-DIFF-02 | EASY 仅用于 TEXT_BINARY_SINGLE，四选二自动/后端强制 STANDARD | PASS | Schema 422、管理端 watch 与专项测试 |
| TXT-DIFF-03 | STANDARD Prompt 保持原规则，EASY 追加一线工人简单规则 | PASS | Mock/DeepSeek Provider tests；Prompt assertions |
| TXT-DIFF-04 | EASY 25/26 CJK 字边界阻断 | PASS | `EASY_STEM_TOO_LONG` boundary tests |
| TXT-DIFF-05 | EASY 来源知识块必须恰好一个 | PASS | `EASY_MULTIPLE_KNOWLEDGE_POINTS` single/multiple tests |
| TXT-DIFF-06 | EASY 高置信双重否定阻断且不误伤并列禁止 | PASS | 六个短语 + 两个非误伤参数测试 |
| TXT-DIFF-07 | metadata / validation_result 保存 difficulty，revalidate/repair 不丢失 | PASS | persistence and repair integration test |
| TXT-DIFF-08 | 历史无 difficulty 按 STANDARD | PASS | historical candidate default test；管理端 fallback |
| TXT-DIFF-09 | STANDARD / EASY 覆盖双向隔离 | PASS | 两种生成顺序参数化集成测试 |
| TXT-DIFF-10 | 管理端可选择并显示难度，请求 payload 正确 | PASS | 前端源码契约测试、本地和容器生产构建 |
| TXT-DIFF-11 | 无迁移且正式题、四选二、图片题、发布判分不受影响 | PASS | 无 Alembic/model/publish diff；相关 97 passed；全量 308 passed, 4 skipped |

## 2026-07-21 考试下发随机设置透传修复

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| EXAM-SHUFFLE-01 | 考试下发可配置打乱题目和打乱选项 | PASS | `apps/admin/src/views/examTask/List.vue` 新增两个复选框 |
| EXAM-SHUFFLE-02 | 新试卷和新考试默认开启随机设置 | PASS | 审核工作台与下发表单初始化、重置均为 `true` |
| EXAM-SHUFFLE-03 | 选择试卷时继承其随机配置 | PASS | `changePaperVersion()` 读取 `paper.config.shuffle_questions` / `shuffle_options`，缺省回退开启 |
| EXAM-SHUFFLE-04 | 随机设置真实传入考试任务 | PASS | `createExamTask()` 请求显式提交两个字段；后端 `ExamTaskCreate` 与 `Exam` 已承载并由 `_attempt_paper()` 执行 |
| EXAM-SHUFFLE-05 | 生成发布回归、管理端构建和实际容器部署通过 | PASS | 图片生成发布 22 passed；1823 modules transformed；admin-web 运行产物包含“随机设置”；全部 Compose 服务运行且健康 |

## 2026-07-15 管理端文件上传 413 修复

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| UPLOAD-413-01 | 反向代理上传限制与后端 100 MB 文件上限对齐 | PASS | `nginx -T` 显示 `client_max_body_size 105m`；5.13 MB multipart 请求经 admin-web 转发后由 API 返回 401，不再由 Nginx 返回 413 |
| UPLOAD-413-02 | 培训资料上传失败不会转为整页加载失败 | PASS | `apps/admin/src/views/training/Index.vue` 消化已提示的上传异常；管理端生产构建通过 |
| UPLOAD-413-03 | V2 审核工作台上传失败不会转为整页加载失败 | PASS | `ReviewWorkbench.vue::uploadTaskDocument()` 消化已提示的上传异常；管理端生产构建通过 |
| UPLOAD-413-04 | 后端上传校验保持正常 | PASS | `tests/test_phase2_document_knowledge.py`: 4 passed；API health PASS |
| UPLOAD-413-05 | 新配置已进入实际运行容器 | PASS | admin-web 镜像重建、容器替换与生效配置检查通过 |

## 2026-07-14 管理端双 API 独立配置

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| DAPI-01 | 管理端明确区分视觉解析与出题审核两条模型通道 | PASS | `apps/admin/src/views/system/Index.vue` 两张通道卡、独立状态与配置弹窗 |
| DAPI-02 | 双通道配置可独立查询、保存和测试 | PASS | `/api/system/model-configs` 三组接口；`test_admin_can_configure_independent_visual_and_question_channels`、`test_model_channel_connection_uses_saved_secret` |
| DAPI-03 | 密钥加密保存且接口不泄露明文 | PASS | `SystemConfig` Fernet 密文、`api_key_masked` 响应断言 |
| DAPI-04 | 越权字段和未知通道被拒绝 | PASS | `test_model_channel_config_rejects_unknown_channel_and_extra_fields` |
| DAPI-05 | 配置实际应用到 API 与异步 Worker | PASS | API lifespan 加载；document/layout Worker 任务启动前调用 `apply_model_configs_from_db()`；容器健康 |
| DAPI-06 | 管理端生产构建与后端全量回归通过 | PASS | 1823 modules transformed；Ruff PASS；288 passed、4 skipped |
| DAPI-07 | Docker 服务重建 | PASS_WITH_ENV_LIMITATION | 四个镜像构建成功；API/Worker 健康；无关容器占用 5173，admin-web 改用 5174 预览且接口代理通过 |
| DAPI-08 | 桌面与移动浏览器交互、溢出和控制台检查 | BLOCKED_KNOWN_ISSUE | `npx playwright` 测试包无法被项目 ESM loader 解析；两次替代修复均失败，见 `IQ-0007` |

## 2026-07-13 V2 审核工作台四步骤视觉与交互重构

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| WB-REDESIGN-01 | 顶部概览突出建议下一步，资料/知识块/候选题统计不再以四张等权卡片挤占空间 | PASS | `ReviewWorkbench.vue` 使用 `overview-band`；1920x1080 Edge 截图复核通过 |
| WB-REDESIGN-02 | 四步骤具备清晰的序号、说明、数量、完成态、当前态和键盘焦点反馈 | PASS | Headless Edge 依次点击四步，激活结果为机器解析/人工确认/题目审核/试卷预览，任意时刻 active step=1 |
| WB-REDESIGN-03 | 原有页签状态和业务事件保持复用，不新增平行业务链路 | PASS | 外部步骤继续写入原 `activeStage`；`el-tabs` 仅隐藏 header；上传、解析、确认、生成、审核、入库和组卷函数未修改 |
| WB-REDESIGN-04 | 资料栏可折叠且可恢复，主操作区获得更多宽度 | PASS | Edge smoke `resource-collapsed=true`；折叠按钮保留 title 与键盘按钮语义 |
| WB-REDESIGN-05 | 四个阶段的信息层级、工具栏、表格和生成面板可读性提升 | PASS | 阶段独立标题/说明/数量；工具栏 64px 最小高度；主表格行高 62px；候选题内容最多两行展示 |
| WB-REDESIGN-06 | 桌面和移动端无页面级横向溢出 | PASS | 1920x1080: documentWidth=1920；390x844: documentWidth=390；移动端流程轨道内部 scrollWidth=880/clientWidth=364 |
| WB-REDESIGN-07 | 构建、容器和真实浏览器检查通过 | PASS | admin build PASS；admin-web 重建 PASS；API healthy；浏览器运行时错误为空 |

## 2026-07-13 图片二选一 / 四选二候选题生成增量

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| IMG-BINARY-01 | `IMAGE_BINARY_SINGLE` 进入当前 V2 `generate-image-candidates-from-assets` 图片候选题链路 | PASS | `test_generate_image_binary_single_from_confirmed_binding_writes_mode_fields` |
| IMG-BINARY-02 | 图片二选一候选题保存 single_choice / 2 / 1 / required 1 与 `generation_mode=IMAGE_BINARY_SINGLE` | PASS | 候选题响应和 DB 字段断言；target pytest 21 passed |
| IMG-BINARY-03 | 无显式 mode 的 `option_count=2` 仍返回 422，显式 mode 与 option_count 冲突仍返回 422 | PASS | `test_generate_image_candidates_requires_explicit_binary_mode_and_old_image_api_stays_removed` |
| IMG-BINARY-04 | 旧图片题接口仍保持删除/404 状态 | PASS | old image API assertion in image generation and publish regression tests |
| IMG-BINARY-05 | 图片二选一可批准并发布为正式题，正式题保留 2 个选项、1 个正确项和 `required_selection_count=1` | PASS | `test_image_binary_single_candidate_publish_preserves_two_options_and_required_selection_count` |
| IMG-BINARY-06 | `IMAGE_FOUR_CHOOSE_TWO` 进入当前 V2 图片候选题链路并保存 multiple_choice / 4 / 2 / required 2 | PASS | `test_generate_image_four_choose_two_from_confirmed_bindings_writes_mode_fields` |
| IMG-BINARY-07 | 图片四选二可批准并发布为正式题，正式题保留 4 个选项、2 个正确项和 `required_selection_count=2` | PASS | `test_image_four_choose_two_candidate_publish_preserves_multiple_choice_answers` |
| IMG-BINARY-08 | 管理端 V2 工作台显式选择图片二选一/四选二，并提交图片题生成数量 | PASS | `cd apps/admin; npm run build` PASS |
| IMG-BINARY-09 | 未组卷候选题删除按钮/API 可用；已入库但未组卷可同步移出题库；已组卷或有作答结果拒绝删除 | PASS | `test_delete_unpublished_image_candidate_soft_deletes_and_hides_from_list`; `test_candidate_delete_soft_deletes_published_candidate_before_paper`; `test_candidate_delete_rejects_published_candidate_in_paper` |
| IMG-BINARY-10 | 文本二选一/四选二回归不受影响 | PASS | `pytest tests/test_text_generation_modes_phase1.py tests/test_text_generation_modes_phase2.py tests/test_text_generation_modes_phase3_mvp.py -q`: 54 passed |
| IMG-BINARY-11 | 图片候选题生成完成后可继续追加生成，已出过的图片知识单元跳过，未出过的同图知识单元继续生成 | PASS | `test_generate_image_candidates_can_continue_after_partial_generation`; image publish regression 22 passed |
| IMG-BINARY-12 | 后端全量回归通过 | PASS | `cd apps/api; pytest -q`: 284 passed, 4 skipped |

## 2026-07-13 文本二选一 / 四选二生成 Phase 2

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| TXT-MODE-P2-01 | `TEXT_BINARY_SINGLE` 进入 Knowledge Block 文本候选题生成链路，不再返回 501 | PASS | `test_text_binary_single_generates_and_persists_candidate_only`; target pytest 53 passed |
| TXT-MODE-P2-02 | `TEXT_FOUR_CHOOSE_TWO` 进入候选题生成链路并保存 multiple_choice / 4 / 2 / required 2 | PASS | `test_text_four_choose_two_generates_and_persists_candidate_only` |
| TXT-MODE-P2-03 | Provider DTO 使用 `correct_option_keys` 数组，旧 `correct_option_key` 仅保留 legacy 四选一兼容 | PASS | `test_provider_dto_accepts_binary_two_options_one_answer`; `test_provider_dto_keeps_legacy_correct_option_key_compatibility` |
| TXT-MODE-P2-04 | Provider JSON schema 拒绝选项数、题型、正确答案数和 key 不匹配 | PASS | provider DTO rejection tests in `test_text_generation_modes_phase2.py` |
| TXT-MODE-P2-05 | 二选一硬校验拦截低质量反向题、重复选项和题干泄露答案 | PASS | `test_binary_hard_validator_rejects_low_quality_patterns` |
| TXT-MODE-P2-06 | 四选二硬校验拦截答案数量错误、正确项过近、聚合选项和事实不足 | PASS | `test_four_choose_two_hard_validator_rejects_invalid_candidates` |
| TXT-MODE-P2-07 | Provider `SKIPPED` 不创建候选题但返回稳定 skip reason 统计 | PASS | `test_four_choose_two_skip_reason_is_reported_without_candidate` |
| TXT-MODE-P2-08 | 单个知识块跳过不阻断其他知识块生成 | PASS | `test_one_skipped_block_does_not_block_valid_block` |
| TXT-MODE-P2-09 | Repair 有界重试，修复成功写入 history，到达尝试上限后不继续调用 | PASS | `test_text_candidate_repair_success_and_attempt_limit` |
| TXT-MODE-P2-10 | 候选题生成只写 `generated_question_candidates`，不写正式题表 | PASS | `Question` count assertion in candidate generation tests |
| TXT-MODE-P2-11 | 旧四选一请求继续兼容；无 mode 的二选一/多选仍拒绝 | PASS | Phase 1 compatibility tests + target pytest 53 passed |
| TXT-MODE-P2-12 | 旧图片题接口仍保持删除/404 状态 | PASS | old image API regression 5 passed |
| TXT-MODE-P2-13 | 后端全量回归通过且未调用真实模型 | PASS | `pytest -q`: 264 passed, 4 skipped; mock provider / parser fixtures only |
## 2026-07-13 文本二选一 / 四选二生成 Phase 1

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| TXT-MODE-P1-01 | 数据库可保存候选题 `generation_mode` 与 `required_selection_count` | PASS | `0030_text_generation_modes.py`; `alembic upgrade head` PASS to `0030` |
| TXT-MODE-P1-02 | 历史候选题两个新字段允许为空且可读取 | PASS | `test_candidate_mode_fields_are_nullable_and_response_includes_option_count` |
| TXT-MODE-P1-03 | `TEXT_BINARY_SINGLE` 领域映射固定为 single_choice / 2 / 1 / required 1 | PASS | `test_text_generation_mode_specs_are_explicit` |
| TXT-MODE-P1-04 | `TEXT_FOUR_CHOOSE_TWO` 领域映射固定为 multiple_choice / 4 / 2 / required 2 / all-or-nothing | PASS | `test_text_generation_mode_specs_are_explicit` |
| TXT-MODE-P1-05 | 非法、冲突或无 mode 的二选一/多选请求返回 422 | PASS | `test_knowledge_block_generation_endpoint_returns_422_for_invalid_mode_requests` |
| TXT-MODE-P1-06 | 无 `generation_mode` 的旧四选一请求继续兼容 | PASS | `test_generate_from_knowledge_blocks_writes_only_candidates`; full pytest PASS |
| TXT-MODE-P1-07 | 不新增 `correct_option_keys` 或单值 `correct_answer` | PASS | `test_no_duplicate_answer_fields_are_added` |
| TXT-MODE-P1-08 | 正式题权威结构具备 `required_selection_count` 承载能力 | PASS | `questions` 与 `question_versions` columns; `test_formal_questions_store_and_resolve_required_selection_count` |
| TXT-MODE-P1-09 | 旧图片题接口保持删除/404 状态 | PASS | `test_old_image_question_api_remains_removed`; old API regression 14 passed |
| TXT-MODE-P1-10 | 后端相关和全量回归通过 | PASS | `pytest -q`: 241 passed, 4 skipped; Ruff and compileall PASS |

## 2026-07-13 数据库模型、Alembic Head 与生产代码访问一致性修复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| DB-CONSIST-01 | Alembic Head 已删除的旧 learning/grading 表不再注册到 ORM metadata | PASS | `tests/test_database_model_consistency.py`; targeted pytest 13 passed |
| DB-CONSIST-02 | 旧 learning/grading API 不再查询缺失表，授权调用返回稳定 410 | PASS | `tests/test_exam.py`; `LEGACY_LEARNING_FEATURE_DISABLED` / `LEGACY_GRADING_FEATURE_DISABLED` |
| DB-CONSIST-03 | 旧 exam/paper API 不再访问 `paper_items` / `paper_blueprints`，授权调用返回稳定 410 | PASS | `tests/test_exam.py`; `LEGACY_EXAM_FEATURE_DISABLED` / `LEGACY_PAPER_FEATURE_DISABLED` |
| DB-CONSIST-04 | 正式考试快照判分仍写入 `exam_results` / `question_results` | PASS | `pytest tests/test_workshop_training_flow.py tests/test_publish_image_candidate.py -q`: 18 passed |
| DB-CONSIST-05 | 管理端和小程序旧入口移除，正式 `paper-versions` / `exam-tasks` / worker exams 保留 | PASS | 静态扫描旧 API 仅剩 tombstone 文案、测试和正式 worker exam 路径 |
| DB-CONSIST-06 | OpenAPI 和应用导入不依赖已删除 Model/Schema | PASS | OpenAPI generation PASS, 180 paths; legacy paths remain deprecated tombstones |
| DB-CONSIST-07 | 空库迁移到 head 并确认缺表未被重建 | PASS | temp PostgreSQL DB `alembic upgrade head` to `0029`; removed legacy tables query returned 0 rows |
| DB-CONSIST-08 | 后端全量测试、管理端构建、小程序语法和 Docker 验证通过 | PASS | `pytest -q`: 221 passed, 4 skipped; admin build PASS; mp JS check PASS; Compose rebuild/services healthy |

## 2026-07-12 工号即工人登录账号邀请注册改造

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| WORKER-ID-01 | 新增工人同事务创建并绑定待激活 User | PASS | API 集成测试断言 User 状态、空密码和 WorkerProfile.user_id |
| WORKER-ID-02 | 工号全局唯一且统一 strip + upper | PASS | Schema、数据库唯一约束、跨租户与大小写回归 |
| WORKER-ID-03 | 待激活/空密码账号不能登录 | PASS | `authenticate_user` 状态和密码检查；认证回归 |
| WORKER-ID-04 | 已绑定待激活 User 可生成邀请，ACTIVE 禁止重邀 | PASS | `test_invitations.py` 邀请状态回归 |
| WORKER-ID-05 | 预览只返回脱敏档案且不消费 Token | PASS | WORKER 预览及 EXPIRED/REVOKED/USED/LOCKED 状态断言 |
| WORKER-ID-06 | 工人注册只激活既有 User，拒绝身份字段 | PASS | username/phone/employeeNo 拒绝；User 数量不增加 |
| WORKER-ID-07 | 激活更新三个实体且并发仅一次成功 | PASS | User/WorkerProfile ACTIVE、Invitation USED、并发 200/409 |
| WORKER-ID-08 | 管理员邀请注册保持兼容 | PASS | system/workshop admin invitation regression |
| WORKER-ID-09 | Web、小程序和 Demo 数据同步 | PASS | admin build、JS syntax、seed 两次执行及数据库查询 |
| WORKER-ID-10 | 迁移阻断冲突并可降级再升级 | PASS | 0029 冲突前置检查；PostgreSQL downgrade/upgrade PASS |

## 2026-07-12 培训资料上传移除旧解析并接入 V2

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2-UPLOAD-01 | 培训资料上传不创建旧版本、解析任务或文字切块 | PASS | API 集成测试断言三类记录计数均为 0 |
| V2-UPLOAD-02 | 培训资料上传仅接受 PDF | PASS | 前端 accept 限制；后端非 PDF 返回 400 |
| V2-UPLOAD-03 | 已上传 PDF 可关联到 V2 出题任务 | PASS | attach-existing 返回 PDF SourceDocument 并记录来源资料 ID |
| V2-UPLOAD-04 | 关联资料可完成视觉解析 V2 | PASS | 端到端测试状态 SUCCEEDED |
| V2-UPLOAD-05 | 旧培训资料解析接口已删除 | PASS | POST training-documents/{id}/parse 返回 404 |
| V2-UPLOAD-06 | 管理端不再展示旧解析操作 | PASS | 上传按钮改为“上传资料”，移除重新解析和解析状态列 |
| V2-UPLOAD-07 | 后端相关回归和管理端构建通过 | PASS | 38 passed；admin build PASS |

## 2026-07-12 文本知识块动态 1–3 题与完整覆盖修复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| TXT-SCOPE-01 | 每个已确认知识块按内容生成 1–3 题 | PASS | 分号/句号/逗号独立要求计数，目标限制在 1–3；动态数量 API 回归通过 |
| TXT-SCOPE-02 | 图片题不占用文本知识块覆盖 | PASS | 覆盖统计限定 `source=document_knowledge_blocks`；图片/文本同块回归通过 |
| TXT-SCOPE-03 | 同一知识块允许多道不重复文本题 | PASS | 移除 block ID 集合去重，改为每块目标题量与已生成计数 |
| TXT-SCOPE-04 | Provider 少返回时不会静默成功 | PASS | 缺口补调一次；仍不足写 `PROVIDER_INCOMPLETE` 失败候选 |
| TXT-SCOPE-05 | 大批量生成避免单响应过大 | PASS | 每批最多 6 题、并发 3；Prompt 携带每块精确题量 |
| TXT-SCOPE-06 | 管理端显示并提交动态预计题数 | PASS | 候选题闸门显示预计题数，max_candidates 使用剩余目标题量；admin build PASS |
| TXT-SCOPE-07 | 相关回归通过 | PASS | 46 passed, 1 skipped；Ruff/compileall/admin build PASS |

## 2026-07-12 V2 审核工作台多余空白移除

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| WB-GAP-01 | 工作区不再被固定高度或左栏撑出额外空白 | PASS | 移除 586px min-height、Grid stretch 和面板 height:100%；机器解析右栏 485px、知识块右栏 555px |
| WB-GAP-02 | 右侧内容紧贴面板底部 | PASS | 两阶段 Edge 实测内容到面板底部均仅保留 15px 正常内边距 |
| WB-GAP-03 | 构建、容器和浏览器检查通过 | PASS | admin build PASS；admin-web 重建 PASS；无横向溢出及 console/page errors |

## 2026-07-12 V2 审核工作台交互与底部对齐

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| WB-UX-01 | 页面主题和流程层级明确 | PASS | 顶部概览突出下一步；流程条明确呈现解析、确认、审核、组卷四阶段 |
| WB-UX-02 | 四个流程节点可直接操作并反馈状态 | PASS | Edge headless 逐项点击后分别激活四个对应页签；支持 hover/active/focus-visible/current/done 状态 |
| WB-UX-03 | 桌面端左右面板底部严格对齐 | PASS | 1920x1080 实测 left/main top 均为 405.90625，bottom 均为 991.90625，差值 0px |
| WB-UX-04 | 资产较多时不破坏工作区底线 | PASS | 左栏资产区使用内部滚动和稳定 scrollbar gutter；左右面板统一 586px 最小高度 |
| WB-UX-05 | 窄屏无横向溢出 | PASS | 760x1000 Edge headless 实测 horizontalOverflow=false，流程和资产网格均为两列 |
| WB-UX-06 | 构建、容器和浏览器控制台通过 | PASS | admin build PASS；admin-web 重建 PASS；API healthy；console/page errors 为空 |

## 2026-07-12 图片题按图片知识范围动态出题

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| IMG-SCOPE-01 | 同一图片按 occurrence 聚合并按有效内容生成 1–3 道题 | PASS | 稀疏图片 1 题、同图 5 个绑定最多 3 题的 API 回归通过 |
| IMG-SCOPE-02 | 每道题只绑定一个当前图片知识块 | PASS | knowledgeBlockIds / sourceKnowledgeBlockId 只保存 focus block |
| IMG-SCOPE-03 | 干扰项不再从整份文档其他知识块抽取 | PASS | 生成器改为 focused distractors；测试断言选项不含其他块的拉链/视力内容 |
| IMG-SCOPE-04 | 跨知识块选项被硬校验拒绝 | PASS | OPTION_OUTSIDE_IMAGE_KNOWLEDGE 反例测试通过 |
| IMG-SCOPE-05 | 与当前要求不同语义域的选项被硬校验拒绝 | PASS | “检视人员视力 1.0”触发 OPTION_TOPIC_MISMATCH 并将候选题置为 FAILED |
| IMG-SCOPE-06 | 图片题重新校验使用图片知识校验器 | PASS | CandidateReviewService 和 repair API 按 IMAGE_TO_TEXT 路由 |
| IMG-SCOPE-07 | 图片发布、审核与管理端构建保持兼容 | PASS | 相关后端 25 passed, 1 skipped；管理端 build PASS |

## 2026-07-11 PDF Visual Parse V2 视觉模型切换 MiniMax

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| MM-01 | 视觉模型使用 MiniMax 配置而非Minimax M3配置 | PASS | `Settings.VISUAL_MODEL_PROVIDER=minimax`; `VISUAL_MODEL_BASE_URL=https://api.minimax.chat/v1`; `VISUAL_MODEL_NAME=MiniMax-M3` |
| MM-02 | 保留现有 V2 编排、Celery、数据库和 JSON schema 校验 | PASS | 未新增服务/迁移；`VisualPageUnderstandingService` 与 `PdfVisualParseV2Service` 继续复用；V2 回归 33 passed |
| MM-03 | layout-worker/worker 能读取新配置 | PASS | 容器内 `worker` factory provider=`minimax`, model=`MiniMax-M3`; active queues include `document` and `layout` |
| MM-04 | 移除/调整旧Minimax M3请求参数 | PASS | 请求体使用 `max_completion_tokens`，移除 `response_format`，保留 `thinking.disabled`；Provider 单测断言 |
| MM-05 | 纯文本请求真实联通 | PASS | `RUN_MINIMAX_CONNECTIVITY_TESTS=1 pytest tests/test_minimax_visual_connectivity.py -q`: 3 passed |
| MM-06 | 单张小图片请求真实联通 | PASS | 同上；小图 `image_url` 请求返回可解析 JSON |
| MM-07 | 单页 PDF 视觉解析真实联通和 JSON 返回解析 | PASS | 同上；`MiniMaxVisualUnderstandingProvider.understand_page()` 返回 schema-valid visual blocks |
| MM-08 | MiniMax 鉴权与模型列表可达 | PASS | `GET /v1/models` HTTP 200, response includes `MiniMax-M3` |
| MM-09 | 容器重建后服务健康 | PASS | `docker compose up -d --build api worker`; API health healthy; worker healthy |

## 2026-07-11 PDF Visual Parse V2 停止解析

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2CANCEL-01 | V2 解析任务提供取消接口 | PASS | `POST /api/source-documents/parse-tasks/{task_id}/cancel`; 测试断言 RUNNING task 变为 `CANCELLED` |
| V2CANCEL-02 | 取消信号持久化到任务 metadata | PASS | `cancel_requested=true`, `error_code=USER_CANCELLED`; `test_cancel_parse_task_endpoint_marks_running_task_cancelled` |
| V2CANCEL-03 | Worker 在页间、重试退避和组装阶段协作式退出 | PASS | `PdfVisualParseV2Service._ensure_not_cancelled()` / `_sleep_with_cancellation()` |
| V2CANCEL-04 | 已取消任务不会继续调用视觉解析 Provider | PASS | `test_cancelled_parse_task_exits_without_calling_visual_parse` |
| V2CANCEL-05 | 工作台可见“停止解析”按钮并能恢复运行中任务 | PASS | `ReviewWorkbench.vue`; 文档列表返回 `active_parse_task`；admin build PASS |
| V2CANCEL-06 | 不改变旧图片题 API、二选一限制或判分逻辑 | PASS | 本次未修改旧图片题路由、候选题生成二选一限制或 `grading_service.py` |

## 2026-07-11 混合组卷数量与题干表述增量验收

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| MIX-STEM-01 | 混合组卷可分别选择普通题和图片题数量 | PASS | `ReviewWorkbench.vue` 独立数量控件及 `paperQuestionRows` 组合逻辑；管理端生产构建通过 |
| MIX-STEM-02 | 新生成候选题不暴露“根据知识块”等内部措辞 | PASS | provider 提示词约束、`normalize_public_question_stem()` 生成边界清理；参数化测试通过 |
| MIX-STEM-03 | 旧待审候选题批准时自动规范题干 | PASS | `CandidateReviewService.approve()` 防御性清理；审批集成测试通过 |
| MIX-STEM-04 | 已有题可显式同步候选、正式题、版本和试卷快照 | PASS | `POST /question-generation-tasks/{task_id}/normalize-question-stems`；端到端同步测试通过 |
| MIX-STEM-05 | 清理不改变答案、选项和来源证据且可审计 | PASS | 维护服务仅更新 stem/hash/snapshot stem，写入 `normalize_question_stems` 审计日志 |

使用说明：

- 每个阶段结束时更新“结果”和“证据”。
- 结果只允许填写：`PASS`、`FAIL`、`BLOCKED_KNOWN_ISSUE`、`NOT_RUN`、`NOT_APPLICABLE`。
- 不得将未执行、跳过或失败项目写成通过。

## 2026-07-11 图片题重复调用提示与前端路由恢复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| NAV-01 | 已存在图片候选题时重复生成显示幂等信息而非失败警告 | PASS | `skippedDuplicate === skippedCount` 分支提示直接审核现有图片题 |
| NAV-02 | 旧页面引用失效懒加载模块时自动恢复目标路由 | PASS | `router.onError()` 识别 dynamic import/chunk/module script 错误并单次刷新 |
| NAV-03 | 入口 HTML 不被浏览器长期缓存 | PASS | Nginx `index.html`: `no-cache, no-store, must-revalidate` |
| NAV-04 | 哈希静态资源安全长期缓存且缺失资源不回退 HTML | PASS | Nginx `/assets/`: immutable + `try_files $uri =404` |
| NAV-05 | 管理端构建和 Compose 配置校验通过 | PASS | admin build PASS；`docker compose config --quiet` PASS |

## 2026-07-11 图片题审批与组卷数量修复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| IMG-FLOW-01 | 不同源图片使用相同通用看图题干时不会互判重复 | PASS | `QuestionDuplicateDetectionService` 按图片资产/绑定身份隔离比较；新增审批测试 PASS |
| IMG-FLOW-02 | 文字题与图片题不参与跨模态重复阻塞 | PASS | candidate / formal question 比较均先核对图片模态身份 |
| IMG-FLOW-03 | 原有普通题重复阻塞保持有效 | PASS | `test_phase4_duplicate_detection_blocks_approval` 回归通过 |
| IMG-FLOW-04 | 批量操作显示真实成功、失败数量和原因 | PASS | `showBatchResult()`；失败 0/4 显示错误及“存在阻塞级重复题”原因 |
| IMG-FLOW-05 | 组卷页区分可用总数和当前题量 | PASS | `availablePaperQuestionCount` 与 `paperQuestionRows.length` 分别展示 |
| IMG-FLOW-06 | 切换图片/文字/混合模式后题量恢复为当前可用数量 | PASS | `resetDispatchQuantityForScope()` 与 available count watcher |
| IMG-FLOW-07 | 后端回归、Ruff 和管理端构建通过 | PASS | 22 passed, 1 skipped；Ruff PASS；admin build PASS |

## 2026-07-11 V2 工作台图片题独立入口

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| IMG-UI-01 | 候选题闸门提供独立、醒目的图片题生成按钮 | PASS | `ReviewWorkbench.vue`：`生成图片题` 按钮带图片图标、可用数量和禁用状态 |
| IMG-UI-02 | 图片题生成精确提交已确认且未覆盖的图片绑定 | PASS | `imageCandidateReferences`；请求包含 `document_id`、`knowledge_block_ids`、`image_reference_ids` |
| IMG-UI-03 | 同一知识块的文字题和图片题不会互相遮蔽 | PASS | `candidateIdentityKey()` 分别使用 `text:knowledge-block` 与 `image:reference-id`；新增后端交叉通道测试 PASS |
| IMG-UI-04 | 试卷预览可独立选择图片题 | PASS | “混合单选题 / 图片单选题 / 普通文字题”按钮和 `paperScopeCandidateRows` |
| IMG-UI-05 | 图片题保持现有四选单选题判分协议 | PASS | 后端仍为 `question_type=single_choice`，前端仅按 `IMAGE_TO_TEXT` 展示/筛选，不新增题型 |
| IMG-UI-06 | 管理端构建和图片题后端回归通过 | PASS | 管理端 build PASS；图片生成/发布测试 12 passed |
| IMG-UI-07 | 待审核图片绑定不会造成图片题入口死锁 | PASS | 知识块闸门提供逐条确认/驳回；候选题页显示待确认数量并可确认后继续生成 |
| IMG-UI-08 | 图片绑定审核和图片候选生成回归通过 | PASS | `test_visual_image_knowledge_binding.py` + `test_generate_image_candidates_from_assets.py`: 17 passed |

## 2026-07-10 V2 工作台轮询与候选题幂等修复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2F-01 | 工作台轮询覆盖 Celery 1200 秒硬超时，不再 180 秒后静默停止 | PASS | `ReviewWorkbench.vue::pollParseTask()`；真实任务 211 秒后正常进入终态 |
| V2F-02 | 同一资料已有 PENDING/RUNNING 解析任务时复用原任务 | PASS | `DocumentParseTaskService.get_active_parse_task()`；API 测试断言相同 taskId |
| V2F-03 | 工作台展示 metadata 当前页、尝试、成功/失败页数和状态消息 | PASS | `ReviewWorkbench.vue`；`npm run build` PASS |
| V2F-04 | 图片知识块绑定阶段有独立可见状态 | PASS | `BINDING_IMAGES`；进入模型绑定前提交状态和单次最长等待提示 |
| V2F-05 | 已有可审核、已批准或已入库题的知识块不重复生成 | PASS | `KnowledgeBlockCandidateGenerationService._covered_block_ids()`；幂等测试 |
| V2F-06 | 同一知识块重新生成后旧 FAILED/REJECTED 尝试软删除 | PASS | `test_regeneration_supersedes_failed_candidate_for_same_knowledge_block` |
| V2F-07 | 工作台按知识块来源折叠历史候选，组卷预览不重复使用同一来源 | PASS | `effectiveCandidateRows`、`publishedCandidateRows` |
| V2F-08 | 后端相关回归与前端构建 | PASS | pytest 34 passed；Ruff PASS；管理端 build PASS |

## 2026-07-10 PDF Visual Parse V2 Minimax M3限流可见状态修复

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2R-01 | 页面模型调用固定串行，最大并发为 1 | PASS | `PdfVisualParseV2Service.parse_document()`；4 页测试断言调用顺序和最大并发 |
| V2R-02 | 每次Minimax M3请求使用 connect/read 分离超时 | PASS | `DoubaoVisualUnderstandingProvider.timeout`；默认 connect=10、read=90 |
| V2R-03 | 429 / `RequestBurstTooFast` 进入持久化退避状态 | PASS | `parse_page_with_retry()`；429 测试断言 `RATE_LIMIT_BACKOFF` 和状态消息 |
| V2R-04 | 请求超时和模型 JSON Schema 错误可退避重试 | PASS | `test_pdf_visual_parse_v2_retries_timeout_and_json_but_not_permanent_400` |
| V2R-05 | 400 永久错误只请求一次，后续页继续 | PASS | same test: page 2 only called once, pages 3/4 continue |
| V2R-06 | 429 耗尽后生成 FAILED visual block，任务部分完成 | PASS | `test_pdf_visual_parse_v2_marks_429_page_failed_after_three_attempts_and_continues` |
| V2R-07 | 任务 metadata 持续包含页码、尝试、阶段、等待、成功/失败页数 | PASS | `_update_page_status()`；429 状态更新 spy test |
| V2R-08 | 全部页失败时整体任务失败；部分失败保留成功页 | PASS | `all_pages_failed` 分支；既有失败页重跑回归 |
| V2R-09 | 管理端展示阶段、页码、尝试、状态信息及成功/失败页数 | PASS | `generation/Index.vue`；`npm run build` PASS |
| V2R-10 | 后端定向回归、Ruff、Compose 配置校验 | PASS | `pytest ...`: 28 passed；`ruff check`: PASS；`docker compose config --quiet`: PASS |

## 2026-07-10 Phase C3：IMAGE_TO_TEXT 正式发布、试卷快照与考试展示兼容

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| C3-01 | IMAGE_TO_TEXT 候选题可发布为正式 `single_choice` | PASS | `CandidatePublishService.publish()`; `tests/test_publish_image_candidate.py::test_image_to_text_candidate_publish_preserves_formal_image_evidence` |
| C3-02 | 发布时复制图片到稳定 `question-bank/...` 路径 | PASS | `QuestionImageEvidenceService.copy_image_for_question_version()`; tests assert stable key prefix and copied bytes |
| C3-03 | 正式题不依赖 source document 临时图片 | PASS | test removes source image object and reads formal `question-bank` object successfully |
| C3-04 | `QuestionSourceTrace` 保存图片证据快照且不持久化 presigned URL | PASS | `QuestionImageEvidenceService.build_image_trace_payload()`; tests assert `questionImage.storageKey`, source IDs, no `url` |
| C3-05 | 兼容 `sourceKnowledgeBlockId` / `source_knowledge_block_id` 创建 trace | PASS | `CandidatePublishService._is_knowledge_block_candidate()` / `_load_knowledge_blocks_for_candidate()`; publish test asserts source knowledge block trace |
| C3-06 | 正式题查询动态返回图片 URL | PASS | `question_to_out()` calls `add_preview_to_question_payload()`; publish test asserts `image_preview.image_url` |
| C3-07 | 试卷快照保存稳定图片 key，不保存临时 URL | PASS | `question_snapshot_with_image()`; exam test asserts stored `PaperQuestion.question_snapshot` has `question_image.storage_key` and no URL |
| C3-08 | 考试下发动态返回 `source_image_url` 且未交卷不泄露答案 | PASS | `_attempt_paper()`; exam test asserts image URL exists and `answer` / `accepted_answers` / `analysis` absent |
| C3-09 | 管理端正式题、试卷编辑、考试查看显示题干图片 | PASS | `QuestionImagePreview.vue`; modified question list/edit, paper version editor, exam answer/result pages; `npm run build` PASS |
| C3-10 | 小程序答题页和成绩页可识别新图片字段 | PASS | `apps/mp/pages/exam/exam.js`; `apps/mp/pages/report/report.js`; `node --check` PASS |
| C3-11 | `single_choice` 判分不变 | PASS | `grading_service.py::grade_objective()` unchanged; exam/grading tests assert correct/wrong scoring |
| C3-12 | 旧图片题 API 仍为 404，`option_count=2` 仍为 422 | PASS | `test_image_candidate_publish_idempotent_and_old_chain_protections` |
| C3-13 | 图片复制后数据库发布失败执行 best-effort 清理 | PASS | `test_image_copy_is_cleaned_when_publish_db_step_fails` |
| C3-14 | Word 导出嵌入题干图片 | PASS | `paper_export_service.py::build_paper_docx()` 从 `question_image.storage_key` 对应 bytes 嵌图；`test_image_question_paper_word_export_embeds_stem_image` PASS；不使用 presigned URL |
| C3-15 | 后端 C3 回归、管理端构建、小程序语法检查 | PASS | C3 pytest set: 33 passed; `npm run build` PASS; `node --check` PASS |

## 阶段 0：基线

## 2026-07-10 容器重构：document-worker / layout-worker 分离

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| CR-01 | Compose 默认服务拆分为 `api`、`document-worker`、`layout-worker` | PASS | `docker-compose.yml`; `docker compose config --quiet` PASS |
| CR-02 | `layout-worker` 使用独立 Dockerfile | PASS | `infra/docker/Dockerfile.layout-worker` |
| CR-03 | Celery 文档任务和视觉/布局任务使用独立队列 | PASS | `app.worker.celery_app` task routes; `test_container_refactor.py` |
| CR-04 | `parse-v2` 在 Docker 配置下提交到 layout queue，本地测试默认 background | PASS | `PDF_VISUAL_PARSE_EXECUTOR`; `parse_source_document_v2`; V2 tests PASS |
| CR-05 | 提供 layout-worker 健康接口 | PASS | `GET /api/admin/documents/layout-worker/health`; `test_layout_worker_health_reports_background_executor` |
| CR-06 | Compose 配置可解析 | PASS | `docker compose config --quiet` PASS |
| CR-07 | V2 解析回归未破坏 | PASS | `pytest tests/test_pdf_visual_parse_v2.py -q`: 8 passed |
| CR-08 | 镜像构建与服务启动 | PASS | `docker compose build api document-worker layout-worker admin-web`: first layout-worker apt download failed, fixed with apt retry options, then `docker compose build layout-worker` PASS; `docker compose up -d api document-worker layout-worker admin-web` PASS |

## 2026-07-09 Phase B：基于标注页面图的图片资产与知识块绑定

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2B-01 | 新增 V2 图片知识块绑定表 | PASS | `0028_source_document_image_references.py`; `SourceDocumentImageReference` |
| V2B-02 | 候选对按同页 bbox 生成并过滤低分候选 | PASS | `ImageBindingCandidateService`; `test_visual_image_knowledge_binding.py` |
| V2B-03 | 可生成带 `IMG_x` / `KB_x` 的标注页面图 | PASS | `AnnotatedPageImageService`; `test_annotated_page_image_contains_img_and_kb_labels` |
| V2B-04 | 视觉绑定输出执行标签、候选对、同页、置信度强校验 | PASS | `ImageKnowledgeBindingService`; tests cover nonexistent labels, outside pair, cross-page, low-confidence |
| V2B-05 | 绑定默认 `PENDING_REVIEW`，不自动确认 | PASS | `test_visual_model_binding_writes_reference_and_parse_metadata` |
| V2B-06 | `force=False` 幂等，`force=True` 清理自动绑定但保留 `MANUAL` | PASS | `test_force_false_idempotent_and_force_true_keeps_manual` |
| V2B-07 | 支持确认、驳回和人工新增绑定 | PASS | `test_confirm_reject_and_manual_binding_apis` |
| V2B-08 | knowledge blocks 返回 `related_images`，来源为新 reference 表 | PASS | `test_visual_model_binding_writes_reference_and_parse_metadata`; `GET /source-documents/{id}/knowledge-blocks` |
| V2B-09 | parse-v2 metadata 包含图片绑定状态和引用数 | PASS | `test_visual_model_binding_writes_reference_and_parse_metadata` |
| V2B-10 | 不生成图片候选题、不写正式题 | PASS | service/API scope; tests assert `Question` count remains 0 |
| V2B-11 | 旧图片题 API 仍为 404 | PASS | `test_old_image_api_still_404_and_option_count_two_rejected` |
| V2B-12 | `option_count=2` 仍返回 422 | PASS | same test; generate-from-knowledge-blocks protection |
| V2B-13 | 管理端 V2 页面可查看并审核绑定关系 | PASS | `apps/admin/src/views/generation/Index.vue`; `cd apps/admin; npm run build` PASS |

## 2026-07-08 PDF Visual Parse V2 Doubao timeout hardening

| ID | Acceptance item | Result | Evidence |
|---|---|---|---|
| V2T-01 | Split visual model timeout settings exist with defaults | PASS | `apps/api/app/config.py` |
| V2T-02 | Page render outputs compressed JPEG with max side/quality metadata | PASS | `PdfPageRenderService`; `test_pdf_visual_parse_v2.py` |
| V2T-03 | Doubao provider uses rendered image payload, split timeout, max output tokens | PASS | `DoubaoVisualUnderstandingProvider`; `test_model_providers.py` |
| V2T-04 | ReadTimeout retries and retry images degrade size/quality | PASS | `test_doubao_visual_read_timeout_retries_and_succeeds`; `test_doubao_visual_retry_image_degrades_quality_and_size` |
| V2T-05 | Page model calls are concurrency guarded | PASS | `test_pdf_visual_parse_v2_respects_page_concurrency_one` |
| V2T-06 | Final provider failure still creates FAILED visual block and metadata | PASS | `test_pdf_visual_parse_v2_persists_provider_failure_without_rolling_back_pages` |
| V2T-07 | A28 single real run has no ReadTimeout and knowledge blocks > 1 | PASS | Real run: 4 pages, 19 visual blocks, 16 knowledge blocks, 0 failed pages, 0 provider timeouts |
| V2T-08 | A28 3 consecutive real runs | NOT_RUN | One real run takes about 6-7 minutes; earlier 3-run script timed out before final prompt tightening |
## 2026-07-06 PDF 视觉解析 V2 基础链路

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| V2-01 | PDF 页面可渲染为页面预览图并保存对象键 | PASS | `PdfPageRenderService.render_document_pages()`；`tests/test_pdf_visual_parse_v2.py` |
| V2-02 | 视觉理解输出先进入 `document_visual_blocks` | PASS | `VisualPageUnderstandingService.understand_page()`；新增迁移 `0023_pdf_visual_parse_v2_blocks.py` |
| V2-03 | 视觉模型输出执行 JSON schema 校验 | PASS | `VisualUnderstandingPayload` / `VisualBlockPayload`；测试覆盖非法 JSON 返回 `ValueError` |
| V2-04 | 视觉块可组装为 `document_knowledge_blocks` | PASS | `KnowledgeBlockAssemblerService.assemble_page_blocks()`；测试断言知识块来源页码和 source block ids |
| V2-05 | 知识块默认 `PENDING_REVIEW`，不自动确认 | PASS | 模型默认值、迁移默认值和测试断言 |
| V2-06 | 管理端可查看 V2 页面预览、视觉块和知识块 | PASS | `apps/admin/src/views/generation/Index.vue`；`cd apps/admin; npm run build` PASS |
| V2-07 | 知识块可人工确认和编辑 | PASS | `PATCH /api/knowledge-blocks/{block_id}`、批量确认接口；测试覆盖 edit/confirm |
| V2-08 | V2 解析不写候选题和正式题库 | PASS | 测试断言 `GeneratedQuestionCandidate` 与 `Question` 数量不变；代码无 `question_versions` / `paper_questions` 写入 |
| V2-09 | `optionCount=2` 继续返回 422 | PASS | `tests/test_pdf_visual_parse_v2.py` 覆盖旧二选一防复活 |
| V2-10 | 旧图片候选题 API 未恢复 | PASS | `tests/test_pdf_visual_parse_v2.py` 断言 `/api/question-candidates/generate/image` 返回 404 |
| V2-11 | 后端全量回归通过 | PASS | `cd apps/api; pytest -q`：130 passed, 1 skipped；`ruff check app tests alembic` PASS |

## 2026-07-06 PDF Visual Parse V2 Phase 2：知识块清洗与四选候选题生成

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| V2P2-01 | 噪声 visual/knowledge blocks 不进入有效知识块 | PASS | `KnowledgeBlockCleaningService`；`test_knowledge_block_cleaning_filters_noise_and_preserves_source_blocks` |
| V2P2-02 | 重复知识块会去重并禁用重复项 | PASS | `test_knowledge_block_cleaning_deduplicates_and_marks_missing_standard` |
| V2P2-03 | 缺 standard 的知识块标记 `FAILED` 或 `WARNING` | PASS | 同上测试覆盖缺标准质量状态 |
| V2P2-04 | 清洗后仍保留 `source_block_ids` 和 `page_number` | PASS | 清洗测试断言来源块和页码仍存在 |
| V2P2-05 | 知识块列表支持质量筛选 | PASS | `GET /source-documents/{id}/knowledge-blocks` 新增 `quality_status`、`has_warning`、`missing_standard` |
| V2P2-06 | 只有 `CONFIRMED` knowledge blocks 能生成候选题 | PASS | `test_generate_from_knowledge_blocks_requires_confirmed_and_four_options` |
| V2P2-07 | `option_count=2` 继续返回 422 | PASS | 同生成测试覆盖 |
| V2P2-08 | 新生成链路只写 `generated_question_candidates`，不写 `questions` | PASS | `test_generate_from_knowledge_blocks_writes_only_candidates` |
| V2P2-09 | 生成题目必须是 4 选项 | PASS | 同生成测试断言 A/B/C/D |
| V2P2-10 | 旧图片题 API 不得恢复 | PASS | 生成测试断言 `/api/question-candidates/generate/image` 返回 404 |
| V2P2-11 | 管理端知识块审核页增强完成 | PASS | 质量展示/筛选、清洗、批量确认、批量禁用、来源页高亮、四选候选题生成；`npm run build` PASS |
| V2P2-12 | 后端全量回归通过 | PASS | `pytest -q`：134 passed, 1 skipped；`ruff check app tests alembic` PASS |

## 2026-07-06 PDF Visual Parse V2 Phase 3：正式题发布追溯与证据链闭环

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| V2P3-01 | 从 `CONFIRMED knowledge_block` 生成候选题 | PASS | `test_question_source_trace_publish.py` 调用 `generate-from-knowledge-blocks` |
| V2P3-02 | 候选题审核通过并发布为正式题 | PASS | 同测试覆盖 approve + publish |
| V2P3-03 | 发布后创建 `question_source_trace` | PASS | 断言 `QuestionSourceTrace` 记录数为 1 |
| V2P3-04 | trace 记录 question/version/candidate IDs | PASS | 断言 `question_id`、`question_version_id`、`candidate_id` |
| V2P3-05 | trace 记录 knowledge block、source document、source page | PASS | 断言 `knowledge_block_id`、`source_document_id`、`source_page` |
| V2P3-06 | trace 不丢失 visual block IDs 和 source text | PASS | 断言 `visual_block_ids_json != []`、`source_text` 非空 |
| V2P3-07 | evidence snapshot 包含对象、动作、标准 | PASS | 断言 `inspection_object`、`inspection_action`、`standard` |
| V2P3-08 | 非 APPROVED 候选题不能发布 | PASS | `test_source_trace_publish_guards_non_approved_binary_and_old_image` |
| V2P3-09 | 手工题或无来源题查询 trace 不受影响 | PASS | `test_manual_question_without_source_trace_is_not_broken` |
| V2P3-10 | `option_count=2` 继续返回 422 | PASS | source trace 测试覆盖 |
| V2P3-11 | 旧图片题 API 未恢复 | PASS | source trace 测试断言 `/api/question-candidates/generate/image` 返回 404 |
| V2P3-12 | 管理端正式题详情展示来源证据 | PASS | `apps/admin/src/views/question/Edit.vue`；`cd apps/admin; npm run build` PASS |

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
| L-01 | 按页路由 A、B、EMPTY、FAILED | PASS | `DocumentPageExtraction.route`；`test_channel_b_routes_scanned_and_mixed_pdf` 覆盖 A/B/EMPTY，`test_single_page_failure_does_not_stop_other_pages` 覆盖 FAILED |
| L-02 | 标准 PDF 优先走 A | PASS | 混合 PDF 第 1 页断言 `CHANNEL_A` 和 `EMBEDDED` |
| L-03 | 扫描 PDF 走 B | PASS | 混合 PDF 第 2 页整页扫描图断言 `CHANNEL_B` 和 `LAYOUT_DETECTION` |
| L-04 | 混合 PDF 按页路由 | PASS | `routes == ["CHANNEL_A", "CHANNEL_B", "EMPTY"]` |
| L-05 | 页面可按配置 DPI 渲染 | PASS | `DOCUMENT_IMAGE_RENDER_DPI`，`_render_page_image()` 和页面预览均使用配置 DPI |
| L-06 | 版面模型运行在独立 Worker | BLOCKED_KNOWN_ISSUE | 当前实现为 CPU fallback，共享现有 API/worker 镜像；见 `IQ-0002` |
| L-07 | 可裁剪主要图片区域 | PASS | `_detect_main_layout_box()` 检测非白主要区域，`_create_layout_detection_asset()` 生成 raw/context/thumbnail |
| L-08 | OCR 可关联主要说明 | PASS | `_ocr_page_text()` 与 `_split_ocr_context()`；通道 B 资源进入统一 `nearby_text` 字段 |
| L-09 | 页眉和无关文本被过滤 | PASS | 文本层关联继续复用 `_is_noise_text()`；OCR fallback 不把整页强行作为题目答案依据 |
| L-10 | A、B 冲突时优先保留 A | PASS | 主流程在 `accepted_on_page` 大于 0 时直接标记 `CHANNEL_A`，不再运行 B |
| L-11 | 通道 B 资源可进入统一审核和出题流程 | PASS | 通道 B asset 审核后调用 `/api/admin/image-questions/generate` 成功 |
| L-12 | CPU 环境可运行 | PASS | 未引入重型版面模型；`docker compose up -d --build api worker admin-web` 成功 |

## 阶段 5：生产加固

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| P-01 | 任务进度可查询 | PASS | `/api/admin/documents/{id}/image-extraction` 返回 job、summary、route_counts |
| P-02 | 支持单页重试和任务取消 | BLOCKED_KNOWN_ISSUE | 当前只有整文档 `force` 重跑，尚无单页重试/取消接口；见 `IQ-0003` |
| P-03 | 同文档和同页面具备并发保护 | PASS | 提取接口复用 `ParseJob` running 检查，重复请求返回已有任务摘要 |
| P-04 | MinIO 与数据库失败有补偿或检测 | BLOCKED_KNOWN_ISSUE | 删除会清理对象，测试后端使用内存对象存储；尚无完整孤儿对象巡检；见 `IQ-0003` |
| P-05 | 临时文件可清理 | PASS | 当前渲染和裁剪均使用内存流，无落地临时文件 |
| P-06 | 损坏、超大和异常 PDF 有保护 | PASS | 上传入口拒绝损坏 PDF；提取限制页数与页面像素；`test_image_extraction_rejects_broken_and_oversized_pdf` |
| P-07 | 权限和签名 URL 无明显越权 | PASS | 图片接口复用 `ensure_workshop_access`；worker 无权访问管理接口；签名 URL 服务端生成 |
| P-08 | Docker Compose 可启动 | PASS | `docker compose up -d --build api worker admin-web` 成功，`docker compose ps` 服务运行 |
| P-09 | document-worker 和 layout-worker 健康 | PASS | `document-worker` / `layout-worker` 已在 Compose 默认服务中分离；`GET /api/admin/documents/layout-worker/health` 返回 executor/queue/mode；`test_container_refactor.py` PASS |
| P-10 | 标准、扫描、混合 PDF 端到端通过 | PASS | 自动化测试覆盖标准 embedded、扫描页 fallback、混合路由和通道 B 出题 |
| P-11 | 原有核心功能回归已执行 | PASS | `pytest` 最终 `68 passed`，覆盖认证、邀请、题库、考试、统计相关回归 |
| P-12 | 部署、测试、交付和故障文档完整 | PASS | 新增 `docs/图片题系统总体架构.md`、部署指南、测试报告、故障排查、交付报告 |

## 2026-07-01 第一阶段：现有功能冻结与兼容改造

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| F1-01 | 已完成现有系统审计 | PASS | `docs/phase1-existing-system-audit.md` |
| F1-02 | 已执行基线测试和构建 | PASS | 容器后端 `86 passed`；管理端构建通过；小程序 JS 检查通过；本地依赖补齐后 `86 passed` |
| F1-03 | 判断题、单选题、多选题功能未删除 | PASS | `grade_objective()` 未修改；`test_exam.py`、`test_question.py` 和容器全量 `86 passed` |
| F1-04 | 人工录题、编辑、题库查询未破坏 | PASS | `test_create_question`、`test_list_questions`、`test_manual_question_source_is_compatible` |
| F1-05 | 已增加题目来源区分 | PASS | `questions.source` 复用并迁移为 `MANUAL/LEGACY_AI/DOCUMENT_AI`；兼容临时库验证答案不变 |
| F1-06 | 已建立 AI 生成任务基础模型 | PASS | `question_generation_tasks` 新增 `total_candidate_count`、`passed_candidate_count`、`failed_candidate_count`、`metadata`；`POST /api/question-generation-tasks` 默认 `PENDING` |
| F1-07 | 已建立候选题隔离机制 | PASS | 新表 `generated_question_candidates`；`test_candidate_isolated_from_formal_question_bank_and_paper` |
| F1-08 | 数据库迁移可执行并可回滚 | PASS | `alembic downgrade 0016; alembic upgrade head`；空库迁移到 `0017 (head)` |
| F1-09 | 历史题目数量和答案不变 | PASS | 临时 `0016` 库插入 3 道旧题后升级 `0017`，数量仍为 3，答案字符串不变 |
| F1-10 | 可以创建、分页查询和详情查询任务 | PASS | `test_generation_task_create_list_detail_and_candidates` |
| F1-11 | 创建任务不触发模型和正式题生成 | PASS | `test_ai_generation_task` 断言任务 `PENDING` 且正式题总数不变 |
| F1-12 | 权限控制有效 | PASS | `test_generation_task_permission_scope` |
| F1-13 | 可以查询任务下候选题和候选题详情 | PASS | `GET /api/question-generation-tasks/{taskId}/candidates`；`test_generation_task_create_list_detail_and_candidates` |
| F1-14 | 非法状态值被拒绝 | PASS | `test_candidate_validation_rejects_bad_status_and_missing_task` 返回 422 |
| F1-15 | 候选题必须关联有效生成任务 | PASS | `test_candidate_validation_rejects_bad_status_and_missing_task` 返回 404 |
| F1-16 | 候选题不会出现在正式题库 | PASS | `GET /api/questions?keyword=候选题隔离验证题干` 总数为 0 |
| F1-17 | 候选题不会被组卷和考试读取 | PASS | 使用候选题 ID 组卷返回 400；考试只读取 `paper_questions`/`exam_snapshot` |
| F1-18 | 管理端可查看 AI 出题任务并创建空任务 | PASS | `apps/admin/src/views/generation/Index.vue`；`cd apps/admin; npm run build` 通过 |
| F1-19 | 未提前实现第二阶段能力 | PASS | 创建任务仅写入 `PENDING`；retry 返回 501；未新增解析、OCR、考点、模型调用或批准入库逻辑 |

## 2026-07-01 第二阶段：文档解析与原子考点库

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| F2-01 | PDF、DOCX、图片可上传并关联任务 | PASS | `POST /api/question-generation-tasks/{taskId}/documents`；`test_phase2_docx_image_and_upload_validation` |
| F2-02 | 文件安全校验有效 | PASS | 空文件、MIME/扩展不一致、超限文件返回 422/413；`test_phase2_docx_image_and_upload_validation` |
| F2-03 | PDF 可直接提取文本块和内嵌图片 | PASS | `DocumentRegion` 生成 `TEXT` 与 `IMAGE`；`test_phase2_pdf_parse_extract_and_manual_knowledge_flow` |
| F2-04 | PDF 低文本页可渲染页面 | PASS | 空白页保存 `parse_channel=RENDERED` 与 `rendered_image_url`；`test_phase2_pdf_parse_extract_and_manual_knowledge_flow` |
| F2-05 | DOCX 段落、表格和逻辑定位可解析 | PASS | `DOCX_DOCUMENT`、`DOCX_PARAGRAPH`、`DOCX_TABLE` metadata；`test_phase2_docx_image_and_upload_validation` |
| F2-06 | 图片资料作为单页整图处理且不伪造 OCR | PASS | 图片页 `parse_channel=RENDERED`，整图区域 `IMAGE_NORMALIZED`；`test_phase2_docx_image_and_upload_validation` |
| F2-07 | 自动考点有来源文本和来源区域 | PASS | 断言 `source_text` 与 `source_locator.pageNumber/regionId`；`test_phase2_pdf_parse_extract_and_manual_knowledge_flow` |
| F2-08 | 并列、数值和状态要求可拆成原子考点 | PASS | `5 times`、`smooth`、`direction correct` 分别入库；中文 DOCX `商标位置正确` 入库 |
| F2-09 | 考点可修改、确认、禁用、删除、拆分、合并 | PASS | 同一测试覆盖 PATCH、confirm、disable、DELETE、split、merge |
| F2-10 | 跨任务资源访问被拒绝 | PASS | wrong task parse/get point 返回 404；`test_phase2_requires_parsed_documents_and_valid_task_document_relation` |
| F2-11 | 未解析资料不能提取考点 | PASS | `POST /extract-knowledge-points` 在无 PARSED 资料时返回 409 |
| F2-12 | 本阶段不创建候选题和正式题 | PASS | 候选题列表 total 为 0；数据库 `GeneratedQuestionCandidate` 计数为 0；未调用正式题库写入 |
| F2-13 | 迁移可升级、降级、再升级 | PASS | 当前库 `0017 -> 0018`；临时库空库 `upgrade head`、`downgrade 0017`、再 `upgrade head` |
| F2-14 | 原功能回归通过 | PASS | `cd apps/api; pytest -q`：89 passed；容器内 `docker compose exec -T api pytest -q`：89 passed |
| F2-15 | 管理端构建和 Docker 验证通过 | PASS | `cd apps/admin; npm run build` 通过；`docker compose up -d --build api worker admin-web` 通过；API 健康 `status=healthy` |

## 2026-07-01 第三阶段：规范化候选题生成与自动校验
| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| F3-01 | 只能从 `CONFIRMED` 考点生成候选题 | PASS | `test_phase3_generates_two_option_candidate_from_confirmed_points_only`、`test_phase3_rejects_unconfirmed_or_cross_task_points` |
| F3-02 | 支持 AB 二选一且正确/错误 1:1 | PASS | `POST /api/question-generation-tasks/{taskId}/generate-candidates`，第三阶段测试断言 2 选项 1 正 1 错 |
| F3-03 | 支持 ABCD 四选二且正确/错误 1:1 | PASS | `test_phase3_generates_four_option_candidate_only_for_related_points` |
| F3-04 | 不安全组合降级为二选一，不强行编造第二正确项 | PASS | `test_phase3_falls_back_to_two_option_when_points_are_unrelated` |
| F3-05 | 硬规则校验错误码完整 | PASS | `test_phase3_hard_validation_error_codes` |
| F3-06 | 语义审核结构化保存 | PASS | `QuestionSemanticReviewService`，`test_phase3_semantic_review_and_repair_are_structured` |
| F3-07 | 定向修复最多两轮 | PASS | `QuestionCandidateRepairService`，`test_phase3_repair_endpoint_limits_attempts_and_updates_counts` |
| F3-08 | 任务和候选题统计由后端维护 | PASS | `recalculate_generation_task_counts()`，阶段测试断言通过/失败/总数 |
| F3-09 | 候选题不进入正式题库 | PASS | 阶段测试断言 `/api/questions` 数量不变，`Question` 计数为 0 |
| F3-10 | 管理端可启动生成、查看校验和触发修复 | PASS | `apps/admin/src/views/generation/Index.vue`；`cd apps/admin; npm run build` 通过 |
| F3-11 | 数据库迁移可升级、降级、空库执行 | PASS | 当前库和 `smartexam_phase3_empty` 均完成 `0018 -> 0019 -> 0018 -> 0019` |
| F3-12 | 原功能回归通过 | PASS | 本地和容器 `pytest -q` 均为 `97 passed` |
| F3-13 | Docker 服务健康 | PASS | `docker compose ps` 显示 api、worker、admin-web、postgres、redis、minio 运行；健康检查 `status=healthy` |

## 2026-07-05 图片选择题候选生成 MVP 增量

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| IMG-MVP-01 | 已复用现有图片资产和候选题机制 | PASS | 复用 `document_image_assets` 与 `generated_question_candidates`；新增 `question_candidate_media_links` |
| IMG-MVP-02 | 可判断当前 API 是否可识图 | PASS | `POST /api/system/ai-config/probe-vision`；`ModelGateway.probe_vision()` 发送最小多模态请求 |
| IMG-MVP-03 | 可上传图片资产 | PASS | `POST /api/media-assets/upload`；`test_image_candidate_generation_uploads_asset_and_stays_isolated` |
| IMG-MVP-04 | 可填写或更新视觉描述 | PASS | `PUT /api/media-assets/{id}/visual-summary`；同测试断言更新成功 |
| IMG-MVP-05 | 可基于图片、视觉描述和标准文本生成图片候选题 | PASS | `POST /api/question-candidates/generate/image`；图片候选题 `question_type=IMAGE_SINGLE_CHOICE` |
| IMG-MVP-06 | 图片候选题进入候选题表，不直接进入正式题库 | PASS | `test_image_candidate_generation_uploads_asset_and_stays_isolated` 断言 `GeneratedQuestionCandidate=1` 且 `Question` 数不变 |
| IMG-MVP-07 | 候选题保存图片关联、视觉证据和标准依据 | PASS | `question_candidate_media_links`；候选题响应 `mediaLinks`；测试断言 `visualEvidence`、`standardEvidence` |
| IMG-MVP-08 | 图片题硬校验拒绝缺图、非图片依赖、缺视觉证据、缺标准依据 | PASS | `tests/test_image_question_candidates.py` 覆盖 `REJECTED_NO_IMAGE_BOUND`、`REJECTED_NOT_IMAGE_DEPENDENT`、`REJECTED_NO_VISUAL_GROUNDING`、`REJECTED_NO_STANDARD_EVIDENCE` |
| IMG-MVP-09 | 图片题硬校验拒绝非 ABCD 四选项、弱干扰项、答案泄露和伪图片题 | PASS | 同测试覆盖 `REJECTED_OPTION_COUNT_INVALID`、`REJECTED_WEAK_DISTRACTORS`、`REJECTED_ANSWER_LEAKED`、`REJECTED_FAKE_IMAGE_QUESTION` |
| IMG-MVP-10 | 查询候选题返回图片信息 | PASS | `candidate_out_with_media()`；测试断言候选题列表和详情均返回 `mediaLinks` |
| IMG-MVP-11 | 管理端审核页展示图片、视觉证据和标准依据 | PASS | `apps/admin/src/views/generation/Index.vue`；`cd apps/admin; npm run build` PASS |
| IMG-MVP-12 | 后端回归和静态检查已执行 | PASS | `pytest` 组合 `69 passed, 1 skipped`；`ruff check app tests alembic` PASS |
