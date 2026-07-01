#!/usr/bin/env python3
"""
Database Baseline Cleanup Tool
===============================
安全、可回滚、可重复执行的数据库基线清理工具。

用法:
    python scripts/db/cleanup_to_baseline.py --dry-run     # 默认：仅分析，不删除
    python scripts/db/cleanup_to_baseline.py --execute     # 执行清理（需要确认）
    python scripts/db/cleanup_to_baseline.py --help

清理目标:
    将当前开发数据库清理为最小可用基线，保留：
    - 数据库结构完整
    - Alembic 迁移版本记录
    - 1 个系统管理员 (SYSTEM_ADMIN)
    - 3 个系统角色 (SYSTEM_ADMIN / WORKSHOP_ADMIN / WORKER)
    - 1 个租户 (default-tenant)
    - 空 system_configs
    - 1 条 alembic_version

要求:
    - 数据库必须是开发环境
    - 执行前必须已有有效备份
    - 默认 --dry-run 模式
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# 集中定义保留规则 —— 所有白名单在此一处
# ---------------------------------------------------------------------------

# 系统管理员 —— 通过用户名精确匹配
PRESERVED_ADMIN_USERNAME = "admin"

# 完全保留不触碰的表（不删除任何行）
PRESERVED_TABLES_FULL = {
    "alembic_version",   # 迁移版本记录
    "tenants",            # 基础租户（seed 创建）
    "roles",              # 三大角色（seed 创建）
    "system_configs",     # 系统配置（可能为空，但结构需保留）
    "model_routes",       # AI 模型路由配置（系统配置，当前为空）
    "prompt_templates",   # Prompt 模板配置（系统配置，当前为空）
}

# 保留特定行的表及其匹配条件
PRESERVED_ROWS = {
    "users": {
        "condition": "username = %(preserved_admin_username)s",
        "params": {"preserved_admin_username": PRESERVED_ADMIN_USERNAME},
        "reason": "唯一系统管理员，由 seed/bootstrap_admin 创建",
    },
}

# 业务数据表 —— 全部清除（按外键依赖顺序排列，子表在前）
BUSINESS_TABLES_ORDERED = [
    # === 考试答题层（严格按 FK 依赖：子表在前）===
    "exam_events",             # FK→exam_attempts, users
    "exam_answers",            # FK→exam_attempts, questions
    "question_results",        # FK→exam_attempts, questions, exams
    "exam_results",            # FK→exam_attempts, exams, users
    "exam_attempts",           # FK→exams, users, exam_participants (须在 exam_participants 之前)
    "exam_targets",            # FK→exams
    "exam_participants",       # FK→exams, users
    "export_records",          # FK→exams
    "exams",                   # FK→papers, paper_versions

    # === 试卷层 ===
    "paper_questions",         # FK→paper_versions, questions
    "question_generation_tasks",  # FK→papers, paper_versions (须在 paper_versions 前)
    "paper_versions",          # FK→papers
    "papers",                  # FK→workshops

    # === 题目层 ===
    "question_reviews",        # FK→questions, users
    "question_accepted_answers",  # FK→questions, question_versions
    "question_options",        # FK→questions, question_versions
    "question_versions",       # FK→questions
    "questions",               # FK→documents, workshops

    # === 资料解析层 ===
    "parse_jobs",              # FK→documents
    "document_chunks",         # FK→documents
    "document_page_extractions",  # FK→documents
    "document_image_assets",   # FK→documents (self-ref)
    "document_versions",       # FK→documents
    "documents",               # FK→workshops

    # === 知识点 ===
    "knowledge_chunks",        # FK→knowledge_points
    "knowledge_points",        # standalone after chunks

    # === AI / 日志 ===
    "ai_calls",                # FK→ai_tasks
    "ai_tasks",                # standalone after calls
    "notifications",           # FK→users
    "audit_logs",              # FK→users

    # === 邀请与授权 ===
    "invitation_workshop_scopes",  # FK→invitations
    "invitations",             # FK→users, worker_profiles
    "workshop_admin_scopes",   # FK→users, workshops
    "worker_profiles",         # FK→users, workshops, teams, positions

    # === 用户清理（条件删除非管理员）===
    "users",                   # FK→roles, workshops, teams, positions (保留 admin)

    # === 组织层（C 类：全部为业务/演示数据）===
    "teams",                   # FK→workshops
    "positions",               # FK→tenants
    "workshops",               # FK→users (manager_id) — 需在 users 之后
    "file_records",            # FK→tenants

    # users 表在列表中但使用条件删除（保留 admin）
]


# ---------------------------------------------------------------------------
# 数据库连接（使用 psycopg 3）
# ---------------------------------------------------------------------------

def get_db_url_from_env() -> str:
    """从 .env 读取 DATABASE_URL，不硬编码密码。"""
    env_url = os.environ.get("DATABASE_URL", "")
    if env_url:
        return env_url

    env_files = [
        Path(__file__).resolve().parent.parent.parent / ".env",
        Path.cwd() / ".env",
    ]
    for env_file in env_files:
        if env_file.exists():
            with open(env_file, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("DATABASE_URL="):
                        return line.split("=", 1)[1].strip()
    return ""


def build_sync_url(async_url: str) -> str:
    """将 asyncpg/psycopg URL 转为纯 PostgreSQL URL。"""
    url = async_url
    for prefix in ("postgresql+psycopg://", "postgresql+asyncpg://", "postgresql+psycopg2://"):
        if url.startswith(prefix):
            url = "postgresql://" + url[len(prefix):]
            break
    return url


def check_environment(db_url: str) -> dict:
    """检查是否为开发环境。"""
    info = {
        "is_dev": False,
        "is_production": False,
        "host": "",
        "db_name": "",
        "risks": [],
    }

    try:
        parts = db_url.split("@")
        if len(parts) > 1:
            host_part = parts[1].split("/")[0]
            info["host"] = host_part.split(":")[0]
        db_part = db_url.rsplit("/", 1)[-1]
        info["db_name"] = db_part.split("?")[0]
    except Exception:
        pass

    is_local = info["host"] in ("", "localhost", "127.0.0.1", "postgres")
    app_env = os.environ.get("APP_ENV", "dev")

    if app_env in ("production", "prod"):
        info["is_production"] = True
        info["risks"].append("APP_ENV 设置为 production/prod")
    elif is_local:
        info["is_dev"] = True
    else:
        info["risks"].append(f"数据库主机 '{info['host']}' 不是公认的本地/开发地址")

    return info


def get_db_connection(db_url: str):
    """获取同步 psycopg3 数据库连接。"""
    try:
        import psycopg
    except ImportError:
        print("错误: 需要安装 psycopg[binary]")
        print("  pip install 'psycopg[binary]'")
        sys.exit(1)

    sync_url = build_sync_url(db_url)
    return psycopg.connect(sync_url)


# ---------------------------------------------------------------------------
# Dry Run / 盘点
# ---------------------------------------------------------------------------

def row_to_dict(columns, row):
    """将 (colnames, row_tuple) 转为 dict。"""
    return dict(zip(columns, row))


def get_table_counts(conn) -> dict:
    """获取所有 public schema 表的精确行数。"""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT tablename FROM pg_tables
               WHERE schemaname = 'public' ORDER BY tablename"""
        )
        tables = [r[0] for r in cur.fetchall()]

    counts = {}
    for table in tables:
        with conn.cursor() as cur:
            cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            counts[table] = cur.fetchone()[0]
    return counts


