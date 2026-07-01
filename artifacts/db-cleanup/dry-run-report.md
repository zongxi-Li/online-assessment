# 数据库基线清理 — Dry Run 报告

**生成时间**: 2026-07-01T01:47:03.405985+00:00

## 环境信息
- **APP_ENV**: dev
- **数据库主机**: localhost
- **数据库名称**: smartexam
- **开发环境**: 是
- **生产环境**: 否
- **风险项**: 无

## 备份信息
- **备份路径**: C:\Users\LZX\Desktop\question glm5.2\artifacts\db-cleanup\smartexam_backup_20260701_092800.dump

## 清理前数据规模
- **总记录数**: 6
- **预计删除**: 0
- **预计保留**: 6

## 保留数据
- **系统管理员**: username=admin, display_name=系统管理员, role=SYSTEM_ADMIN, status=ACTIVE

### 整表保留 (A 类)
- `alembic_version`: 1 行
- `model_routes`: 0 行
- `prompt_templates`: 0 行
- `roles`: 3 行
- `system_configs`: 0 行
- `tenants`: 1 行

### 条件保留

- `users`: 1 → 1 行（条件: username = %(preserved_admin_username)s）

## 删除数据 (B 类 / C 类)

| 表名 | 当前行数 | 删除行数 | 保留行数 |
|------|----------|----------|----------|
| `exam_events` | 0 | 0 | 0 |
| `exam_answers` | 0 | 0 | 0 |
| `question_results` | 0 | 0 | 0 |
| `exam_results` | 0 | 0 | 0 |
| `exam_attempts` | 0 | 0 | 0 |
| `exam_targets` | 0 | 0 | 0 |
| `exam_participants` | 0 | 0 | 0 |
| `export_records` | 0 | 0 | 0 |
| `exams` | 0 | 0 | 0 |
| `paper_questions` | 0 | 0 | 0 |
| `question_generation_tasks` | 0 | 0 | 0 |
| `paper_versions` | 0 | 0 | 0 |
| `papers` | 0 | 0 | 0 |
| `question_reviews` | 0 | 0 | 0 |
| `question_accepted_answers` | 0 | 0 | 0 |
| `question_options` | 0 | 0 | 0 |
| `question_versions` | 0 | 0 | 0 |
| `questions` | 0 | 0 | 0 |
| `parse_jobs` | 0 | 0 | 0 |
| `document_chunks` | 0 | 0 | 0 |
| `document_page_extractions` | 0 | 0 | 0 |
| `document_image_assets` | 0 | 0 | 0 |
| `document_versions` | 0 | 0 | 0 |
| `documents` | 0 | 0 | 0 |
| `knowledge_chunks` | 0 | 0 | 0 |
| `knowledge_points` | 0 | 0 | 0 |
| `ai_calls` | 0 | 0 | 0 |
| `ai_tasks` | 0 | 0 | 0 |
| `notifications` | 0 | 0 | 0 |
| `audit_logs` | 0 | 0 | 0 |
| `invitation_workshop_scopes` | 0 | 0 | 0 |
| `invitations` | 0 | 0 | 0 |
| `workshop_admin_scopes` | 0 | 0 | 0 |
| `worker_profiles` | 0 | 0 | 0 |
| `users` | 1 | 0 | 1 |
| `teams` | 0 | 0 | 0 |
| `positions` | 0 | 0 | 0 |
| `workshops` | 0 | 0 | 0 |
| `file_records` | 0 | 0 | 0 |

## 清理顺序
1. `exam_events`
2. `exam_answers`
3. `question_results`
4. `exam_results`
5. `exam_attempts`
6. `exam_targets`
7. `exam_participants`
8. `export_records`
9. `exams`
10. `paper_questions`
11. `question_generation_tasks`
12. `paper_versions`
13. `papers`
14. `question_reviews`
15. `question_accepted_answers`
16. `question_options`
17. `question_versions`
18. `questions`
19. `parse_jobs`
20. `document_chunks`
21. `document_page_extractions`
22. `document_image_assets`
23. `document_versions`
24. `documents`
25. `knowledge_chunks`
26. `knowledge_points`
27. `ai_calls`
28. `ai_tasks`
29. `notifications`
30. `audit_logs`
31. `invitation_workshop_scopes`
32. `invitations`
33. `workshop_admin_scopes`
34. `worker_profiles`
35. `users`
36. `teams`
37. `positions`
38. `workshops`
39. `file_records`

## 未分类表
无

## 风险项
- 无

## 对象存储孤儿风险
数据库清理后 MinIO 中对应文件成为孤儿对象，需手动清理。
- 文档记录: 0 条
- 图片资产: 0 条
- 文件记录: 0 条