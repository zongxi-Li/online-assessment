# AI 图片题系统阶段 0 基线报告

测试日期：2026-06-24  
分支：`feat/v1.0-full-delivery`  
阶段：0，基线审计与保护  

## 1. 仓库结构

- 后端：`apps/api`，FastAPI + SQLAlchemy + Alembic。
- 管理端：`apps/admin`，Vue 3 + Vite + Element Plus。
- 微信小程序：`apps/mp`，原生小程序结构。
- 基础设施：`docker-compose.yml`，包含 `postgres`、`redis`、`minio`、`api`、`worker`、`admin-web`。
- 任务控制文件：已安装到 `AGENTS.md`、`START_CODEX.txt`、`docs/codex/image-question/`。

## 2. 技术栈和版本

- Python：容器内 Python 3.12。
- FastAPI：`>=0.111.0`。
- SQLAlchemy：`>=2.0.30`。
- Alembic：`>=1.13.0`。
- PostgreSQL：Docker `postgres:16-alpine`。
- Redis：Docker `redis:7-alpine`。
- MinIO：Docker `minio/minio:latest`。
- Celery：`>=5.4.0`。
- PDF/OCR 现有能力：`PyPDF2`、`pypdfium2`、`pytesseract`。
- 管理端：Vue 3、Vite 5、Pinia、Element Plus。
- 小程序：微信小程序原生项目，`libVersion=3.3.4`。

## 3. 启动方式

后端和基础设施：

```bash
docker compose up -d --build
```

API 健康检查：

```bash
curl http://localhost:8000/api/system/health
```

管理端：

```bash
cd apps/admin
npm run build
```

开发访问地址：

```text
管理端：http://localhost:5173
API：http://localhost:8000
MinIO 控制台：http://localhost:9001
PostgreSQL：localhost:5432 / smartexam / smartexam
```

小程序：

```text
使用微信开发者工具打开 apps/mp
```

## 4. 基线测试结果

| 类型 | 命令 | 结果 | 备注 |
|---|---|---|---|
| Git 状态 | `git status --short` | PASS | 开始时仅任务控制文件为新增文件 |
| Docker 配置 | `docker compose config --quiet` | PASS | 配置可解析 |
| Docker 服务 | `docker compose ps` | PASS | postgres、redis、minio、api、worker、admin-web 正在运行 |
| API 健康 | `Invoke-RestMethod http://localhost:8000/api/system/health` | PASS | `status=healthy`，`ai_mode=real` |
| Alembic | `docker compose exec -T api alembic current && alembic heads` | PASS | `0014 (head)` |
| 后端测试 | `docker compose exec -T api pytest` | PASS | `59 passed` |
| Ruff | `docker compose exec -T api ruff check app tests alembic` | PASS | All checks passed |
| 管理端构建 | `npm run build` in `apps/admin` | PASS | Vite 构建通过，有 chunk size 警告 |
| 小程序 JS 语法 | `node --check` 扫描 `apps/mp/**/*.js` | PASS | 无语法错误 |

## 5. 可复用基础设施

- 认证与权限：`app.core.deps`，支持 `require_roles`、`require_permission`、`ensure_workshop_access`。
- 审计日志：`app.services.audit_service` 和 `audit_logs`。
- MinIO：`app.services.storage_service`，当前支持 `put_object`、`get_object`、`remove_object`，未见签名 URL 封装。
- 异步任务：`app.worker.celery_app`，当前有 `parse_document`、`generate_questions`、`grade_submission`、`generate_report`。
- AI 网关：`app.ai.gateway`，支持 OpenAI-Compatible 真实模型和 Mock 降级。
- 培训资料：`documents`、`document_versions`、`document_chunks`、`training-documents` API。
- 题库：`questions`、`question_versions`、`question_options`、`question_accepted_answers`。
- 试卷版本：`paper_versions`、`paper_questions`。
- 考试闭环：`exam_tasks`、`exam_participants`、`exam_attempts`、`exam_answers`、`exam_results`、`question_results`。

## 6. 图片题系统缺失模块

当前仓库尚未发现以下第一阶段模块：

- `document_page_extractions`
- `document_image_assets`
- PDF 内嵌图片提取服务
- 图片 raw/context/thumbnail 资源生成
- 图片审核工作台
- 人工框选接口
- 多模态图片题生成接口
- 小程序图片题展示字段
- MinIO 签名 URL 统一服务

## 7. 推荐接入点

- 后端新增模块建议放入：`apps/api/app/modules/document_image/` 或当前风格下的 `models/services/api/schemas` 分层。
- 路由建议接入：`apps/api/app/api/document_images.py`，在 `app.main` 中注册到 `/api`。
- 模型建议接入：`apps/api/app/models/document_image.py`，并在 `models/__init__.py` 导入。
- 迁移从当前 `0014` 之后新增，禁止修改历史迁移。
- 管理端入口建议放在“培训资料”详情或新增“图片资源审核”页面。
- 小程序答题页面需要在题目结构中支持图片 URL，并禁止未交卷前返回正确答案。

## 8. 样例 PDF 状态

真实 A28 样例存在于：

```text
test/A28生产线标准检验指导书_20260618164552.pdf
```

推荐验收路径尚未存在样例文件：

```text
tests/fixtures/documents/A28生产线标准检验指导书_20260618164552.pdf
```

为避免误提交真实生产资料，阶段 0 不移动该 PDF。需要本地验收时执行：

```powershell
New-Item -ItemType Directory -Force -Path tests/fixtures/documents
Copy-Item "test/A28生产线标准检验指导书_20260618164552.pdf" "tests/fixtures/documents/A28生产线标准检验指导书_20260618164552.pdf"
```

## 9. 已有风险

1. 旧学习/阅卷/旧试卷接口仍有代码引用 `wrong_questions`、`favorite_questions`、`grading_tasks`、`submissions`、`paper_items` 等已清理表。当前前端主流程不使用这些接口，自动化测试也未覆盖。该问题登记为 `IQ-0001`。
2. 任务控制文件原始包内中文存在编码错位显示问题。本次按文件路径和结构执行，后续进度文件将用 UTF-8 中文重写关键状态。
3. 管理端存在 Vite chunk size 警告，不影响阶段 0 通过。
4. 小程序没有 npm 构建脚本，本阶段仅完成 JS 语法检查和结构检查，真机/开发者工具未验证。

## 10. 结论

阶段 0 基线审计完成。当前项目具备可复用的认证、权限、MinIO、Celery、AI 网关、题库、试卷和考试闭环；图片题系统核心表、接口、审核页面和小程序图片题能力尚未实现，应从阶段 1 通道 A 开始开发。