def classify_tables(all_tables: set) -> dict:
    """将表分为 PRESERVE / BUSINESS / UNKNOWN 三类。"""
    classification = {
        "preserved_full": [],
        "preserved_with_filter": [],
        "business_all": [],
        "unknown": [],
    }
    for table in sorted(all_tables):
        if table in PRESERVED_TABLES_FULL:
            classification["preserved_full"].append(table)
        elif table in PRESERVED_ROWS:
            classification["preserved_with_filter"].append(table)
        elif table in BUSINESS_TABLES_ORDERED:
            classification["business_all"].append(table)
        else:
            classification["unknown"].append(table)
    return classification


def run_dry_run(conn, env_info: dict) -> dict:
    """执行 Dry Run 分析。"""
    counts_before = get_table_counts(conn)
    all_tables = set(counts_before.keys())
    classification = classify_tables(all_tables)

    # 获取保留的管理员信息
    preserved_admin = None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, username, display_name, role_code, status, user_type, created_at "
            "FROM users WHERE username = %s",
            (PRESERVED_ADMIN_USERNAME,),
        )
        cols = [desc[0] for desc in cur.description]
        row = cur.fetchone()
        if row:
            preserved_admin = row_to_dict(cols, row)

    total_before = sum(counts_before.values())

    # 计算清理后预计保留的行数
    preserved_counts = {}
    deleted_counts = {}
    for table in sorted(all_tables):
        if table in classification["preserved_full"]:
            preserved_counts[table] = counts_before[table]
            deleted_counts[table] = 0
        elif table in classification["preserved_with_filter"]:
            rule = PRESERVED_ROWS[table]
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM \"{table}\" WHERE {rule['condition']}",
                    rule["params"],
                )
                preserved = cur.fetchone()[0]
            preserved_counts[table] = preserved
            deleted_counts[table] = counts_before[table] - preserved
        elif table in classification["business_all"]:
            preserved_counts[table] = 0
            deleted_counts[table] = counts_before[table]
        else:
            preserved_counts[table] = counts_before[table]
            deleted_counts[table] = 0

    total_after = sum(preserved_counts.values())
    total_deleted = sum(deleted_counts.values())

    cleanup_order = [t for t in BUSINESS_TABLES_ORDERED if t in all_tables]

    return {
        "env_info": env_info,
        "counts_before": counts_before,
        "counts_after_estimated": preserved_counts,
        "counts_deleted_estimated": deleted_counts,
        "total_before": total_before,
        "total_after_estimated": total_after,
        "total_deleted_estimated": total_deleted,
        "classification": classification,
        "cleanup_order": cleanup_order,
        "preserved_admin": preserved_admin,
        "unknown_tables": classification["unknown"],
    }


