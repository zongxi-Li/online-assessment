# AI 图片题系统任务进度

更新时间：2026-06-24

## 当前状态

- 当前阶段：2
- 当前阶段文件：`02-review-workbench.md`
- 总体状态：IN_PROGRESS
- 当前分支：`feat/v1.0-full-delivery`
- 最近已完成阶段：阶段 1 通道 A PDF 内嵌图片提取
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
| 1 | 通道 A | COMPLETED | 本阶段提交 | 后端 62 passed；Ruff 通过；PostgreSQL 当前库与空库迁移到 `0015 (head)`；A28 前 4 页抽样通过 |
| 2 | 审核工作台 | IN_PROGRESS | - | - |
| 3 | AI 图片题 | PENDING | - | - |
| 4 | 通道 B 与 OCR | PENDING | - | - |
| 5 | 生产加固 | PENDING | - | - |

## 阶段 1 已完成内容

- 新增 `document_page_extractions`，按资料和页码保存通道 A 页面处理结果。
- 新增 `document_image_assets`，保存 PDF 内嵌图片资产、PDF 坐标、来源文本、审核状态、哈希和 MinIO object key。
- 新增 Alembic 迁移 `0015_document_image_assets.py`。
- 新增 PyMuPDF 依赖，用于直接读取 PDF 内嵌图片对象和 PDF 坐标。
- 新增通道 A 提取服务：
  - 原始图使用 `pdf.extract_image(xref)` 直接提取，不用页面截图裁剪代替。
  - 页面渲染仅用于生成 context PNG。
  - 生成 thumbnail JPEG。
  - 集中执行尺寸、面积、长宽比、整页扫描图、文字条、小图标等过滤。
  - 提取 `section_title` 和 `nearby_text`。
  - 保存 SHA-256 与 dHash 风格感知哈希。
  - 同一资料重复提取默认幂等。
  - 单页失败记录为 `FAILED`，不阻断其他页。
- 新增管理端后端接口：
  - `POST /api/admin/documents/{document_id}/extract-images`
  - `GET /api/admin/documents/{document_id}/image-extraction`
  - `GET /api/admin/documents/{document_id}/image-assets`
  - `GET /api/admin/documents/image-assets/{asset_id}`
- 新增 MinIO 临时访问 URL helper，数据库仍只保存 object key。
- 新增阶段 1 自动化测试 `tests/test_document_image_extraction.py`。

## 最新真实测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Docker 构建 | `docker compose up -d --build api worker` | PASS | API/worker 镜像包含 PyMuPDF |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy` |
| 当前库迁移 | `docker compose exec -T api sh -c "alembic current && alembic heads"` | PASS | `0015 (head)` |
| 空库迁移 | 临时库 `smartexam_stage1_empty` 执行 `alembic upgrade head` | PASS | 从 `0001` 到 `0015` 成功，验证后已删除临时库 |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `62 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| A28 抽样 | 容器 `/tmp/a28.pdf` 只读统计前 4 页 | PASS | 第 1-3 页接受 4/5/5 张图片，第 4 页接受 0 张 |

## 当前阻塞问题

- 无阶段 1 新增阻塞问题。
- `IQ-0001` 仍为历史已知问题：旧学习/阅卷接口引用已清理旧表；当前图片题阶段 1 不依赖该链路。

## 下一步

1. 提交阶段 1。
2. 自动读取并执行阶段 2：`02-review-workbench.md`。
3. 完成人工审核工作台的后端接口、管理端页面、权限校验和阶段验收。
