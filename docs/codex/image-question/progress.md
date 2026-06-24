# AI 图片题系统任务进度

更新时间：2026-06-24

## 当前状态

- 当前阶段：4
- 当前阶段文件：`04-layout-ocr-channel-b.md`
- 总体状态：IN_PROGRESS
- 当前分支：`feat/v1.0-full-delivery`
- 最近已完成阶段：阶段 3 AI 图片题生成闭环
- 当前负责人：Codex

允许的总体状态：

- NOT_STARTED
- IN_PROGRESS
- COMPLETED
- COMPLETED_WITH_KNOWN_ISSUES
- BLOCKED

## 阶段状态

| 阶段 | 名称 | 状态 | 提交 | 测试结果 |
|---:|---|---|---|---|
| 0 | 基线审计 | COMPLETED_WITH_KNOWN_ISSUES | `57c9664` | 后端 59 passed；ruff 通过；管理端构建通过；小程序 JS 语法检查通过 |
| 1 | 通道 A | COMPLETED | `4e47a40` | 后端 62 passed；ruff 通过；PostgreSQL 当前库与空库迁移到 `0015 (head)`；A28 前 4 页抽样通过 |
| 2 | 审核工作台 | COMPLETED | `ad86492` | 后端 64 passed；ruff 通过；管理端构建通过；API 健康检查通过 |
| 3 | AI 图片题 | COMPLETED | 本阶段提交 | 后端 66 passed；ruff 通过；Alembic `0016 (head)`；管理端构建通过；小程序 JS 语法检查通过；Docker 服务健康 |
| 4 | 通道 B 与 OCR | PENDING | - | - |
| 5 | 生产加固 | PENDING | - | - |

## 阶段 3 已完成内容

- 新增图片题来源字段迁移 `0016_image_question_source_fields.py`。
- `Question` 与 `QuestionVersion` 补充图片来源、上下文图、章节标题、生成模型和 Prompt 版本字段。
- 试卷快照保存图片资源对象 key，工人开始考试和成绩回看接口按需签发图片 URL。
- AI 网关支持 OpenAI-compatible 多模态消息结构，同时保留 Mock Provider。
- 新增图片题生成服务：
  - 只允许 `APPROVED` 图片资源生成题目；
  - 第一版仅支持单图单选题；
  - Mock Provider 可稳定生成结构化题目；
  - 真实 Provider 使用 raw/context 图片签名 URL 和资料上下文调用多模态接口；
  - AI 输出必须通过严格 JSON 结构校验；
  - evidence 必须可追溯到 `nearby_text`、`section_title` 或管理员指令；
  - 生成后落为 `draft`，不会直接发布。
- 新增接口：
  - `POST /api/admin/image-questions/generate`
  - `POST /api/admin/image-questions/{question_id}/publish`
  - `POST /api/admin/image-questions/{question_id}/reject`
- 管理端图片审核页新增图片单选题生成、编辑、保存和发布入口。
- Web 工人答题页和小程序答题页支持图片题展示和大图预览。
- 补充阶段 3 自动化测试，覆盖未审核图片禁止生成、请求字段注入拒绝、图片题生成草稿、发布入题库、试卷快照保留图片来源。

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Docker 构建 | `docker compose up -d --build api worker` | PASS | API/worker 镜像包含阶段 3 后端代码 |
| 数据库迁移 | `docker compose exec -T api alembic upgrade head` | PASS | 当前库升级到 `0016` |
| Alembic 状态 | `docker compose exec -T api alembic current` / `alembic heads` | PASS | 均为 `0016 (head)` |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy` |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `66 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| 管理端构建 | `cd apps/admin && npm run build` | PASS | Vite 构建通过，存在既有 chunk size 警告 |
| 小程序 JS 检查 | `Get-ChildItem -Path apps/mp -Recurse -Filter *.js \| ForEach-Object { node --check $_.FullName }` | PASS | 无语法错误 |
| Docker 服务 | `docker compose ps` | PASS | api、worker、admin-web、postgres、minio、redis 正常运行 |

## 阶段 3 修复记录

| 问题 | 修复次数 | 结果 |
|---|---:|---|
| PostgreSQL 外键约束名超过 63 字符导致 `0016` 迁移失败 | 1 | 缩短迁移约束名后迁移通过 |

## 当前阻塞问题

- 无阶段 3 新增阻塞问题。
- `IQ-0001` 仍为历史已知问题：旧学习/阅卷接口引用已清理旧表；当前图片题链路不依赖这些旧接口。

## 下一步

1. 提交阶段 3。
2. 自动读取并执行阶段 4：`04-layout-ocr-channel-b.md`。
3. 将通道 B/OCR 页面级图片识别接入统一图片审核与图片题生成链路。