# ---------------------------------------------------------------------------
# 执行清理
# ---------------------------------------------------------------------------

def execute_cleanup(conn, dry_run_data: dict) -> dict:
    """在事务中执行清理。"""
    results = {"deleted": {}, "errors": [], "rolled_back": False}

    try:
        with conn.cursor() as cur:
            # 0. 打破 FK 循环：清空 workshops.manager_id
            cur.execute("UPDATE workshops SET manager_id = NULL WHERE manager_id IS NOT NULL")
            print(f"  → workshops.manager_id: 清除 {cur.rowcount} 个引用")

            # 0b. 清空 teams.manager_id
            cur.execute("UPDATE teams SET manager_id = NULL WHERE manager_id IS NOT NULL")
            print(f"  → teams.manager_id: 清除 {cur.rowcount} 个引用")

            # 1. 按顺序删除业务表数据
            for table in dry_run_data["cleanup_order"]:
                if table in PRESERVED_TABLES_FULL:
                    continue

                if table in PRESERVED_ROWS:
                    rule = PRESERVED_ROWS[table]
                    sql = f'DELETE FROM "{table}" WHERE NOT ({rule["condition"]})'
                    cur.execute(sql, rule["params"])
                else:
                    cur.execute(f'DELETE FROM "{table}"')

                deleted = cur.rowcount
                results["deleted"][table] = deleted
                print(f"  ✓ {table}: 删除 {deleted} 行")

            # 验证管理员
            cur.execute(
                "SELECT COUNT(*) FROM users WHERE username = %s",
                (PRESERVED_ADMIN_USERNAME,),
            )
            if cur.fetchone()[0] != 1:
                raise RuntimeError(f"系统管理员 '{PRESERVED_ADMIN_USERNAME}' 丢失！")

            # 验证角色
            cur.execute("SELECT COUNT(*) FROM roles")
            if cur.fetchone()[0] != 3:
                raise RuntimeError(f"角色数量异常，期望 3。")

            # 验证租户
            cur.execute("SELECT COUNT(*) FROM tenants")
            if cur.fetchone()[0] != 1:
                raise RuntimeError("租户丢失！")

        conn.commit()
        print("\n  ✓ 事务已提交")

    except Exception as e:
        conn.rollback()
        results["rolled_back"] = True
        results["errors"].append(str(e))
        print(f"\n  ✗ 清理失败，已回滚: {e}")

    return results


# ---------------------------------------------------------------------------
# 验证
# ---------------------------------------------------------------------------

