# 数据库基线清理 — 最终报告

**清理时间**: 2026-07-01T01:45:52 UTC  
**数据库**: smartexam@localhost (PostgreSQL 16.14, Docker)  
**环境**: dev  
**最终结论**: **COMPLETED**

---

## 1. 环境确认

- **APP_ENV**: dev
- **数据库主机**: localhost（Docker 容器 `questionglm52-postgres-1`）
- **数据库用户**: smartexam
- **数据库名称**: smartexam
- **环境类型**: 开发环境
- **生产特征检查**: 无（无公网地址、无生产域名、无生产密钥标记）

## 2. 备份结果

- **备份路径**: `artifacts/db-cleanup/smartexam_backup_20260701_092800.dump`
- **备份格式**: pg_dump -Fc（PostgreSQL 自定义压缩格式）
- **备份大小**: 334,585 bytes
- **TOC Entries**: 415
- **Dump Version**: 1.15-0 (PostgreSQL 16.14)
- **备份验证**: 通过 `pg_restore --list` 验证，内容可读

## 3. 清理前数据规模

- **总记录数**: 1,155 行
- **表数量**: 45 张
- **含业务数据表**: 30 张
- **数据分布**: 题目相关 ~720 行、试卷相关 ~153 行、考试相关 ~83 行、审计日志 121 行、其他业务数据 ~78 行

## 4. 实际保留的数据

| 表名 | 保留行数 | 分类 | 原因 |
|------|----------|------|------|
| `alembic_version` | 1 | A | 数据库迁移版本记录（版本 0016） |
| `tenants` | 1 | A | 基础租户 default-tenant（seed 创建） |
| `roles` | 3 | A | 系统三大角色（seed 创建） |
| `users` | 1 | A | 系统管理员 admin（bootstrap_admin 创建） |
| `system_configs` | 0 | A | 系统配置表结构保留 |
| `model_routes` | 0 | A | AI 模型路由配置表 |
| `prompt_templates` | 0 | A | Prompt 模板配置表 |

**保留管理员**: username=`admin`, display_name=`系统管理员`, role=`SYSTEM_ADMIN`, status=`ACTIVE`, created_at=`2026-06-17`

**保留角色**:

| 角色代码 | 角色名称 | 权限 |
|----------|----------|------|
| SYSTEM_ADMIN | 系统管理员 | `*`（全部权限） |
| WORKSHOP_ADMIN | 车间管理员 | 车间管理、内容、出题、组卷、考试、成绩查看和导出 |
| WORKER | 工人 | 考试参与、成绩查看 |

## 5. 实际删除的数据

共删除 **1,149 行**，覆盖 **38 张业务表**，按 FK 依赖顺序清理：

| 表名 | 删除行数 | 数据类别 |
|------|----------|----------|
| exam_answers | 32 | 考试答题记录 |
| question_results | 32 | 逐题判分结果 |
| exam_results | 4 | 考试成绩汇总 |
| exam_attempts | 4 | 考试尝试 |
| exam_targets | 5 | 考试定向下发目标 |
| exam_participants | 6 | 考试参与者 |
| export_records | 7 | Excel 导出记录 |
| exams | 5 | 考试 |
| paper_questions | 112 | 试卷题目编排 |
| question_generation_tasks | 31 | AI 出题任务 |
| paper_versions | 20 | 试卷版本 |
| papers | 21 | 试卷 |
| question_reviews | 2 | 题目审核记录 |
| question_accepted_answers | 113 | 可接受答案 |
| question_options | 333 | 题目选项 |
| question_versions | 131 | 题目版本 |
| questions | 108 | 题目（全部题型） |
| parse_jobs | 8 | PDF/文档解析任务 |
| document_chunks | 6 | 文档解析文本块 |
| document_page_extractions | 4 | 页面图片提取记录 |
| document_image_assets | 16 | 文档内嵌图片资产 |
| document_versions | 2 | 文档版本 |
| documents | 2 | 上传培训资料 |
| knowledge_points | 5 | 知识点 |
| audit_logs | 121 | 审计日志 |
| invitation_workshop_scopes | 1 | 邀请车间范围 |
| invitations | 3 | 邀请码 |
| workshop_admin_scopes | 1 | 车间管理员管辖范围 |
| worker_profiles | 3 | 工人档案 |
| users | 4 | 非管理员用户（demo_manager, demo_worker01, demo_worker02, lzx） |
| teams | 1 | 班组 |
| positions | 2 | 岗位 |
| workshops | 3 | 车间（演示/测试） |
| file_records | 1 | 文件记录 |

