"""document parsing and atomic knowledge points

Revision ID: 0018
Revises: 0017
Create Date: 2026-07-01 14:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0018"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "source_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "generation_task_id",
            sa.String(length=36),
            sa.ForeignKey("question_generation_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=500), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="UPLOADED"),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("generation_task_id", "checksum", name="uq_source_documents_task_checksum"),
    )
    op.create_index("ix_source_documents_tenant_id", "source_documents", ["tenant_id"], unique=False)
    op.create_index("ix_source_documents_generation_task_id", "source_documents", ["generation_task_id"], unique=False)
    op.create_index("ix_source_documents_checksum", "source_documents", ["checksum"], unique=False)
    op.create_index("ix_source_documents_status", "source_documents", ["status"], unique=False)
    op.create_index("ix_source_documents_deleted_at", "source_documents", ["deleted_at"], unique=False)

    op.create_table(
        "document_pages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("source_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("width", sa.Float(), nullable=True),
        sa.Column("height", sa.Float(), nullable=True),
        sa.Column("rendered_image_key", sa.String(length=500), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("normalized_text", sa.Text(), nullable=True),
        sa.Column("parse_status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("parse_channel", sa.String(length=30), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("document_id", "page_number", name="uq_document_pages_document_page"),
    )
    op.create_index("ix_document_pages_tenant_id", "document_pages", ["tenant_id"], unique=False)
    op.create_index("ix_document_pages_document_id", "document_pages", ["document_id"], unique=False)

    op.create_table(
        "document_regions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("source_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "page_id",
            sa.String(length=36),
            sa.ForeignKey("document_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("region_type", sa.String(length=30), nullable=False),
        sa.Column("x", sa.Float(), nullable=False, server_default="0"),
        sa.Column("y", sa.Float(), nullable=False, server_default="0"),
        sa.Column("width", sa.Float(), nullable=False, server_default="1"),
        sa.Column("height", sa.Float(), nullable=False, server_default="1"),
        sa.Column("coordinate_system", sa.String(length=40), nullable=False, server_default="NORMALIZED"),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("image_key", sa.String(length=500), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_document_regions_tenant_id", "document_regions", ["tenant_id"], unique=False)
    op.create_index("ix_document_regions_document_id", "document_regions", ["document_id"], unique=False)
    op.create_index("ix_document_regions_page_id", "document_regions", ["page_id"], unique=False)

    op.create_table(
        "document_knowledge_points",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "generation_task_id",
            sa.String(length=36),
            sa.ForeignKey("question_generation_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("source_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page_id", sa.String(length=36), sa.ForeignKey("document_pages.id"), nullable=True),
        sa.Column("region_id", sa.String(length=36), sa.ForeignKey("document_regions.id"), nullable=True),
        sa.Column("category", sa.String(length=200), nullable=True),
        sa.Column("inspection_object", sa.String(length=200), nullable=True),
        sa.Column("inspection_action", sa.String(length=200), nullable=True),
        sa.Column("standard", sa.String(length=500), nullable=True),
        sa.Column("knowledge_text", sa.Text(), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("source_locator", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="AUTO_EXTRACTED"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_document_knowledge_points_tenant_id", "document_knowledge_points", ["tenant_id"], unique=False)
    op.create_index(
        "ix_document_knowledge_points_generation_task_id",
        "document_knowledge_points",
        ["generation_task_id"],
        unique=False,
    )
    op.create_index("ix_document_knowledge_points_document_id", "document_knowledge_points", ["document_id"], unique=False)
    op.create_index("ix_document_knowledge_points_page_id", "document_knowledge_points", ["page_id"], unique=False)
    op.create_index("ix_document_knowledge_points_region_id", "document_knowledge_points", ["region_id"], unique=False)
    op.create_index("ix_document_knowledge_points_status", "document_knowledge_points", ["status"], unique=False)
    op.create_index("ix_document_knowledge_points_deleted_at", "document_knowledge_points", ["deleted_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_document_knowledge_points_deleted_at", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_status", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_region_id", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_page_id", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_document_id", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_generation_task_id", table_name="document_knowledge_points")
    op.drop_index("ix_document_knowledge_points_tenant_id", table_name="document_knowledge_points")
    op.drop_table("document_knowledge_points")

    op.drop_index("ix_document_regions_page_id", table_name="document_regions")
    op.drop_index("ix_document_regions_document_id", table_name="document_regions")
    op.drop_index("ix_document_regions_tenant_id", table_name="document_regions")
    op.drop_table("document_regions")

    op.drop_index("ix_document_pages_document_id", table_name="document_pages")
    op.drop_index("ix_document_pages_tenant_id", table_name="document_pages")
    op.drop_table("document_pages")

    op.drop_index("ix_source_documents_deleted_at", table_name="source_documents")
    op.drop_index("ix_source_documents_status", table_name="source_documents")
    op.drop_index("ix_source_documents_checksum", table_name="source_documents")
    op.drop_index("ix_source_documents_generation_task_id", table_name="source_documents")
    op.drop_index("ix_source_documents_tenant_id", table_name="source_documents")
    op.drop_table("source_documents")