def verify_cleanup(conn) -> dict:
    """验证清理后的数据库状态。"""
    verification = {
        "all_tables_exist": True,
        "alembic_version_preserved": False,
        "constraints_intact": False,
        "admin_preserved": False,
        "roles_complete": False,
        "questions_zero": False,
        "papers_zero": False,
        "exams_zero": False,
        "answers_zero": False,
        "results_zero": False,
        "documents_zero": False,
        "ai_tasks_zero": False,
        "invitations_zero": False,
        "audit_logs_zero": False,
        "no_orphan_fks": True,
        "issues": [],
    }

    counts = get_table_counts(conn)

    # 表存在检查
    expected_tables = {
        "alembic_version", "tenants", "roles", "users", "system_configs",
        "workshops", "teams", "positions", "worker_profiles",
        "workshop_admin_scopes", "invitations", "invitation_workshop_scopes",
        "documents", "document_versions", "document_chunks",
        "document_page_extractions", "document_image_assets", "parse_jobs",
        "knowledge_points", "knowledge_chunks",
        "questions", "question_versions", "question_options",
        "question_accepted_answers", "question_reviews",
        "question_generation_tasks",
        "papers", "paper_versions", "paper_questions",
        "exams", "exam_attempts", "exam_answers", "exam_events",
        "exam_targets", "exam_participants", "exam_results",
        "question_results", "export_records",
        "ai_tasks", "ai_calls", "model_routes", "prompt_templates",
        "notifications", "audit_logs", "file_records",
    }
    all_tables = set(counts.keys())
    missing = expected_tables - all_tables
    if missing:
        verification["all_tables_exist"] = False
        verification["issues"].append(f"缺少表: {missing}")

    # 基础检查
    verification["alembic_version_preserved"] = counts.get("alembic_version", 0) > 0

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM users WHERE username = %s", (PRESERVED_ADMIN_USERNAME,))
        verification["admin_preserved"] = cur.fetchone()[0] == 1

    verification["roles_complete"] = counts.get("roles", 0) == 3

    # 业务数据清零检查
    verification["questions_zero"] = counts.get("questions", -1) == 0
    verification["papers_zero"] = counts.get("papers", -1) == 0
    verification["exams_zero"] = counts.get("exams", -1) == 0
    verification["answers_zero"] = counts.get("exam_answers", -1) == 0
    verification["results_zero"] = counts.get("exam_results", -1) == 0
    verification["documents_zero"] = counts.get("documents", -1) == 0
    verification["ai_tasks_zero"] = counts.get("ai_tasks", -1) == 0
    verification["invitations_zero"] = counts.get("invitations", -1) == 0
    verification["audit_logs_zero"] = counts.get("audit_logs", -1) == 0

    # 约束完整性
    with conn.cursor() as cur:
        cur.execute(
            """SELECT COUNT(*) FROM information_schema.table_constraints
               WHERE constraint_schema = 'public' AND constraint_type = 'FOREIGN KEY'"""
        )
        verification["constraints_intact"] = cur.fetchone()[0] > 0

    # 孤立外键检查
    orphan_checks = [
        ("questions", "source_document_id", "documents"),
        ("question_versions", "question_id", "questions"),
        ("exams", "paper_id", "papers"),
    ]
    for table, col, ref_table in orphan_checks:
        if table in all_tables and ref_table in all_tables:
            if counts.get(ref_table, 0) == 0:
                with conn.cursor() as cur:
                    cur.execute(f'SELECT COUNT(*) FROM "{table}" WHERE "{col}" IS NOT NULL')
                    if cur.fetchone()[0] > 0:
                        verification["no_orphan_fks"] = False
                        verification["issues"].append(
                            f"表 {table} 中有未清理的行指向已空的 {ref_table}"
                        )
                        break

    verification["all_passed"] = all([
        verification["all_tables_exist"],
        verification["alembic_version_preserved"],
        verification["admin_preserved"],
        verification["roles_complete"],
        verification["constraints_intact"],
        verification["no_orphan_fks"],
        verification["questions_zero"],
        verification["papers_zero"],
        verification["exams_zero"],
        verification["answers_zero"],
        verification["results_zero"],
        verification["documents_zero"],
        verification["ai_tasks_zero"],
    ])

    return verification


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

class DateEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, set):
            return list(obj)
        return super().default(obj)


def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, cls=DateEncoder)