已空表（删除 0 行）：exam_events, knowledge_chunks, ai_calls, ai_tasks, notifications

## 6. 清理后数据规模

| 指标 | 值 |
|------|-----|
| 保留行数 | 6 |
| 删除行数 | 1,149 |
| 表结构 | 45 张全部保留 |
| 业务数据表 | 38 张全部清零 |
| 外键约束 | 127 条全部完整 |

## 7. 数据库验证

| 验证项 | 结果 |
|--------|------|
| 所有表存在（45/45） | ✓ |
| Alembic 版本记录 | ✓（0016） |
| 外键约束（127/127） | ✓ |
| 管理员保留 | ✓ |
| 角色完整（3/3） | ✓ |
| 题目清零 | ✓ |
| 试卷清零 | ✓ |
| 考试清零 | ✓ |
| 答题清零 | ✓ |
| 成绩清零 | ✓ |
| 文档清零 | ✓ |
| AI 任务清零 | ✓ |
| 邀请清零 | ✓ |
| 审计日志清零 | ✓ |
| 无孤立外键 | ✓ |

## 8. 应用验证

| 测试项 | 结果 | 说明 |
|--------|------|------|
| health_check | ✓ | `{"status":"healthy","env":"dev","version":"1.0.0-rc.1"}` |
| admin_exists | ✓ | admin 用户 ACTIVE，SYSTEM_ADMIN |
| roles_readable | ✓ | 3 角色正确加载 |
| tenant_active | ✓ | default-tenant 状态 active |
| question_create | ✓ | 创建临时单选题成功 |
| smoke_cleanup | ✓ | 冒烟测试数据已清除 |

## 9. 对象存储风险

MinIO (localhost:9000) 中可能存在与已删除数据库记录对应的孤儿文件：

- **文档文件**: 2 条记录的 storage_key → `smart-exam/documents/`
- **图片资产**: 16 条记录的 object_key → `smart-exam/images/`
- **文件记录**: 1 条指向导出文件

**建议**: 通过 MinIO Console (`http://localhost:9001`, minioadmin/minioadmin) 手动清理 `smart-exam` bucket。

## 10. 生成的脚本和报告文件

| 文件 | 说明 |
|------|------|
| `scripts/db/cleanup_to_baseline.py` | 可重复执行的基线清理工具 |
| `artifacts/db-cleanup/smartexam_backup_20260701_092800.dump` | 完整数据库备份（335 KB） |
| `artifacts/db-cleanup/before-counts.json` | 清理前 45 张表精确计数 |
| `artifacts/db-cleanup/after-counts.json` | 清理后 45 张表精确计数 |
| `artifacts/db-cleanup/dry-run-report.md` | Dry Run 分析报告 |
| `artifacts/db-cleanup/baseline-manifest.json` | 基线清单（JSON） |
| `docs/database-baseline-cleanup-report.md` | 本报告 |

## 11. 未解决问题

无

## 12. 数据恢复命令

```bash
# 1. 停止应用写入
docker stop questionglm52-api-1 questionglm52-worker-1

# 2. 从备份恢复（-c 先清理再恢复）
docker exec -i questionglm52-postgres-1 \
  pg_restore -U smartexam -d smartexam -c < "artifacts/db-cleanup/smartexam_backup_20260701_092800.dump"

# 3. 重启应用
docker start questionglm52-api-1 questionglm52-worker-1

# 4. 验证
curl http://localhost:8000/api/system/health
```

## 13. Git 修改列表

```
.gitignore                        | 2 ++
scripts/db/cleanup_to_baseline.py | ~500 lines (new)
docs/database-baseline-cleanup-report.md | ~150 lines (new)
```

不在 Git 跟踪中（.gitignore 排除）:
- `artifacts/db-cleanup/*.dump`
- `artifacts/db-cleanup/*.json`

## 14. 最终结论

**COMPLETED** — 数据库已达到最小可用基线。

- 数据库结构完整（45 张表、127 条外键约束）
- Alembic 迁移版本完整（0016）
- 系统管理员可正常登录（admin / SYSTEM_ADMIN）
- 角色权限体系完整（3 角色）
- 所有历史业务数据已清除（1,149 行）
- 应用健康检查通过
- 题目 CRUD 冒烟测试通过
- 清理工具支持幂等重复执行
- 完整备份可用于数据恢复
