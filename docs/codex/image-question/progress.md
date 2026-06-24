# AI 图片题系统任务进度

更新时间：2026-06-24

## 当前状态

- 当前阶段：1
- 当前阶段文件：`01-channel-a.md`
- 总体状态：IN_PROGRESS
- 当前分支：`feat/v1.0-full-delivery`
- 最近提交：待阶段 0 提交后更新
- 工作区状态：阶段 0 文档和任务控制文件待提交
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
| 0 | 基线审计 | COMPLETED_WITH_KNOWN_ISSUES | 待提交 | 后端 59 passed；ruff 通过；管理端构建通过；小程序 JS 语法检查通过 |
| 1 | 通道 A | PENDING | - | - |
| 2 | 审核工作台 | PENDING | - | - |
| 3 | AI 图片题 | PENDING | - | - |
| 4 | 通道 B 与 OCR | PENDING | - | - |
| 5 | 生产加固 | PENDING | - | - |

## 已完成内容

- 已安装长期任务控制文件到根目录 `AGENTS.md`、`START_CODEX.txt`、`docs/codex/image-question/`。
- 已检查 Git 状态和最近提交。
- 已明确后端、管理端、小程序、数据库和 Docker 启动方式。
- 已执行基线测试和构建。
- 已生成 `docs/image-question-baseline.md`。
- 已确认 A28 样例 PDF 位于 `test/A28生产线标准检验指导书_20260618164552.pdf`。

## 当前正在执行

1. 提交阶段 0 基线审计。
2. 自动读取并执行阶段 1：`01-channel-a.md`。

## 下一步

1. 创建阶段 0 Git 提交。
2. 读取阶段 1 文件和验收矩阵阶段 1。
3. 实现通道 A 基础表、服务、接口和测试。

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Docker 配置 | `docker compose config --quiet` | PASS | 配置可解析 |
| Docker 服务 | `docker compose ps` | PASS | 主要服务运行中 |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy` |
| 数据库迁移 | `docker compose exec -T api alembic current && alembic heads` | PASS | `0014 (head)` |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `59 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| 管理端构建 | `npm run build` | PASS | Vite 构建通过，有 chunk size 警告 |
| 小程序检查 | `node --check apps/mp/**/*.js` | PASS | 无 JS 语法错误 |

## 当前阻塞问题

- `IQ-0001`：旧学习/阅卷接口仍引用已清理旧表。当前图片题阶段 1 不依赖该问题，继续推进。

## 关键架构决策

- 按页路由。
- 通道 A 优先。
- 数据库存 MinIO 对象键，不存临时签名 URL。
- 坐标统一保存 PDF 坐标。
- 前端人工框选使用归一化坐标传输。
- A、B 输出统一领域对象。
- AI 结果先审核后发布。
- 同一问题最多两次实质性修复。
