"""add document image extraction tables

Revision ID: 0015
Revises: 0014
Create Date: 2026-06-24 14:20:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_page_extractions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("route", sa.String(length=40), nullable=False, server_default="CHANNEL_A"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("embedded_image_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("accepted_image_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name="fk_document_page_extractions_document_id_documents"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_document_page_extractions_tenant_id_tenants"),
        sa.PrimaryKeyConstraint("id", name="pk_document_page_extractions"),
        sa.UniqueConstraint("document_id", "page_number", name="uq_document_page_extractions_document_page"),
    )
    op.create_index(
        "ix_document_page_extractions_document_id", "document_page_extractions", ["document_id"], unique=False
    )
    op.create_index("ix_document_page_extractions_tenant_id", "document_page_extractions", ["tenant_id"], unique=False)

    op.create_table(
        "document_image_assets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("image_index", sa.Integer(), nullable=False),
        sa.Column("extraction_method", sa.String(length=40), nullable=False, server_default="EMBEDDED"),
        sa.Column("section_title", sa.String(length=500), nullable=True),
        sa.Column("nearby_text", sa.Text(), nullable=True),
        sa.Column("bbox_pdf", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("raw_object_key", sa.String(length=500), nullable=False),
        sa.Column("context_object_key", sa.String(length=500), nullable=False),
        sa.Column("thumbnail_object_key", sa.String(length=500), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("perceptual_hash", sa.String(length=32), nullable=True),
        sa.Column("detection_confidence", sa.Float(), nullable=False, server_default="1"),
        sa.Column("review_status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duplicate_of_id", sa.String(length=36), nullable=True),
        sa.Column("dedupe_reason", sa.Text(), nullable=True),
        sa.Column("model_metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name="fk_document_image_assets_document_id_documents"),
        sa.ForeignKeyConstraint(
            ["duplicate_of_id"], ["document_image_assets.id"], name="fk_document_image_assets_duplicate_of_id_document_image_assets"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_document_image_assets_reviewed_by_users"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_document_image_assets_tenant_id_tenants"),
        sa.PrimaryKeyConstraint("id", name="pk_document_image_assets"),
        sa.UniqueConstraint(
            "document_id",
            "page_number",
            "image_index",
            "extraction_method",
            name="uq_document_image_assets_document_page_index_method",
        ),
    )
    op.create_index("ix_document_image_assets_deleted_at", "document_image_assets", ["deleted_at"], unique=False)
    op.create_index("ix_document_image_assets_document_id", "document_image_assets", ["document_id"], unique=False)
    op.create_index("ix_document_image_assets_page_number", "document_image_assets", ["page_number"], unique=False)
    op.create_index("ix_document_image_assets_perceptual_hash", "document_image_assets", ["perceptual_hash"], unique=False)
    op.create_index("ix_document_image_assets_review_status", "document_image_assets", ["review_status"], unique=False)
    op.create_index("ix_document_image_assets_sha256", "document_image_assets", ["sha256"], unique=False)
    op.create_index("ix_document_image_assets_tenant_id", "document_image_assets", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_document_image_assets_tenant_id", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_sha256", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_review_status", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_perceptual_hash", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_page_number", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_document_id", table_name="document_image_assets")
    op.drop_index("ix_document_image_assets_deleted_at", table_name="document_image_assets")
    op.drop_table("document_image_assets")
    op.drop_index("ix_document_page_extractions_tenant_id", table_name="document_page_extractions")
    op.drop_index("ix_document_page_extractions_document_id", table_name="document_page_extractions")
    op.drop_table("document_page_extractions")
