# AI 图片题系统已知问题

## 使用规则

同一问题最多进行两次实质性修复。两次修复仍失败时：

- 状态设为 `BLOCKED_KNOWN_ISSUE`；
- 保留真实失败测试和日志；
- 只跳过直接受阻任务；
- 继续推进不依赖该问题的任务；
- 不得伪造通过。

## 问题表

| 编号 | 阶段 | 状态 | 问题 | 根因判断 | 已处理 | 影响范围 | 临时规避 | 后续建议 |
|---|---:|---|---|---|---|---|---|---|
| IQ-0007 | 管理端双 API 独立配置 | BLOCKED_KNOWN_ISSUE | 桌面/移动 Playwright DOM smoke 无法执行 | 本机只有临时 `npx playwright` CLI，仓库未安装测试 runner；项目为 ESM，runner 未向项目模块解析器暴露 `@playwright/test` 或 `playwright/test` | 第一次改 CommonJS 为 ESM；第二次改用 CLI 自带导入路径；两次均在测试收集阶段失败并保留真实日志摘要 | 不影响前端生产构建、API、配置持久化、Worker 或容器运行；仅缺少浏览器 DOM、溢出和控制台自动验收证据 | 使用 `http://localhost:5174/system` 人工检查；当前接口、构建和静态响应式规则均已验证 | 后续独立引入并锁定 `@playwright/test` 开发依赖、Edge project 配置与登录 fixture，再执行 1440x1000 / 390x844 smoke |
| IQ-0006 | PDF Visual Parse V2 MiniMax switch | RESOLVED | MiniMax 首次真实文本、小图片和单页视觉解析请求均返回 `402 insufficient_balance_error (1008)` | 首次 Key 在 `https://api.minimax.chat/v1/models` 鉴权成功并可列出 `MiniMax-M3`，但生成接口被账户余额拦截；补充 API/余额后恢复 | 已将视觉 Provider 切到 MiniMax，新增 opt-in 联通测试，容器内 API/worker 均确认读取 MiniMax 配置；补充 API 后真实文本、小图片和单页视觉解析 3 项通过 | PDF Visual Parse V2 真实模型调用已恢复；Mock/单元测试、编排、重试和取消逻辑不受影响 | 无需规避；若再次失败，先跑 `/models` 探测和 `RUN_MINIMAX_CONNECTIVITY_TESTS=1 pytest tests/test_minimax_visual_connectivity.py -q` 区分鉴权/余额/请求格式 | 密钥已在对话中暴露，验收后建议在 MiniMax 控制台轮换 Key，并避免在共享记录中粘贴明文 |
| IQ-0005 | C3 | RESOLVED_WORD | IMAGE_TO_TEXT Word 导出已嵌入题干图片，PDF 导出仍未单独实现 | Phase C3 初始边界未做导出嵌图；后续补充 Word 导出从试卷快照 `question_image.storage_key` 读取稳定对象 bytes 并嵌入 docx | `paper_export_service.py::build_paper_docx()` 支持题干图片；导出接口不传/不写 presigned URL；新增导出回归测试 | 在线题库、试卷预览、考试下发、小程序展示和 Word 导出可展示图片；若后续新增 PDF 导出仍需适配嵌图 | 现有导出入口为 Word，已可使用；PDF 导出仍按后续独立能力处理 | 若新增 PDF 导出，应继续从 `question_image.storage_key` 读取 bytes，禁止使用或持久化 presigned URL |

