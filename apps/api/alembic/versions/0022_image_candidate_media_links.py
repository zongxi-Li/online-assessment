"""image candidate media links

Revision ID: 0022
Revises: 0021
Create Date: 2026-07-05 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_image_assets", sa.Column("visual_summary", sa.Text(), nullable=True))
    op.add_column("document_image_assets", sa.Column("quality_score", sa.Float(), nullable=True))
    op.add_column("document_image_assets", sa.Column("ocr_text", sa.Text(), nullable=True))

    op.create_table(
        "document_image_regions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("image_asset_id", sa.String(length=36), nullable=False),
        sa.Column("region_type", sa.String(length=40), nullable=False, server_default="UNKNOWN"),
        sa.Column("bbox_x", sa.Float(), nullable=False),
        sa.Column("bbox_y", sa.Float(), nullable=False),
        sa.Column("bbox_width", sa.Float(), nullable=False),
        sa.Column("bbox_height", sa.Float(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("region_summary", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["image_asset_id"], ["document_image_assets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_image_regions_tenant_id", "document_image_regions", ["tenant_id"])
    op.create_index("ix_document_image_regions_image_asset_id", "document_image_regions", ["image_asset_id"])

    op.create_table(
        "question_candidate_media_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("question_candidate_id", sa.String(length=36), nullable=False),
        sa.Column("image_asset_id", sa.String(length=36), nullable=False),
        sa.Column("image_region_id", sa.String(length=36), nullable=True),
        sa.Column("relation_type", sa.String(length=40), nullable=False, server_default="MAIN_IMAGE"),
        sa.Column("visual_evidence", sa.Text(), nullable=False),
        sa.Column("standard_evidence", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["image_asset_id"], ["document_image_assets.id"]),
        sa.ForeignKeyConstraint(["image_region_id"], ["document_image_regions.id"]),
        sa.ForeignKeyConstraint(["question_candidate_id"], ["generated_question_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_question_candidate_media_links_tenant_id", "question_candidate_media_links", ["tenant_id"])
    op.create_index(
        "ix_question_candidate_media_links_question_candidate_id",
        "question_candidate_media_links",
        ["question_candidate_id"],
    )
    op.create_index("ix_question_candidate_media_links_image_asset_id", "question_candidate_media_links", ["image_asset_id"])


def downgrade() -> None:
    op.drop_index("ix_question_candidate_media_links_image_asset_id", table_name="question_candidate_media_links")
    op.drop_index("ix_question_candidate_media_links_question_candidate_id", table_name="question_candidate_media_links")
    op.drop_index("ix_question_candidate_media_links_tenant_id", table_name="question_candidate_media_links")
    op.drop_table("question_candidate_media_links")

    op.drop_index("ix_document_image_regions_image_asset_id", table_name="document_image_regions")
    op.drop_index("ix_document_image_regions_tenant_id", table_name="document_image_regions")
    op.drop_table("document_image_regions")

    op.drop_column("document_image_assets", "ocr_text")
    op.drop_column("document_image_assets", "quality_score")
    op.drop_column("document_image_assets", "visual_summary")
