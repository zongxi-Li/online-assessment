"""pdf visual parse v2 blocks

Revision ID: 0023
Revises: 0022
Create Date: 2026-07-06 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_visual_blocks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.String(length=40), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("bbox_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("related_block_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("visual_tags_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("raw_model_output_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DETECTED"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["page_id"], ["document_pages.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_visual_blocks_tenant_id", "document_visual_blocks", ["tenant_id"])
    op.create_index("ix_document_visual_blocks_document_id", "document_visual_blocks", ["document_id"])
    op.create_index("ix_document_visual_blocks_page_id", "document_visual_blocks", ["page_id"])
    op.create_index("ix_document_visual_blocks_page_number", "document_visual_blocks", ["page_number"])
    op.create_index("ix_document_visual_blocks_block_type", "document_visual_blocks", ["block_type"])
    op.create_index("ix_document_visual_blocks_status", "document_visual_blocks", ["status"])

    op.create_table(
        "document_knowledge_blocks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("source_block_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("knowledge_type", sa.String(length=50), nullable=False),
        sa.Column("inspection_object", sa.String(length=300), nullable=True),
        sa.Column("inspection_action", sa.String(length=300), nullable=True),
        sa.Column("standard", sa.Text(), nullable=True),
        sa.Column("defect_type", sa.String(length=200), nullable=True),
        sa.Column("acceptance_criteria", sa.Text(), nullable=True),
        sa.Column("risk_level", sa.String(length=30), nullable=True),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("visual_description", sa.Text(), nullable=True),
        sa.Column("bbox_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("related_image_asset_id", sa.String(length=36), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["page_id"], ["document_pages.id"]),
        sa.ForeignKeyConstraint(["related_image_asset_id"], ["document_image_assets.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_knowledge_blocks_tenant_id", "document_knowledge_blocks", ["tenant_id"])
    op.create_index("ix_document_knowledge_blocks_document_id", "document_knowledge_blocks", ["document_id"])
    op.create_index("ix_document_knowledge_blocks_page_id", "document_knowledge_blocks", ["page_id"])
    op.create_index("ix_document_knowledge_blocks_page_number", "document_knowledge_blocks", ["page_number"])
    op.create_index("ix_document_knowledge_blocks_knowledge_type", "document_knowledge_blocks", ["knowledge_type"])
    op.create_index("ix_document_knowledge_blocks_status", "document_knowledge_blocks", ["status"])


def downgrade() -> None:
    op.drop_index("ix_document_knowledge_blocks_status", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_knowledge_type", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_page_number", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_page_id", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_document_id", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_tenant_id", table_name="document_knowledge_blocks")
    op.drop_table("document_knowledge_blocks")

    op.drop_index("ix_document_visual_blocks_status", table_name="document_visual_blocks")
    op.drop_index("ix_document_visual_blocks_block_type", table_name="document_visual_blocks")
    op.drop_index("ix_document_visual_blocks_page_number", table_name="document_visual_blocks")
    op.drop_index("ix_document_visual_blocks_page_id", table_name="document_visual_blocks")
    op.drop_index("ix_document_visual_blocks_document_id", table_name="document_visual_blocks")
    op.drop_index("ix_document_visual_blocks_tenant_id", table_name="document_visual_blocks")
    op.drop_table("document_visual_blocks")