## 2026-07-08 Notes
- 2026-07-21 文本二选一答案位置随机与均衡修复：未新增开放问题。数据库确认 STANDARD A=109/B=3、EASY A=30/B=0；新生成链路已在持久化前重排并同步选项 key、正确标记和答案键，批量通过题目的 A/B 数量差不超过 1，repair 保留原位置。专项 23 passed，文本相关 78 passed，后端全量 311 passed、4 skipped；容器专项 22 passed、1 skipped，显式 Mock 的 Phase 2 回归 25 passed。容器首次合并运行时有 1 个四选二 Mock 前提用例因继承真实 Provider 而失败，明确 Mock 后通过，未登记为产品问题。无数据库迁移，按用户明确要求未创建 Git 提交。
- 2026-07-21 文本二选一 STANDARD / EASY 难度选择：未新增开放问题。difficulty 复用候选题 metadata/validation_result，无数据库迁移；EASY Prompt、三条硬校验、repair/revalidate 保持、前后端覆盖隔离和管理端选择/显示已完成。专项本机 20 passed，API 容器 19 passed、1 个管理端源码契约测试因镜像不包含 `apps/admin` 明确 skip；该测试已在本机真实通过，管理端生产构建和运行镜像产物检查通过。后端全量 308 passed、4 skipped。按用户明确要求未创建 Git 提交。
- 2026-07-21 考试下发随机设置透传修复：未新增开放问题。图片二选一生成服务本身已打乱并重标 A/B，现场未删除候选题分布为 A=3、B=8；实际断点是考试下发页面未展示或提交后端已有的 `shuffle_questions` / `shuffle_options`。审核工作台和考试下发均已默认开启，支持人工关闭并继承试卷配置；管理端构建、容器部署、运行产物与健康检查均通过。
- 2026-07-15 管理端文件上传 413 修复：未新增开放问题。根因为 admin-web Nginx 未配置 `client_max_body_size`，超过默认约 1 MiB 的 multipart 请求在进入 API 前被拒绝；现已设为 105 MiB 以匹配后端 100 MB 文件上限，并防止两个上传入口的已提示异常继续上抛为整页错误。管理端构建、admin-web 重建、实际 5.13 MB 代理请求、API health 和相关后端 4 项测试均通过。
- 2026-07-14 管理端双 API 独立配置：页面、双通道接口、加密保存、运行时加载、全量回归与容器构建已完成；浏览器自动化 runner 缺失按两次修复规则登记 `IQ-0007`，阶段状态为 `COMPLETED_WITH_KNOWN_ISSUES`，未伪造双视口通过。
- 2026-07-13 V2 审核工作台四步骤视觉与交互重构：未新增开放问题。仅调整管理端页面信息架构、四步流程导航、资料栏折叠、视觉层级和响应式布局；所有既有业务事件、API、请求参数和状态语义保持不变。管理端构建、admin-web 容器重建、1920/390 双视口溢出检查和四步骤点击 smoke 均通过。
- 2026-07-13 图片二选一 / 四选二候选题生成增量：未新增开放问题。`IMAGE_BINARY_SINGLE` 与 `IMAGE_FOUR_CHOOSE_TWO` 已接入当前 V2 图片候选题生成、候选题强校验、管理端审核入口、生成题数控制和正式题发布承载；图片候选题生成后可继续追加，重复判断细化到图片知识单元；候选题删除边界已改为未组卷且无作答结果即可删除，已入库但未组卷会同步移出正式题库，已组卷或已有作答结果继续拒绝；旧图片接口仍保持 404，无显式 mode 的 `option_count=2` 仍返回 422。
- 2026-07-13 文本二选一 / 四选二生成 Phase 3-MVP：未新增开放问题。管理端显式模式选择、候选题编辑/校验、批准/发布前强校验、正式题入库字段保留和试卷预览可见闭环已完成；本阶段未修改小程序、判分、Prompt、真实模型 Provider 或导出。
- 2026-07-13 文本二选一 / 四选二生成 Phase 2：未新增开放问题。显式二选一与四选二已接入 Knowledge Block 文本候选题生成、Provider DTO、Prompt schema、硬校验、skip reason 统计和有界 repair；本阶段未调用真实模型，未修改管理端、小程序、判分、组卷或导出。
- 2026-07-13 文本二选一 / 四选二生成 Phase 1：未新增开放问题。领域字段、迁移、Schema 与兼容规则已落地；显式新模式暂不调用模型生成，后续 Phase 2 接 Prompt 与 JSON Schema。
- 2026-07-13 数据库模型、Alembic Head 与生产代码访问一致性修复：未新增开放问题。旧 learning/grading/exam/paper 入口已收口为 410；SQLAlchemy metadata 不再注册本批次确认删除的旧表；正式考试快照判分、全量后端测试、空库迁移、管理端构建、小程序 JS 检查和 Docker 重建均通过。
- 2026-07-12 工号即工人登录账号邀请注册改造：未新增开放问题。迁移会明确阻断空工号、LEGACY-*、规范化重复、账号占用、异常绑定和无档案 WORKER User；兼容期继续保留 users.employee_no、phone、workshop_id、team_id、position_id。
- 2026-07-12 培训资料上传移除旧解析并接入 V2：未新增开放问题。上传页现只保存 PDF，不创建旧解析任务或文字切块；V2 工作台关联已有资料后可直接完成视觉解析。
- 2026-07-12 文本知识块动态 1–3 题与完整覆盖修复：未新增开放问题。现场只生成 2 道文本题的根因是 13 道图片题被错误计入文本覆盖，且旧服务禁止同块多题；现已隔离两类覆盖、按每块内容动态生成 1–3 题，并对 Provider 数量不足执行补调和显式失败记录。
- 2026-07-12 V2 审核工作台多余空白移除：未新增开放问题。移除固定高度和双栏等高拉伸后，机器解析右栏收缩到 485px、知识块右栏收缩到 555px，内容到底部仅保留 15px 正常内边距。
- 2026-07-12 V2 审核工作台交互与底部对齐：未新增开放问题。四阶段流程可直接导航，桌面端左右面板实测底部差值为 0px，760px 窄屏无横向溢出；仅修改管理端布局与交互，不改变后端接口和业务状态语义。
- 2026-07-12 图片题按图片知识范围动态出题：未新增开放问题。旧逻辑从整份文档抽取干扰项导致跨对象内容混入；现按图片 occurrence 聚合、每图动态 1–3 题、每题只引用一个图片绑定知识块，并对跨知识块及主题不一致选项进行硬拦截。
- 2026-07-12 图片题同图多绑定重复误判修复：未新增开放问题。现场批量批准失败源于同一图片资产绑定多个知识块时重复检测优先使用 asset 身份，现改为优先按 sourceImageReferenceId，并补充同 asset 不同绑定可批准回归。
- 2026-07-12 候选题生成入口互斥修复：未新增开放问题。文本与图片候选题生成入口已拆分 loading 状态并加互斥保护，避免一个入口触发时另一个入口同步显示或被并发触发。
- 2026-07-12 V2 候选题闸门体验重构：未新增开放问题。仅调整管理端候选题闸门的信息架构与筛选/批量操作展示；未修改后端发布链路、旧图片题 API、二选一限制、正式题发布逻辑、小程序或判分语义。
- 2026-07-11 PDF Visual Parse V2 视觉模型切换 MiniMax：`IQ-0006` 已解决。首次真实生成调用被 MiniMax 账户余额 402 拦截；补充 API/余额后文本、小图片和单页视觉解析联通测试 3 passed。
- 2026-07-11 PDF Visual Parse V2 停止解析：未新增开放问题。新增 `POST /api/source-documents/parse-tasks/{task_id}/cancel`、V2 worker 协作式取消检查、资料列表 `active_parse_task` 和工作台“停止解析”按钮；`IQ-0003` 更新为部分解决，单页重试与 MinIO 孤儿对象巡检仍保留。
- 2026-07-11 从当前题库人工选题组卷：未新增开放问题。新增草稿试卷从已发布题库选择和继续追加题目的入口，追加接口复用正式题快照与图片预览链路，不修改候选题发布、判分或旧图片题 API。
- 2026-07-11 知识块候选题校验修正：未新增开放问题。删除无法可靠处理反向题的 `ANSWER_NOT_GROUNDED` 和容易按长度差异误伤有效操作题的 `CORRECT_OPTION_LENGTH_BIAS`；知识块题修复/重新校验已按来源路由回知识块校验器，不再要求 `knowledge_point_ids`。
- 2026-07-11 PDF Visual Parse V2 重试降级透传修复：未新增开放问题。外层 attempt 现已驱动Minimax M3 Provider 的两档图片、prompt、token 和 read timeout，并累计 attempt history；软删除资料任务快速取消。`IQ-0004` 继续保留真实Minimax M3多次长跑验证，不将自动化结果冒充真实 provider 验收。
- 2026-07-11 混合组卷数量与题干表述修复：未新增开放已知问题。混合组卷已分别控制普通题和图片题数量；新题在生成及批准边界清理内部来源措辞，历史题通过显式审计操作同步候选题、正式题、版本和试卷快照。组合测试中的 3 个旧用例因当前环境真实Minimax M3连续请求失败而未产生可清洗知识块，保留为真实环境失败，不计入本次通过结果。
- 2026-07-11 图片题重复调用提示与前端路由恢复：未新增开放已知问题。4 道图片题均已存在候选记录，重复生成属于幂等跳过；提示已改为信息。题库菜单不跳转源于已打开旧页面引用部署前哈希模块，现增加路由自动刷新恢复和 Nginx 缓存边界。
- 2026-07-11 图片题审批与组卷数量修复：未新增开放已知问题。现场 4 道不同图片的候选题因共用通用题干被旧重复检测互判为 `EXACT_DUPLICATE`，现已按图片资产/绑定隔离重复比较；组卷页的可用总数、当前题量和模式切换默认值已修正。
- 2026-07-11 V2 工作台图片题独立入口：未新增开放已知问题。现场确认按钮不可用是因为 4 条图片绑定均为 `PENDING_REVIEW`，且当前工作台遗漏绑定审核入口；现已补充逐条确认/驳回、待确认计数及“确认后继续生成”流程。文字题按知识块、图片题按图片绑定分别去重，同一知识块的两种候选题不再互相遮蔽。`IQ-0005` 仍只影响 Word/PDF 导出嵌图。
- 2026-07-10 V2 工作台轮询与候选题幂等修复：未新增开放已知问题。真实日志确认任务并非 worker 死锁，而是工作台在 180 秒停止轮询、Minimax M3请求延迟返回 429，以及候选生成缺少按知识块覆盖去重共同造成；对应自动化和前端构建已通过。
- 2026-07-10 PDF Visual Parse V2 Minimax M3限流可见状态修复：未新增开放已知问题。自动化已覆盖 429、超时、JSON 输出异常、永久 400、连续 429、串行 4 页和状态持久化；`IQ-0004` 的真实 provider 多次长跑验证仍按原记录保留。
- IQ-0004 | PDF Visual Parse V2 timeout hardening | OPEN_VERIFICATION | Three consecutive real A28 Doubao runs were requested as an acceptance target, but one full real run takes about 6-7 minutes. After prompt/output tightening, one real A28 run passed with 4/4 successful pages, 19 visual blocks, 16 knowledge blocks, 0 failed pages, and 0 provider timeouts. Continue manual or scheduled 3-run verification after rebuilding the API container.
| IQ-0001 | 0 | OPEN | 旧学习/阅卷接口仍引用已清理旧表 | `learning.py`、`grading.py`、旧 `paper.py` 仍引用 `wrong_questions`、`favorite_questions`、`grading_tasks`、`submissions`、`paper_items` 等旧表 | 阶段 0 只做基线审计；图片题链路避开旧接口 | 调用旧学习/阅卷接口可能 500；当前图片题主链路不依赖 | 使用 `questions`、`paper_versions`、`exam_tasks` 主链路 | 删除旧路由或补迁移恢复必要表，并补接口测试 |
| IQ-0002 | 4 | PARTIALLY_RESOLVED | 通道 B 已运行在独立 layout-worker，但仍是 CPU fallback | 2026-07-10 已新增独立 `layout-worker` 镜像、Compose 服务和 `layout` 队列；尚未接入 Paddle/专业版面模型 | 已提供 `/api/admin/documents/layout-worker/health`，Compose 默认启动 `document-worker` 与 `layout-worker`；`parse-v2` 可在 Docker 中提交到 layout queue | 不影响当前扫描页 fallback、审核和 AI 出题；复杂版面质量仍受 CPU fallback 限制 | 使用人工裁剪修正不准的通道 B 结果；控制 `LAYOUT_WORKER_CONCURRENCY`、DPI 和页数限制 | 后续接入专业版面模型，并补充模型缓存、模型健康检查和真实复杂版面回归 |
| IQ-0003 | 5 | PARTIALLY_RESOLVED | V2 任务取消已实现；单页重试和 MinIO 孤儿对象巡检未完整实现 | 已有整文档 force 重跑、删除对象清理、任务状态查询和 V2 协作式取消；仍缺少单页重试与完整对象巡检/补偿任务 | 已增加 route_counts、页数/像素限制、损坏 PDF 防护、健康检查、V2 取消接口、取消 metadata、工作台停止按钮和取消回归测试 | 大文件/慢模型任务可人工停止；单页级恢复和存储运维巡检仍影响失败后的精细化维护 | 使用工作台“停止解析”取消长跑任务；失败后可整文档重跑；异常资源可通过审核页删除 | 增加单页重试、MinIO 孤儿对象巡检命令和补偿任务 |

