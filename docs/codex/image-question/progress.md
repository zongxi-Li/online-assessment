# AI 图片题系统任务进度

更新时间：2026-06-24

## 当前状态

- 当前阶段：3
- 当前阶段文件：`03-ai-image-question.md`
- 总体状态：IN_PROGRESS
- 当前分支：`feat/v1.0-full-delivery`
- 最近已完成阶段：阶段 2 图片审核与人工裁剪工作台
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
| 0 | 基线审计 | COMPLETED_WITH_KNOWN_ISSUES | `57c9664` | 后端 59 passed；Ruff 通过；管理端构建通过；小程序 JS 语法检查通过 |
| 1 | 通道 A | COMPLETED | `4e47a40` | 后端 62 passed；Ruff 通过；PostgreSQL 当前库与空库迁移到 `0015 (head)`；A28 前 4 页抽样通过 |
| 2 | 审核工作台 | COMPLETED | 本阶段提交 | 后端 64 passed；Ruff 通过；管理端构建通过；API 健康检查通过 |
| 3 | AI 图片题 | IN_PROGRESS | - | - |
| 4 | 通道 B 与 OCR | PENDING | - | - |
| 5 | 生产加固 | PENDING | - | - |

## 阶段 2 已完成内容

- 后端新增页面预览接口，可渲染指定 PDF 页并返回签名 URL、PDF 尺寸和像素尺寸。
- 后端新增图片资源元数据编辑接口，支持修改 `section_title` 和 `nearby_text`。
- 后端新增审核状态接口，支持通过、驳回、删除。
- 删除图片资源时执行软删除并清理 raw/context/thumbnail 对象。
- 后端新增手工裁剪接口，校验归一化坐标并转换为 PDF 坐标，生成 raw/context/thumbnail。
- 后端新增 context/thumbnail 重建接口。
- 所有阶段 2 写操作写入 `AuditLog`。
- 管理端资料列表新增“提取图片”和“图片审核”入口。
- 管理端新增 `ImageReview.vue` 工作台：
  - PDF 页面预览。
  - 自动识别框叠加显示。
  - 候选图片列表与详情。
  - 原图/上下文图切换。
  - 审核通过、驳回、删除、重建。
  - 标题和 nearby_text 编辑。
  - 页面拖拽手工框选并生成裁剪图片。
  - 移动端单列布局。
- 阶段 2 自动化测试覆盖审核、手工裁剪、权限、审计日志和阶段 1 回归。

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Docker 构建 | `docker compose up -d --build api worker` | PASS | API/worker 镜像包含阶段 2 后端代码 |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy` |
| 当前库迁移 | `docker compose exec -T api sh -c "alembic current && alembic heads"` | PASS | `0015 (head)` |
| 空库迁移 | 临时库 `smartexam_stage1_empty` 执行 `alembic upgrade head` | PASS | 阶段 1 已验证；阶段 2 无新增迁移 |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `64 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| 管理端构建 | `cd apps/admin && npm run build` | PASS | Vite 构建通过，存在 chunk size 警告 |
| A28 抽样 | 容器 `/tmp/a28.pdf` 只读统计前 4 页 | PASS | 阶段 1 已验证：第 1-3 页接受 4/5/5 张图片，第 4 页接受 0 张 |

## 当前阻塞问题

- 无阶段 2 新增阻塞问题。
- `IQ-0001` 仍为历史已知问题：旧学习/阅卷接口引用已清理旧表；当前图片题阶段 1 不依赖该链路。

## 下一步

1. 提交阶段 2。
2. 自动读取并执行阶段 3：`03-ai-image-question.md`。
3. 将已审核图片资源接入 AI 图片题生成、题库、试卷和小程序答题链路。