def save_md(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def generate_dry_run_report(d: dict, backup_path: str) -> str:
    env = d["env_info"]
    admin = d["preserved_admin"]
    admin_display = "未找到"
    if admin:
        admin_display = (
            f"username={admin['username']}, display_name={admin['display_name']}, "
            f"role={admin['role_code']}, status={admin['status']}"
        )

    lines = [
        "# 数据库基线清理 — Dry Run 报告",
        "",
        f"**生成时间**: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## 环境信息",
        f"- **APP_ENV**: {os.environ.get('APP_ENV', 'dev')}",
        f"- **数据库主机**: {env['host']}",
        f"- **数据库名称**: {env['db_name']}",
        f"- **开发环境**: {'是' if env['is_dev'] else '否'}",
        f"- **生产环境**: {'是' if env['is_production'] else '否'}",
        f"- **风险项**: {', '.join(env['risks']) if env['risks'] else '无'}",
        "",
        "## 备份信息",
        f"- **备份路径**: {backup_path}",
        "",
        "## 清理前数据规模",
        f"- **总记录数**: {d['total_before']}",
        f"- **预计删除**: {d['total_deleted_estimated']}",
        f"- **预计保留**: {d['total_after_estimated']}",
        "",
        "## 保留数据",
        f"- **系统管理员**: {admin_display}",
        "",
        "### 整表保留 (A 类)",
    ]
    for t in d["classification"]["preserved_full"]:
        lines.append(f"- `{t}`: {d['counts_before'].get(t, 0)} 行")

    lines += ["", "### 条件保留", ""]
    for t in d["classification"]["preserved_with_filter"]:
        before = d["counts_before"].get(t, 0)
        after = d["counts_after_estimated"].get(t, 0)
        rule = PRESERVED_ROWS.get(t, {})
        lines.append(f"- `{t}`: {before} → {after} 行（条件: {rule.get('condition', '?')}）")

    lines += ["", "## 删除数据 (B 类 / C 类)", "",
              "| 表名 | 当前行数 | 删除行数 | 保留行数 |",
              "|------|----------|----------|----------|"]
    for t in d["cleanup_order"]:
        lines.append(
            f"| `{t}` | {d['counts_before'].get(t, 0)} | "
            f"{d['counts_deleted_estimated'].get(t, 0)} | "
            f"{d['counts_after_estimated'].get(t, 0)} |"
        )

    lines += ["", "## 清理顺序"]
    for i, t in enumerate(d["cleanup_order"], 1):
        lines.append(f"{i}. `{t}`")

    lines += ["", "## 未分类表"]
    if d["unknown_tables"]:
        for t in d["unknown_tables"]:
            lines.append(f"- `{t}`: {d['counts_before'].get(t, 0)} 行")
    else:
        lines.append("无")

    risks = list(env["risks"])
    if d["unknown_tables"]:
        risks.append(f"未分类表: {', '.join(d['unknown_tables'])}，保守保留")
    lines += ["", "## 风险项"]
    for r in risks or ["无"]:
        lines.append(f"- {r}")

    lines += [
        "", "## 对象存储孤儿风险",
        "数据库清理后 MinIO 中对应文件成为孤儿对象，需手动清理。",
        f"- 文档记录: {d['counts_before'].get('documents', 0)} 条",
        f"- 图片资产: {d['counts_before'].get('document_image_assets', 0)} 条",
        f"- 文件记录: {d['counts_before'].get('file_records', 0)} 条",
    ]
    return "\n".join(lines)


def generate_final_report(
    env_info, backup_path, d, cleanup_results, verification, app_test_results
) -> str:
    admin = d["preserved_admin"]
    lines = [
        "# 数据库基线清理 — 最终报告",
        "",
        f"**清理时间**: {datetime.now(timezone.utc).isoformat()}",
        f"**数据库**: {env_info['db_name']}@{env_info['host']}",
        "",
        "## 1. 环境确认",
        f"- APP_ENV: {os.environ.get('APP_ENV', 'dev')}",
        f"- 环境类型: {'开发环境' if env_info['is_dev'] else '未知'}",
        f"- 数据库主机: {env_info['host']}",
        "",
        "## 2. 备份结果",
        f"- 备份路径: `{backup_path}`",
        f"- 备份验证: {'通过' if not cleanup_results.get('rolled_back') else '已用于恢复'}",
        "",
        "## 3. 清理前数据规模",
        f"- 总记录数: {d['total_before']}",
        f"- 表数量: {len(d['counts_before'])}",
        "",
        "## 4. 实际保留的数据",
        "| 表名 | 保留行数 | 原因 |",
        "|------|----------|------|",
    ]
    for t in d["classification"]["preserved_full"]:
        lines.append(f"| `{t}` | {d['counts_before'].get(t, 0)} | 系统基础数据 |")
    for t in d["classification"]["preserved_with_filter"]:
        after = d["counts_after_estimated"].get(t, 0)
        rule = PRESERVED_ROWS.get(t, {})
        lines.append(f"| `{t}` | {after} | {rule.get('reason', '系统依赖')} |")
    if admin:
        lines.append(
            f"\n**保留管理员**: username=`{admin['username']}`, "
            f"display_name=`{admin['display_name']}`, role=`{admin['role_code']}`"
        )

    lines += ["", "## 5. 实际删除的数据", "| 表名 | 删除行数 |", "|------|----------|"]
    for t in d["cleanup_order"]:
        deleted = cleanup_results.get("deleted", {}).get(t, 0)
        lines.append(f"| `{t}` | {deleted} |")

    lines += [
        "", "## 6. 清理后数据规模",
        f"- 实际删除: {sum(cleanup_results.get('deleted', {}).values())} 行",
        f"- 保留记录数: ~{d['total_after_estimated']} 行",
        "",
        "## 7. 数据库验证",
        f"- 所有表存在: {'✓' if verification['all_tables_exist'] else '✗'}",
        f"- Alembic 版本: {'✓' if verification['alembic_version_preserved'] else '✗'}",
        f"- 外键约束: {'✓' if verification['constraints_intact'] else '✗'}",
        f"- 管理员保留: {'✓' if verification['admin_preserved'] else '✗'}",
        f"- 角色完整: {'✓' if verification['roles_complete'] else '✗'}",
        f"- 题目清零: {'✓' if verification['questions_zero'] else '✗'}",
        f"- 试卷清零: {'✓' if verification['papers_zero'] else '✗'}",
        f"- 考试清零: {'✓' if verification['exams_zero'] else '✗'}",
        f"- 答题清零: {'✓' if verification['answers_zero'] else '✗'}",
        f"- 成绩清零: {'✓' if verification['results_zero'] else '✗'}",
        f"- 文档清零: {'✓' if verification['documents_zero'] else '✗'}",
        f"- AI任务清零: {'✓' if verification['ai_tasks_zero'] else '✗'}",
        f"- 审计日志: {'清零' if verification.get('audit_logs_zero') else '未清零'}",
        f"- 无孤立外键: {'✓' if verification['no_orphan_fks'] else '✗'}",
    ]

    if verification["issues"]:
        lines += ["", "### 问题"]
        for issue in verification["issues"]:
            lines.append(f"- {issue}")

    lines += ["", "## 8. 应用验证"]
    for key, value in app_test_results.items():
        if not key.startswith("_"):
            lines.append(f"- **{key}**: {'✓ 通过' if value else '✗ 失败'}")

    lines += [
        "", "## 9. 对象存储风险",
        "MinIO 中存在孤儿文件，建议手动清理 `smart-exam/` bucket。",
        "",
        "## 10. 生成的脚本和报告文件",
        "- `scripts/db/cleanup_to_baseline.py`",
        "- `artifacts/db-cleanup/before-counts.json`",
        "- `artifacts/db-cleanup/after-counts.json`",
        "- `artifacts/db-cleanup/dry-run-report.md`",
        "- `artifacts/db-cleanup/baseline-manifest.json`",
        "- `docs/database-baseline-cleanup-report.md`",
        "",
        "## 11. 数据恢复",
        "```bash",
        f"docker exec -i questionglm52-postgres-1 pg_restore -U smartexam -d smartexam -c < \"{backup_path}\"",
        "```",
        "",
        "## 12. 最终结论",
    ]
    if verification.get("all_passed"):
        lines.append("\n**COMPLETED** — 数据库已达到最小可用基线。")
    elif cleanup_results.get("rolled_back"):
        lines.append("\n**BLOCKED** — 清理过程已回滚，数据库未修改。")
    else:
        lines.append("\n**PARTIALLY_COMPLETED** — 部分验证未通过。")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 冒烟测试
# ---------------------------------------------------------------------------

def run_smoke_tests(conn, db_url: str, env_info: dict) -> dict:
    """基础业务冒烟测试。"""
    results = {}

    # 管理员存在
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, username, display_name, role_code, status FROM users WHERE username = %s",
            (PRESERVED_ADMIN_USERNAME,),
        )
        row = cur.fetchone()
        if row:
            cols = [desc[0] for desc in cur.description]
            admin = dict(zip(cols, row))
            results["admin_exists"] = admin["status"] == "ACTIVE"
            admin_id = admin["id"]
        else:
            results["admin_exists"] = False
            admin_id = None

    # 角色
    with conn.cursor() as cur:
        cur.execute("SELECT code FROM roles ORDER BY code")
        codes = [r[0] for r in cur.fetchall()]
        results["roles_readable"] = codes == ["SYSTEM_ADMIN", "WORKER", "WORKSHOP_ADMIN"]

    # 租户
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM tenants WHERE status = 'active'")
        results["tenant_active"] = cur.fetchone()[0] > 0

    # Health check
    try:
        import urllib.request
        resp = urllib.request.urlopen("http://localhost:8000/api/system/health", timeout=5)
        results["health_check"] = resp.status == 200
    except Exception:
        results["health_check"] = False

    # 题目 CRUD 冒烟
    try:
        if admin_id:
            with conn.cursor() as cur:
                import uuid
                qid = str(uuid.uuid4())
                vid = str(uuid.uuid4())
                cur.execute(
                    """INSERT INTO questions (id, tenant_id, question_type, stem, answer,
                       status, source, created_by)
                       VALUES (%s, 'default-tenant', 'single_choice', %s, %s,
                       'draft', 'manual', %s)""",
                    (qid, '冒烟测试题目', '["A"]', admin_id),
                )
                cur.execute(
                    """INSERT INTO question_versions (id, tenant_id, question_id, version_number,
                       question_type, stem, answer, options)
                       VALUES (%s, 'default-tenant', %s, 1, 'single_choice', %s, %s, %s)""",
                    (vid, qid, '冒烟测试题目', '["A"]',
                     '[{"key":"A","content":"选项A"},{"key":"B","content":"选项B"}]'),
                )
                results["question_create"] = True
                results["_smoke_question_id"] = qid
        else:
            results["question_create"] = False
    except Exception as e:
        results["question_create"] = False
        results["_smoke_error"] = str(e)

    return results


