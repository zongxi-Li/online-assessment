# AI 图片题系统验收矩阵

使用说明：

- 每个阶段结束时更新“结果”和“证据”。
- 结果只能填写：`PASS`、`FAIL`、`BLOCKED_KNOWN_ISSUE`、`NOT_RUN`、`NOT_APPLICABLE`。
- 不得将未执行、跳过或失败项目写成通过。

## 阶段 0：基线

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| B-01 | 已检查 Git 状态和用户未提交修改 | PASS | `git status --short`；开始时仅任务控制文件新增 |
| B-02 | 已明确后端启动方式 | PASS | `docker compose up -d --build`；`docker compose ps` |
| B-03 | 已明确管理端启动方式 | PASS | `cd apps/admin && npm run build` |
| B-04 | 已明确小程序启动或构建方式 | PASS | `apps/mp/project.config.json`；微信开发者工具打开 `apps/mp`；`node --check` 静态检查 |
| B-05 | 已执行基线测试和构建 | PASS | `pytest: 59 passed`；`ruff: All checks passed`；`npm run build: PASS` |
| B-06 | 已明确认证、权限、MinIO、任务系统、题库接入点 | PASS | `docs/image-question-baseline.md` |
| B-07 | 已生成基线报告 | PASS | `docs/image-question-baseline.md` |

## 阶段 1：通道 A

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| A-01 | 可逐页获取内嵌图片和 PDF 坐标 | NOT_RUN | |
| A-02 | raw 使用直接提取原图 | NOT_RUN | |
| A-03 | 可生成 context 和 thumbnail | NOT_RUN | |
| A-04 | 可过滤小图标、文字条和整页扫描图 | NOT_RUN | |
| A-05 | 可提取标题和 nearby_text | NOT_RUN | |
| A-06 | SHA-256 与 pHash 可用 | NOT_RUN | |
| A-07 | 重复解析幂等 | NOT_RUN | |
| A-08 | A28 前 3 页提取主要产品照片 | NOT_RUN | |
| A-09 | A28 第 4 页不产生错误产品照片 | NOT_RUN | |
| A-10 | 数据库迁移可以从空库执行 | NOT_RUN | |
| A-11 | 单页失败不影响其他页面 | NOT_RUN | |

## 阶段 2：审核工作台

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| R-01 | 可查看 PDF 页面和图片候选 | NOT_RUN | |
| R-02 | 自动框可随页面缩放 | NOT_RUN | |
| R-03 | 可通过、驳回、删除 | NOT_RUN | |
| R-04 | 可修改标题和 nearby_text | NOT_RUN | |
| R-05 | 可人工框选 | NOT_RUN | |
| R-06 | 坐标可正确转换并重新裁剪 | NOT_RUN | |
| R-07 | 操作写入审计日志 | NOT_RUN | |
| R-08 | 工人无权访问 | NOT_RUN | |
| R-09 | 车间管理员权限范围正确 | NOT_RUN | |
| R-10 | 前端构建通过 | NOT_RUN | |

## 阶段 3：AI 图片题

| 编号 | 验收项 | 结果 | 证据 |
|---|---|---|---|
| Q-01 | 支持真实 Provider 和 Mock Provider | NOT_RUN | |
| Q-02 | 输出通过严格 Schema 校验 | NOT_RUN | |
| Q-03 | 单选答案唯一 | NOT_RUN | |
| Q-04 | evidence 可追溯 | NOT_RUN | |
| Q-05 | AI 结果不能直接发布 | NOT_RUN | |
| Q-06 | 管理员可修改和审核 | NOT_RUN | |
| Q-07 | 题目保存来源文档、页码和图片 | NOT_RUN | |
| Q-08 | 题目可发布到现有题库 | NOT_RUN | |
| Q-09 | 小程序可展示、作答和判分 | NOT_RUN | |
| Q-10 | 未交卷客户端不暴露答案 | NOT_RUN | |
| Q-11 | 至少一张 A28 图片完成端到端 | NOT_RUN | |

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