## 阶段更新

- 2026-07-10 Phase C3 IMAGE_TO_TEXT 正式发布、试卷快照与考试展示兼容：新增 `IQ-0005`。正式题和考试链路已保存稳定 `question-bank/...` 图片对象并动态返回预签名 URL；Word/PDF 导出嵌图按本阶段边界保留为后续独立工作。

- 2026-07-10 容器重构：`IQ-0002` 的“无独立 layout-worker”部分已处理。新增 `document-worker` / `layout-worker` Compose 服务、独立 `infra/docker/Dockerfile.layout-worker`、Celery `document` / `layout` 队列路由、`parse_visual_document_v2` 任务、`PDF_VISUAL_PARSE_EXECUTOR` 切换和 `/api/admin/documents/layout-worker/health`。当前仍为 CPU fallback，专业版面模型未接入，故问题状态为 `PARTIALLY_RESOLVED`。

- 2026-07-09 Phase B 基于标注页面图的图片资产与知识块绑定：未新增开放已知问题。`source_document_image_references`、候选对生成、标注页面图、绑定 provider 边界、强校验、审核 API、管理端确认/驳回入口已完成；本阶段不生成图片候选题、不写正式题库，旧图片题 API 仍为 404，`option_count=2` 仍拒绝。

- 2026-07-07 PDF Visual Parse V2 Phase 4：未新增开放已知问题。真实模型 provider adapter 和 mock provider 已接入；真实 API 不可用或未配置 API Key 不阻塞 mock 测试。管理端 provider 展示留作后续 UI 稳定增强。

