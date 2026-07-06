"""question source traces

Revision ID: 0025
Revises: 0024
Create Date: 2026-07-06 02:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_source_traces",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("question_version_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=36), nullable=True),
        sa.Column("source_kind", sa.String(length=40), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("knowledge_block_id", sa.String(length=36), nullable=True),
        sa.Column("visual_block_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("source_locator_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("evidence_snapshot_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["generated_question_candidates.id"]),
        sa.ForeignKeyConstraint(["knowledge_block_id"], ["document_knowledge_blocks.id"]),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["question_version_id"], ["question_versions.id"]),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_question_source_traces_tenant_id", "question_source_traces", ["tenant_id"])
    op.create_index("ix_question_source_traces_question_id", "question_source_traces", ["question_id"])
    op.create_index("ix_question_source_traces_question_version_id", "question_source_traces", ["question_version_id"])
    op.create_index("ix_question_source_traces_candidate_id", "question_source_traces", ["candidate_id"])
    op.create_index("ix_question_source_traces_source_kind", "question_source_traces", ["source_kind"])
    op.create_index("ix_question_source_traces_source_document_id", "question_source_traces", ["source_document_id"])
    op.create_index("ix_question_source_traces_knowledge_block_id", "question_source_traces", ["knowledge_block_id"])


def downgrade() -> None:
    op.drop_index("ix_question_source_traces_knowledge_block_id", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_source_document_id", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_source_kind", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_candidate_id", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_question_version_id", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_question_id", table_name="question_source_traces")
    op.drop_index("ix_question_source_traces_tenant_id", table_name="question_source_traces")
    op.drop_table("question_source_traces")
