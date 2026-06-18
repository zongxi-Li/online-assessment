"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-06-17
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # identity
    op.create_table(
        "tenants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), unique=True, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("config", sa.Text),
        sa.Column("max_users", sa.Integer, server_default="1000"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )

    op.create_table(
        "organizations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("parent_id", sa.String(36), sa.ForeignKey("organizations.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("path", sa.String(500), server_default=""),
        sa.Column("org_type", sa.String(50), server_default="department"),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_organizations_tenant_id", "organizations", ["tenant_id"])

    op.create_table(
        "roles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("permissions", sa.Text, server_default="[]"),
        sa.Column("is_system", sa.Boolean, server_default="0"),
        sa.Column("is_super_admin", sa.Boolean, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_roles_tenant_id", "roles", ["tenant_id"])

    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("username", sa.String(100), unique=True),
        sa.Column("phone", sa.String(20)),
        sa.Column("email", sa.String(200)),
        sa.Column("hashed_password", sa.String(500)),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("avatar", sa.String(500)),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("user_type", sa.String(50), server_default="student"),
        sa.Column("wechat_openid", sa.String(100), unique=True),
        sa.Column("wechat_unionid", sa.String(100)),
        sa.Column("wechat_nickname", sa.String(100)),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id")),
        sa.Column("role_id", sa.String(36), sa.ForeignKey("roles.id")),
        sa.Column("role_code", sa.String(100)),
        sa.Column("permissions", sa.Text, server_default="[]"),
        sa.Column("is_super_admin", sa.Boolean, server_default="0"),
        sa.Column("total_exams", sa.Integer, server_default="0"),
        sa.Column("total_practice", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])

    op.create_table(
        "classes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("course_name", sa.String(200)),
        sa.Column("teacher_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("student_count", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_classes_tenant_id", "classes", ["tenant_id"])

    op.create_table(
        "class_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("class_id", sa.String(36), sa.ForeignKey("classes.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(50), server_default="student"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # content
    op.create_table(
        "courses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_courses_tenant_id", "courses", ["tenant_id"])

    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("file_type", sa.String(20), nullable=False),
        sa.Column("file_size", sa.Integer, server_default="0"),
        sa.Column("file_hash", sa.String(64)),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), server_default="uploaded"),
        sa.Column("page_count", sa.Integer, server_default="0"),
        sa.Column("current_version", sa.Integer, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_documents_tenant_id", "documents", ["tenant_id"])

    op.create_table(
        "document_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("file_hash", sa.String(64)),
        sa.Column("extracted_text", sa.Text),
        sa.Column("page_count", sa.Integer, server_default="0"),
        sa.Column("parsed_status", sa.String(20), server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_document_versions_tenant_id", "document_versions", ["tenant_id"])

    op.create_table(
        "parse_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("document_version_id", sa.String(36), sa.ForeignKey("document_versions.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued"),
        sa.Column("progress", sa.Integer, server_default="0"),
        sa.Column("stage", sa.String(50), server_default="ingest"),
        sa.Column("message", sa.Text),
        sa.Column("error_code", sa.String(100)),
        sa.Column("error_message", sa.Text),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("retry_count", sa.Integer, server_default="0"),
        sa.Column("max_retries", sa.Integer, server_default="3"),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_parse_jobs_tenant_id", "parse_jobs", ["tenant_id"])

    op.create_table(
        "chapters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("document_version_id", sa.String(36), sa.ForeignKey("document_versions.id")),
        sa.Column("parent_id", sa.String(36), sa.ForeignKey("chapters.id")),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("level", sa.Integer, server_default="1"),
        sa.Column("sort_order", sa.Integer, server_default="0"),
        sa.Column("content_summary", sa.Text),
        sa.Column("page_start", sa.Integer),
        sa.Column("page_end", sa.Integer),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_chapters_tenant_id", "chapters", ["tenant_id"])

    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("chapter_id", sa.String(36), sa.ForeignKey("chapters.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("canonical_name", sa.String(200)),
        sa.Column("description", sa.Text),
        sa.Column("importance", sa.Integer, server_default="3"),
        sa.Column("cognitive_levels", sa.Text, server_default="[]"),
        sa.Column("prerequisites", sa.Text, server_default="[]"),
        sa.Column("source_refs", sa.Text, server_default="[]"),
        sa.Column("status", sa.String(20), server_default="draft"),
        sa.Column("version", sa.Integer, server_default="1"),
        sa.Column("tags", sa.Text, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_knowledge_points_tenant_id", "knowledge_points", ["tenant_id"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("knowledge_point_id", sa.String(36), sa.ForeignKey("knowledge_points.id"), nullable=False),
        sa.Column("document_version_id", sa.String(36), sa.ForeignKey("document_versions.id")),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("chunk_index", sa.Integer, server_default="0"),
        sa.Column("page_number", sa.Integer),
        sa.Column("embedding_model", sa.String(100)),
        sa.Column("embedding", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_knowledge_chunks_tenant_id", "knowledge_chunks", ["tenant_id"])

    # question
    op.create_table(
        "questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("stem", sa.Text, nullable=False),
        sa.Column("stem_html", sa.Text),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("analysis", sa.Text),
        sa.Column("difficulty", sa.Float, server_default="0.5"),
        sa.Column("cognitive_level", sa.String(50)),
        sa.Column("score", sa.Float, server_default="1.0"),
        sa.Column("status", sa.String(30), server_default="draft"),
        sa.Column("current_version", sa.Integer, server_default="1"),
        sa.Column("source", sa.String(30), server_default="manual"),
        sa.Column("source_task_id", sa.String(36)),
        sa.Column("knowledge_point_ids", sa.Text, server_default="[]"),
        sa.Column("tags", sa.Text, server_default="[]"),
        sa.Column("quality_score", sa.Float),
        sa.Column("usage_count", sa.Integer, server_default="0"),
        sa.Column("correct_rate", sa.Float),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_questions_tenant_id", "questions", ["tenant_id"])

    op.create_table(
        "question_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("stem", sa.Text, nullable=False),
        sa.Column("stem_html", sa.Text),
        sa.Column("options", sa.Text, server_default="[]"),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("analysis", sa.Text),
        sa.Column("difficulty", sa.Float, server_default="0.5"),
        sa.Column("cognitive_level", sa.String(50)),
        sa.Column("score", sa.Float, server_default="1.0"),
        sa.Column("change_note", sa.Text),
        sa.Column("created_by_model", sa.String(100)),
        sa.Column("prompt_version", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_question_versions_tenant_id", "question_versions", ["tenant_id"])

    op.create_table(
        "question_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_version_id", sa.String(36), sa.ForeignKey("question_versions.id"), nullable=False),
        sa.Column("reviewer_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column("comment", sa.Text),
        sa.Column("quality_checks", sa.Text, server_default="{}"),
        sa.Column("duplicate_score", sa.Float),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_question_reviews_tenant_id", "question_reviews", ["tenant_id"])

    op.create_table(
        "question_generation_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("status", sa.String(20), server_default="queued"),
        sa.Column("progress", sa.Integer, server_default="0"),
        sa.Column("stage", sa.String(50), server_default="preparing"),
        sa.Column("config", sa.Text, server_default="{}"),
        sa.Column("knowledge_point_ids", sa.Text, server_default="[]"),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("count", sa.Integer, server_default="5"),
        sa.Column("difficulty_min", sa.Float, server_default="0.3"),
        sa.Column("difficulty_max", sa.Float, server_default="0.7"),
        sa.Column("style_profile_id", sa.String(36)),
        sa.Column("generated_count", sa.Integer, server_default="0"),
        sa.Column("accepted_count", sa.Integer, server_default="0"),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("retry_count", sa.Integer, server_default="0"),
        sa.Column("max_retries", sa.Integer, server_default="3"),
        sa.Column("error_message", sa.Text),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("model_used", sa.String(100)),
        sa.Column("prompt_version", sa.String(50)),
        sa.Column("tokens_used", sa.Integer, server_default="0"),
        sa.Column("cost", sa.Float, server_default="0.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_question_generation_tasks_tenant_id", "question_generation_tasks", ["tenant_id"])

    op.create_table(
        "style_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("status", sa.String(20), server_default="draft"),
        sa.Column("active_version", sa.Integer, server_default="1"),
        sa.Column("features", sa.Text, server_default="{}"),
        sa.Column("sample_count", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_style_profiles_tenant_id", "style_profiles", ["tenant_id"])

    op.create_table(
        "style_profile_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("style_profile_id", sa.String(36), sa.ForeignKey("style_profiles.id"), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("features", sa.Text, server_default="{}"),
        sa.Column("prompt_text", sa.Text),
        sa.Column("sample_ids", sa.Text, server_default="[]"),
        sa.Column("evaluation_score", sa.Float),
        sa.Column("evaluation_notes", sa.Text),
        sa.Column("is_active", sa.Boolean, server_default="0"),
        sa.Column("model_used", sa.String(100)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_style_profile_versions_tenant_id", "style_profile_versions", ["tenant_id"])

    # paper
    op.create_table(
        "paper_blueprints",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("total_score", sa.Float, server_default="100.0"),
        sa.Column("duration_minutes", sa.Integer, server_default="120"),
        sa.Column("config", sa.Text, server_default="{}"),
        sa.Column("status", sa.String(20), server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_paper_blueprints_tenant_id", "paper_blueprints", ["tenant_id"])

    op.create_table(
        "papers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("blueprint_id", sa.String(36), sa.ForeignKey("paper_blueprints.id")),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("total_score", sa.Float, server_default="100.0"),
        sa.Column("duration_minutes", sa.Integer, server_default="120"),
        sa.Column("status", sa.String(30), server_default="draft"),
        sa.Column("current_version", sa.Integer, server_default="1"),
        sa.Column("version", sa.Integer, server_default="1"),
        sa.Column("is_generated", sa.Boolean, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_papers_tenant_id", "papers", ["tenant_id"])

    op.create_table(
        "paper_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("paper_id", sa.String(36), sa.ForeignKey("papers.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("section_name", sa.String(100)),
        sa.Column("sort_order", sa.Integer, server_default="0"),
        sa.Column("score", sa.Float, server_default="1.0"),
        sa.Column("question_snapshot", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_paper_items_tenant_id", "paper_items", ["tenant_id"])

    # exam
    op.create_table(
        "exams",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("paper_id", sa.String(36), sa.ForeignKey("papers.id"), nullable=False),
        sa.Column("class_id", sa.String(36), sa.ForeignKey("classes.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("exam_type", sa.String(30), server_default="formal"),
        sa.Column("status", sa.String(30), server_default="draft"),
        sa.Column("start_time", sa.DateTime(timezone=True)),
        sa.Column("end_time", sa.DateTime(timezone=True)),
        sa.Column("duration_minutes", sa.Integer, server_default="120"),
        sa.Column("max_attempts", sa.Integer, server_default="1"),
        sa.Column("passing_score", sa.Float, server_default="60.0"),
        sa.Column("is_timed", sa.Boolean, server_default="1"),
        sa.Column("show_result_immediately", sa.Boolean, server_default="0"),
        sa.Column("allow_review", sa.Boolean, server_default="1"),
        sa.Column("shuffle_questions", sa.Boolean, server_default="0"),
        sa.Column("shuffle_options", sa.Boolean, server_default="0"),
        sa.Column("exam_snapshot", sa.Text, server_default="{}"),
        sa.Column("total_participants", sa.Integer, server_default="0"),
        sa.Column("submitted_count", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
    )
    op.create_index("ix_exams_tenant_id", "exams", ["tenant_id"])

    op.create_table(
        "exam_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("attempt_number", sa.Integer, server_default="1"),
        sa.Column("status", sa.String(30), server_default="not_started"),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("deadline", sa.DateTime(timezone=True)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("spent_seconds", sa.Integer, server_default="0"),
        sa.Column("answer_version", sa.Integer, server_default="1"),
        sa.Column("total_score", sa.Float),
        sa.Column("objective_score", sa.Float),
        sa.Column("subjective_score", sa.Float),
        sa.Column("grading_status", sa.String(30), server_default="pending"),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_exam_attempts_tenant_id", "exam_attempts", ["tenant_id"])

    op.create_table(
        "exam_answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("paper_item_id", sa.String(36), sa.ForeignKey("paper_items.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("answer", sa.Text, server_default=""),
        sa.Column("is_marked", sa.Boolean, server_default="0"),
        sa.Column("is_correct", sa.Boolean),
        sa.Column("score", sa.Float),
        sa.Column("client_seq", sa.Integer, server_default="0"),
        sa.Column("base_version", sa.Integer, server_default="1"),
        sa.Column("sync_status", sa.String(20), server_default="synced"),
        sa.Column("saved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "exam_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("event_data", sa.Text, server_default="{}"),
        sa.Column("occurred_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # grading
    op.create_table(
        "grading_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("paper_item_id", sa.String(36), sa.ForeignKey("paper_items.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("student_answer", sa.Text, server_default=""),
        sa.Column("correct_answer", sa.Text, server_default=""),
        sa.Column("max_score", sa.Float, server_default="1.0"),
        sa.Column("status", sa.String(30), server_default="pending"),
        sa.Column("score", sa.Float),
        sa.Column("grade_source", sa.String(20), server_default="rule"),
        sa.Column("confidence", sa.Float),
        sa.Column("ai_feedback", sa.Text),
        sa.Column("rubric", sa.Text),
        sa.Column("reviewer_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.Text),
        sa.Column("original_score", sa.Float),
        sa.Column("model_used", sa.String(100)),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_grading_tasks_tenant_id", "grading_tasks", ["tenant_id"])

    op.create_table(
        "submissions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(30), server_default="pending"),
        sa.Column("total_score", sa.Float),
        sa.Column("max_score", sa.Float, server_default="100.0"),
        sa.Column("objective_score", sa.Float),
        sa.Column("subjective_score", sa.Float),
        sa.Column("is_passed", sa.Boolean),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("rank", sa.Integer),
        sa.Column("grading_summary", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_submissions_tenant_id", "submissions", ["tenant_id"])

    op.create_table(
        "appeals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("submission_id", sa.String(36), sa.ForeignKey("submissions.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("status", sa.String(30), server_default="pending"),
        sa.Column("handler_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("handled_at", sa.DateTime(timezone=True)),
        sa.Column("result", sa.Text),
        sa.Column("score_before", sa.Float),
        sa.Column("score_after", sa.Float),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_appeals_tenant_id", "appeals", ["tenant_id"])

    # learning
    op.create_table(
        "wrong_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id")),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id")),
        sa.Column("wrong_answer", sa.Text, server_default=""),
        sa.Column("correct_answer", sa.Text, server_default=""),
        sa.Column("wrong_count", sa.Integer, server_default="1"),
        sa.Column("last_wrong_at", sa.DateTime(timezone=True)),
        sa.Column("is_mastered", sa.Boolean, server_default="0"),
        sa.Column("mastered_at", sa.DateTime(timezone=True)),
        sa.Column("source", sa.String(30), server_default="exam"),
        sa.Column("knowledge_point_ids", sa.Text, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_wrong_questions_tenant_id", "wrong_questions", ["tenant_id"])

    op.create_table(
        "favorite_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_favorite_questions_tenant_id", "favorite_questions", ["tenant_id"])

    op.create_table(
        "learning_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id")),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id")),
        sa.Column("is_correct", sa.Boolean),
        sa.Column("spent_seconds", sa.Integer, server_default="0"),
        sa.Column("score", sa.Float),
        sa.Column("event_data", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_learning_events_tenant_id", "learning_events", ["tenant_id"])

    op.create_table(
        "knowledge_mastery",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("knowledge_point_id", sa.String(36), sa.ForeignKey("knowledge_points.id"), nullable=False),
        sa.Column("mastery_level", sa.Float, server_default="0.0"),
        sa.Column("total_attempts", sa.Integer, server_default="0"),
        sa.Column("correct_attempts", sa.Integer, server_default="0"),
        sa.Column("last_practiced_at", sa.DateTime(timezone=True)),
        sa.Column("forgetting_curve", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_knowledge_mastery_tenant_id", "knowledge_mastery", ["tenant_id"])

    op.create_table(
        "learning_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("class_id", sa.String(36), sa.ForeignKey("classes.id")),
        sa.Column("report_type", sa.String(30), server_default="personal"),
        sa.Column("period_start", sa.DateTime(timezone=True)),
        sa.Column("period_end", sa.DateTime(timezone=True)),
        sa.Column("total_exams", sa.Integer, server_default="0"),
        sa.Column("avg_score", sa.Float),
        sa.Column("total_practice", sa.Integer, server_default="0"),
        sa.Column("practice_correct_rate", sa.Float),
        sa.Column("weak_points", sa.Text, server_default="[]"),
        sa.Column("strong_points", sa.Text, server_default="[]"),
        sa.Column("recommendations", sa.Text, server_default="[]"),
        sa.Column("summary", sa.Text),
        sa.Column("charts_data", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_learning_reports_tenant_id", "learning_reports", ["tenant_id"])

    op.create_table(
        "recommendations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recommendation_type", sa.String(30), server_default="weak_point"),
        sa.Column("question_ids", sa.Text, server_default="[]"),
        sa.Column("knowledge_point_ids", sa.Text, server_default="[]"),
        sa.Column("reason", sa.Text),
        sa.Column("priority", sa.Integer, server_default="5"),
        sa.Column("is_completed", sa.Boolean, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_recommendations_tenant_id", "recommendations", ["tenant_id"])

    # aiops
    op.create_table(
        "ai_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued"),
        sa.Column("progress", sa.Integer, server_default="0"),
        sa.Column("stage", sa.String(50), server_default=""),
        sa.Column("message", sa.Text),
        sa.Column("input_ref", sa.String(100)),
        sa.Column("output_ref", sa.String(100)),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("retry_count", sa.Integer, server_default="0"),
        sa.Column("max_retries", sa.Integer, server_default="3"),
        sa.Column("error_code", sa.String(100)),
        sa.Column("error_message", sa.Text),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("model_used", sa.String(100)),
        sa.Column("prompt_version", sa.String(50)),
        sa.Column("temperature", sa.Float),
        sa.Column("tokens_input", sa.Integer, server_default="0"),
        sa.Column("tokens_output", sa.Integer, server_default="0"),
        sa.Column("cost", sa.Float, server_default="0.0"),
        sa.Column("latency_ms", sa.Integer, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_ai_tasks_tenant_id", "ai_tasks", ["tenant_id"])

    op.create_table(
        "ai_calls",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("ai_task_id", sa.String(36), sa.ForeignKey("ai_tasks.id")),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column("prompt_template", sa.String(100)),
        sa.Column("prompt_version", sa.String(50)),
        sa.Column("tokens_input", sa.Integer, server_default="0"),
        sa.Column("tokens_output", sa.Integer, server_default="0"),
        sa.Column("cost", sa.Float, server_default="0.0"),
        sa.Column("latency_ms", sa.Integer, server_default="0"),
        sa.Column("status", sa.String(20), server_default="success"),
        sa.Column("schema_valid", sa.Boolean),
        sa.Column("error_message", sa.Text),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_ai_calls_tenant_id", "ai_calls", ["tenant_id"])

    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column("version", sa.String(20), server_default="1.0.0"),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("user_prompt_template", sa.Text, nullable=False),
        sa.Column("output_schema", sa.Text, server_default="{}"),
        sa.Column("temperature", sa.Float, server_default="0.7"),
        sa.Column("max_tokens", sa.Integer, server_default="4096"),
        sa.Column("is_active", sa.Boolean, server_default="1"),
        sa.Column("description", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_prompt_templates_tenant_id", "prompt_templates", ["tenant_id"])

    op.create_table(
        "model_routes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column("primary_model", sa.String(100), nullable=False),
        sa.Column("fallback_model", sa.String(100)),
        sa.Column("is_active", sa.Boolean, server_default="1"),
        sa.Column("priority", sa.Integer, server_default="10"),
        sa.Column("config", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_model_routes_tenant_id", "model_routes", ["tenant_id"])

    # platform
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("notification_type", sa.String(50), server_default="system"),
        sa.Column("is_read", sa.Boolean, server_default="0"),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("link", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("user_name", sa.String(100)),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(50), nullable=False),
        sa.Column("resource_id", sa.String(36)),
        sa.Column("before_value", sa.Text),
        sa.Column("after_value", sa.Text),
        sa.Column("ip_address", sa.String(50)),
        sa.Column("user_agent", sa.String(500)),
        sa.Column("reason", sa.Text),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])

    op.create_table(
        "file_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("file_type", sa.String(20), nullable=False),
        sa.Column("file_size", sa.Integer, server_default="0"),
        sa.Column("file_hash", sa.String(64)),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("storage_type", sa.String(20), server_default="minio"),
        sa.Column("mime_type", sa.String(100)),
        sa.Column("uploaded_by", sa.String(36)),
        sa.Column("purpose", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_file_records_tenant_id", "file_records", ["tenant_id"])

    op.create_table(
        "system_configs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("key", sa.String(100), unique=True, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("value_type", sa.String(20), server_default="string"),
        sa.Column("description", sa.Text),
        sa.Column("category", sa.String(50), server_default="general"),
        sa.Column("is_public", sa.Boolean, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    tables = [
        "system_configs",
        "file_records",
        "audit_logs",
        "notifications",
        "model_routes",
        "prompt_templates",
        "ai_calls",
        "ai_tasks",
        "recommendations",
        "learning_reports",
        "knowledge_mastery",
        "learning_events",
        "favorite_questions",
        "wrong_questions",
        "appeals",
        "submissions",
        "grading_tasks",
        "exam_events",
        "exam_answers",
        "exam_attempts",
        "exams",
        "paper_items",
        "papers",
        "paper_blueprints",
        "style_profile_versions",
        "style_profiles",
        "question_generation_tasks",
        "question_reviews",
        "question_versions",
        "questions",
        "knowledge_chunks",
        "knowledge_points",
        "chapters",
        "parse_jobs",
        "document_versions",
        "documents",
        "courses",
        "class_members",
        "classes",
        "users",
        "roles",
        "organizations",
        "tenants",
    ]
    for t in tables:
        op.drop_table(t)