- 2026-07-06 PDF Visual Parse V2 Phase 3：未新增开放已知问题。正式题发布追溯链路已完成，`question_source_traces` 保存候选题、knowledge block、visual blocks、source document、PDF 页码/bbox 与发布时证据快照；未恢复旧图片题 API 或旧二选一链路。

- 2026-07-06 PDF Visual Parse V2 Phase 2：未新增开放已知问题。知识块清洗与四选候选题生成闭环已完成；生成入口只接受 `option_count=4` 和 `CONFIRMED` 知识块，只写 `generated_question_candidates`，未恢复旧图片题或旧二选一链路。

- 2026-07-06 PDF 视觉解析 V2 基础链路：未新增开放已知问题。V2 只写入 `document_visual_blocks` 与 `document_knowledge_blocks`，知识块默认待审核；未恢复旧图片题生成、旧图片候选题 API 或旧二选一生成链路。

- 2026-07-06 旧二选一题与旧图片题链路清洗：未新增开放已知问题。旧图片题生成、旧图片候选题、旧二选一/ChoiceQuestionPipeline 链路已从 API、服务、前端入口和测试中移除；基础图片资产模型暂保留用于迁移兼容。

- 2026-06-24 阶段 2：未新增已知阻塞问题。
- 2026-06-24 阶段 3：发现 `0016` 迁移外键约束名超过 PostgreSQL 63 字符限制，第一次修复后迁移和全量回归通过，未登记为开放问题。
- 2026-06-24 阶段 4/5：新增 `IQ-0002`、`IQ-0003`，不阻塞当前图片题第一版验收，但属于生产增强项。
- 2026-07-01 第一阶段现有功能冻结与兼容改造：未新增开放已知问题。旧 `fitz` 本地缺失为环境依赖未安装，执行 `cd apps/api; pip install -e ".[dev]"` 后本地全量测试通过，未登记为代码问题。
- 2026-07-01 第二阶段文档解析与原子考点库：未新增开放已知问题；两次修复后仍失败的问题为无。

- 2026-07-01 第三阶段规范化候选题生成与自动校验：未新增开放已知问题；连续两次修复仍失败的问题为无。PowerShell `&&` 组合迁移命令失败属于命令分隔符使用问题，迁移改为单条命令后全部通过，未登记为代码问题。
- 2026-07-02 第四阶段考点覆盖、人工审核、正式入库与验收演示：未新增开放已知问题；连续两次修复仍失败的问题为无。真实甲方资料现场演示尚需按 `docs/phase4-demo-script.md` 执行并补录真实验收数字，当前自动化 Mock Provider 端到端已通过。
- 2026-07-05 图片选择题候选生成 MVP 增量：未新增开放已知问题；连续两次修复仍失败的问题为无。当前 API 若未通过 `/api/system/ai-config/probe-vision` 识图探测，系统要求管理员提供人工 `visualSummary` 后再生成图片候选题，该行为为明确降级路径，不伪造模型识图结果。
