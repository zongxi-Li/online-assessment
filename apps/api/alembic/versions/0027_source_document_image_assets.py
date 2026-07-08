"""source document embedded image assets

Revision ID: 0027
Revises: 0026
Create Date: 2026-07-08 11:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_document_image_assets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=False),
        sa.Column("generation_task_id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_ext", sa.String(length=20), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(length=40), nullable=False, server_default="EMBEDDED_IMAGE"),
        sa.Column("source_xref", sa.Integer(), nullable=True),
        sa.Column("image_index", sa.Integer(), nullable=True),
        sa.Column("review_status", sa.String(length=40), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("metadata", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["generation_task_id"], ["question_generation_tasks.id"]),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_document_id", "sha256", "source_xref", name="uq_source_doc_image_asset_doc_sha_xref"),
    )
    op.create_index("ix_source_document_image_assets_source_document_id", "source_document_image_assets", ["source_document_id"])
    op.create_index("ix_source_document_image_assets_generation_task_id", "source_document_image_assets", ["generation_task_id"])
    op.create_index("ix_source_document_image_assets_tenant_id", "source_document_image_assets", ["tenant_id"])
    op.create_index("ix_source_document_image_assets_sha256", "source_document_image_assets", ["sha256"])
    op.create_index("ix_source_document_image_assets_review_status", "source_document_image_assets", ["review_status"])

    op.create_table(
        "source_document_image_occurrences",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=False),
        sa.Column("generation_task_id", sa.String(length=36), nullable=False),
        sa.Column("image_asset_id", sa.String(length=36), nullable=False),
        sa.Column("page_id", sa.String(length=36), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("xref", sa.Integer(), nullable=True),
        sa.Column("bbox_pdf_json", sa.Text(), nullable=True),
        sa.Column("bbox_norm_json", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["generation_task_id"], ["question_generation_tasks.id"]),
        sa.ForeignKeyConstraint(["image_asset_id"], ["source_document_image_assets.id"]),
        sa.ForeignKeyConstraint(["page_id"], ["document_pages.id"]),
        sa.ForeignKeyConstraint(["source_document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_source_document_image_occurrences_source_document_id",
        "source_document_image_occurrences",
        ["source_document_id"],
    )
    op.create_index("ix_source_document_image_occurrences_image_asset_id", "source_document_image_occurrences", ["image_asset_id"])
    op.create_index("ix_source_document_image_occurrences_page_number", "source_document_image_occurrences", ["page_number"])
    op.create_index("ix_source_document_image_occurrences_tenant_id", "source_document_image_occurrences", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_source_document_image_occurrences_tenant_id", table_name="source_document_image_occurrences")
    op.drop_index("ix_source_document_image_occurrences_page_number", table_name="source_document_image_occurrences")
    op.drop_index("ix_source_document_image_occurrences_image_asset_id", table_name="source_document_image_occurrences")
    op.drop_index("ix_source_document_image_occurrences_source_document_id", table_name="source_document_image_occurrences")
    op.drop_table("source_document_image_occurrences")

    op.drop_index("ix_source_document_image_assets_review_status", table_name="source_document_image_assets")
    op.drop_index("ix_source_document_image_assets_sha256", table_name="source_document_image_assets")
    op.drop_index("ix_source_document_image_assets_tenant_id", table_name="source_document_image_assets")
    op.drop_index("ix_source_document_image_assets_generation_task_id", table_name="source_document_image_assets")
    op.drop_index("ix_source_document_image_assets_source_document_id", table_name="source_document_image_assets")
    op.drop_table("source_document_image_assets")