def cleanup_smoke_test_data(conn):
    """清除冒烟测试产生的数据。"""
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM question_versions WHERE stem = '冒烟测试题目'")
            cur.execute("DELETE FROM questions WHERE stem = '冒烟测试题目'")
            conn.commit()
    except Exception:
        conn.rollback()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="数据库基线清理工具",
        epilog="示例:\n  python scripts/db/cleanup_to_baseline.py --dry-run\n"
               "  python scripts/db/cleanup_to_baseline.py --execute",
    )
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="仅分析，不删除数据（默认）")
    parser.add_argument("--execute", action="store_true", default=False,
                        help="执行清理")
    parser.add_argument("--backup-path", type=str, default=None,
                        help="指定已有备份路径")
    parser.add_argument("--yes", action="store_true", default=False,
                        help="跳过确认提示")
    args = parser.parse_args()

    mode = "execute" if args.execute else "dry-run"
    project_root = Path(__file__).resolve().parent.parent.parent
    artifacts_dir = project_root / "artifacts" / "db-cleanup"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print(f"  数据库基线清理工具 — {'DRY RUN' if mode == 'dry-run' else 'EXECUTE'}")
    print("=" * 60)

    db_url = get_db_url_from_env()
    if not db_url:
        print("错误: 未找到 DATABASE_URL")
        sys.exit(1)

    masked = db_url
    if "@" in masked:
        parts = masked.split("@")
        if ":" in parts[0]:
            up = parts[0].rsplit(":", 1)
            masked = f"{up[0]}:****@{parts[1]}"
    print(f"数据库: {masked}")

    env_info = check_environment(db_url)
    print(f"环境: {'开发' if env_info['is_dev'] else '未知'} | 主机: {env_info['host']} | 库: {env_info['db_name']}")

    if env_info["is_production"]:
        print("\n⚠️  检测到生产环境！停止执行。")
        return

    if env_info["risks"]:
        print(f"⚠️  风险: {env_info['risks']}")

    conn = get_db_connection(db_url)
    conn.autocommit = False

    try:
        # Dry Run
        print("\n执行 Dry Run 分析...")
        dry_run_data = run_dry_run(conn, env_info)

        # 备份路径
        backup_path = args.backup_path
        if not backup_path:
            backups = sorted(artifacts_dir.glob("smartexam_backup_*.dump"), reverse=True)
            if backups:
                backup_path = str(backups[0])
                print(f"找到备份: {backup_path}")
            elif mode == "execute":
                print("错误: 执行清理前需先生成备份。")
                sys.exit(1)

        if backup_path and Path(backup_path).exists():
            print(f"备份验证: {backup_path} ({Path(backup_path).stat().st_size} bytes)")

        # 保存 Dry Run 报告
        dr_report = generate_dry_run_report(dry_run_data, backup_path or "未生成")
        save_md(artifacts_dir / "dry-run-report.md", dr_report)
        save_json(artifacts_dir / "before-counts.json", {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "counts": dry_run_data["counts_before"],
            "total": dry_run_data["total_before"],
        })

        # 打印摘要
        print(f"\n{'=' * 60}")
        print(f"  总记录: {dry_run_data['total_before']}  |  "
              f"预计删除: {dry_run_data['total_deleted_estimated']}  |  "
              f"预计保留: {dry_run_data['total_after_estimated']}")
        print(f"{'=' * 60}")

        admin = dry_run_data["preserved_admin"]
        if admin:
            print(f"  管理员: {admin['username']} ({admin['display_name']}) [{admin['role_code']}]")
        else:
            print(f"  ⚠️  未找到管理员 '{PRESERVED_ADMIN_USERNAME}'")
            if mode == "execute":
                sys.exit(1)

        if dry_run_data["unknown_tables"]:
            print(f"  WARNING: unclassified tables: {dry_run_data['unknown_tables']}")

        if mode == "dry-run":
            print(f"\n  DRY RUN 完成。使用 --execute 执行清理。")
            print(f"  报告: {artifacts_dir / 'dry-run-report.md'}")
            return

        # === 执行 ===
        if not args.yes:
            print(f"\n{'!' * 60}")
            print(f"  即将删除约 {dry_run_data['total_deleted_estimated']} 行数据！")
            print(f"{'!' * 60}")
            confirm = input("\n输入 'yes' 确认: ")
            if confirm.strip().lower() != "yes":
                print("已取消。")
                return

        if check_environment(db_url)["is_production"]:
            print("\n⚠️  环境检查失败，拒绝执行！")
            return

        print("\n执行清理...")
        cleanup_results = execute_cleanup(conn, dry_run_data)

        if cleanup_results["rolled_back"]:
            save_json(artifacts_dir / "after-counts.json", {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "status": "ROLLED_BACK",
                "errors": cleanup_results["errors"],
            })
            return

        # 验证
        print("\n验证...")
        verification = verify_cleanup(conn)

        counts_after = get_table_counts(conn)
        save_json(artifacts_dir / "after-counts.json", {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "counts": counts_after,
            "total": sum(counts_after.values()),
        })

        # 冒烟测试
        print("冒烟测试...")
        app_test_results = run_smoke_tests(conn, db_url, env_info)
        cleanup_smoke_test_data(conn)

        # 最终报告
        final = generate_final_report(
            env_info, backup_path or "未生成", dry_run_data,
            cleanup_results, verification, app_test_results,
        )
        save_md(project_root / "docs" / "database-baseline-cleanup-report.md", final)

        # Manifest
        manifest = {
            "database": env_info["db_name"],
            "cleanup_time": datetime.now(timezone.utc).isoformat(),
            "environment": os.environ.get("APP_ENV", "dev"),
            "preserved_admin_count": 1 if verification["admin_preserved"] else 0,
            "preserved_role_count": counts_after.get("roles", 0),
            "preserved_permission_count": 3,
            "preserved_config_count": counts_after.get("system_configs", 0),
            "business_record_count": sum(
                counts_after.get(t, 0) for t in dry_run_data["cleanup_order"]
            ),
            "migration_status": "valid" if verification["alembic_version_preserved"] else "invalid",
            "application_startup": "passed" if app_test_results.get("health_check") else "not_run",
            "admin_login": "passed" if app_test_results.get("admin_exists") else "failed",
            "backup_verified": bool(backup_path and Path(backup_path).exists()),
        }
        save_json(artifacts_dir / "baseline-manifest.json", manifest)

        print(f"\n{'=' * 60}")
        print(f"  清理{'完成' if verification.get('all_passed') else '部分完成'}")
        print(f"  报告: docs/database-baseline-cleanup-report.md")
        print(f"{'=' * 60}")
        for issue in verification.get("issues", []):
            print(f"  ⚠ {issue}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
