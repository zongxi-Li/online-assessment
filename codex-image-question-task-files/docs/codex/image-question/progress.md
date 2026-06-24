# AI 图片题系统任务进度

更新时间：待首次执行时填写

## 当前状态

- 当前阶段：0
- 当前阶段文件：`00-baseline.md`
- 总体状态：NOT_STARTED
- 当前分支：待检查
- 最近提交：待检查
- 工作区状态：待检查
- 当前负责人：Codex

允许的总体状态：

- NOT_STARTED
- IN_PROGRESS
- COMPLETED
- COMPLETED_WITH_KNOWN_ISSUES
- BLOCKED

---

## 阶段状态

| 阶段 | 名称 | 状态 | 提交 | 测试结果 |
|---:|---|---|---|---|
| 0 | 基线审计 | NOT_STARTED | - | - |
| 1 | 通道 A | PENDING | - | - |
| 2 | 审核工作台 | PENDING | - | - |
| 3 | AI 图片题 | PENDING | - | - |
| 4 | 通道 B 与 OCR | PENDING | - | - |
| 5 | 生产加固 | PENDING | - | - |

阶段状态可使用：

- NOT_STARTED
- PENDING
- IN_PROGRESS
- COMPLETED
- COMPLETED_WITH_KNOWN_ISSUES
- BLOCKED

---

## 已完成内容

首次执行前为空。

---

## 当前正在执行

1. 读取 `AGENTS.md`。
2. 检查 Git 状态。
3. 执行阶段 0 基线审计。
4. 生成 `docs/image-question-baseline.md`。

---

## 下一步

1. 完成阶段 0。
2. 执行阶段验收。
3. 更新验收矩阵。
4. 创建阶段提交。
5. 自动进入阶段 1。

---

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| 后端测试 | 待执行 | NOT_RUN | |
| 前端测试 | 待执行 | NOT_RUN | |
| 前端构建 | 待执行 | NOT_RUN | |
| 小程序检查 | 待执行 | NOT_RUN | |
| 数据库迁移 | 待执行 | NOT_RUN | |
| Docker 配置 | 待执行 | NOT_RUN | |

---

## 当前阻塞问题

无。

只填写 `known-issues.md` 中的问题编号和一句摘要，不在本文件复制完整错误日志。

---

## 关键架构决策

预设原则，执行阶段 0 后根据仓库真实情况修正：

- 按页路由。
- 通道 A 优先。
- 数据库存 MinIO 对象键。
- 坐标统一存 PDF 坐标。
- 前端提交归一化坐标。
- A、B 输出统一领域对象。
- AI 结果先审核后发布。
- 同一问题最多两次修复。
