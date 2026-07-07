"""document parse tasks

Revision ID: 0026
Revises: 0025
Create Date: 2026-07-08 10:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_parse_tasks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("parse_type", sa.String(length=50), nullable=False, server_default="PDF_VISUAL_PARSE_V2"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_stage", sa.String(length=60), nullable=False, server_default="CREATED"),
        sa.Column("current_stage_label", sa.String(length=100), nullable=False, server_default="已创建解析任务"),
        sa.Column("total_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_steps", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("current_step", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_parse_tasks_tenant_id", "document_parse_tasks", ["tenant_id"])
    op.create_index("ix_document_parse_tasks_document_id", "document_parse_tasks", ["document_id"])
    op.create_index("ix_document_parse_tasks_parse_type", "document_parse_tasks", ["parse_type"])
    op.create_index("ix_document_parse_tasks_status", "document_parse_tasks", ["status"])
    op.create_index("ix_document_parse_tasks_current_stage", "document_parse_tasks", ["current_stage"])


def downgrade() -> None:
    op.drop_index("ix_document_parse_tasks_current_stage", table_name="document_parse_tasks")
    op.drop_index("ix_document_parse_tasks_status", table_name="document_parse_tasks")
    op.drop_index("ix_document_parse_tasks_parse_type", table_name="document_parse_tasks")
    op.drop_index("ix_document_parse_tasks_document_id", table_name="document_parse_tasks")
    op.drop_index("ix_document_parse_tasks_tenant_id", table_name="document_parse_tasks")
    op.drop_table("document_parse_tasks")
