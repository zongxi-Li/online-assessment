"""source document image references

Revision ID: 0028
Revises: 0027
Create Date: 2026-07-09 18:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_document_image_references",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=False),
        sa.Column("generation_task_id", sa.String(length=36), nullable=False),
        sa.Column("image_asset_id", sa.String(length=36), nullable=False),
        sa.Column("image_occurrence_id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_block_id", sa.String(length=36), nullable=False),
        sa.Column("relation_type", sa.String(length=50), nullable=False, server_default="INSPECTION_OBJECT_IMAGE"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("binding_method", sa.String(length=50), nullable=False, server_default="VISUAL_MODEL_ANNOTATED_PAGE"),
        sa.Column("review_status", sa.String(length=40), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["generation_task_id"], ["question_generation_tasks.id"]),
        sa.ForeignKeyConstraint(["image_asset_id"], ["source_document_image_assets.id"]),
        sa.ForeignKeyConstraint(["image_occurrence_id"], ["source_document_image_occurrences.id"]),
        sa.ForeignKeyConstraint(["knowledge_block_id"], ["document_knowledge_blocks.id"]),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "knowledge_block_id",
            "image_asset_id",
            "image_occurrence_id",
            name="uq_source_doc_image_ref_kb_asset_occurrence",
        ),
    )
    op.create_index("ix_source_document_image_references_tenant_id", "source_document_image_references", ["tenant_id"])
    op.create_index(
        "ix_source_document_image_references_source_document_id",
        "source_document_image_references",
        ["source_document_id"],
    )
    op.create_index(
        "ix_source_document_image_references_generation_task_id",
        "source_document_image_references",
        ["generation_task_id"],
    )
    op.create_index(
        "ix_source_document_image_references_image_asset_id",
        "source_document_image_references",
        ["image_asset_id"],
    )
    op.create_index(
        "ix_source_document_image_references_image_occurrence_id",
        "source_document_image_references",
        ["image_occurrence_id"],
    )
    op.create_index(
        "ix_source_document_image_references_knowledge_block_id",
        "source_document_image_references",
        ["knowledge_block_id"],
    )
    op.create_index(
        "ix_source_document_image_references_review_status",
        "source_document_image_references",
        ["review_status"],
    )


def downgrade() -> None:
    op.drop_index("ix_source_document_image_references_review_status", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_knowledge_block_id", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_image_occurrence_id", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_image_asset_id", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_generation_task_id", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_source_document_id", table_name="source_document_image_references")
    op.drop_index("ix_source_document_image_references_tenant_id", table_name="source_document_image_references")
    op.drop_table("source_document_image_references")
