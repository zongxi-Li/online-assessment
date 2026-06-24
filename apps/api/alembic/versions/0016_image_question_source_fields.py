"""add image question source fields

Revision ID: 0016
Revises: 0015
Create Date: 2026-06-24 16:10:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("questions", sa.Column("source_image_asset_id", sa.String(length=36), nullable=True))
    op.add_column("questions", sa.Column("source_image_object_key", sa.String(length=500), nullable=True))
    op.add_column("questions", sa.Column("source_context_image_object_key", sa.String(length=500), nullable=True))
    op.add_column("questions", sa.Column("source_section_title", sa.String(length=500), nullable=True))
    op.add_column("questions", sa.Column("generation_provider", sa.String(length=100), nullable=True))
    op.add_column("questions", sa.Column("generation_model", sa.String(length=100), nullable=True))
    op.add_column("questions", sa.Column("generation_prompt_version", sa.String(length=50), nullable=True))
    op.add_column("questions", sa.Column("generation_time", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_questions_source_image_asset",
        "questions",
        "document_image_assets",
        ["source_image_asset_id"],
        ["id"],
    )
    op.create_index("ix_questions_source_image_asset_id", "questions", ["source_image_asset_id"], unique=False)

    op.add_column("question_versions", sa.Column("source_image_asset_id", sa.String(length=36), nullable=True))
    op.add_column("question_versions", sa.Column("source_image_object_key", sa.String(length=500), nullable=True))
    op.add_column("question_versions", sa.Column("source_context_image_object_key", sa.String(length=500), nullable=True))
    op.add_column("question_versions", sa.Column("source_section_title", sa.String(length=500), nullable=True))
    op.create_foreign_key(
        "fk_question_versions_source_image_asset",
        "question_versions",
        "document_image_assets",
        ["source_image_asset_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_question_versions_source_image_asset", "question_versions", type_="foreignkey")
    op.drop_column("question_versions", "source_section_title")
    op.drop_column("question_versions", "source_context_image_object_key")
    op.drop_column("question_versions", "source_image_object_key")
    op.drop_column("question_versions", "source_image_asset_id")

    op.drop_index("ix_questions_source_image_asset_id", table_name="questions")
    op.drop_constraint("fk_questions_source_image_asset", "questions", type_="foreignkey")
    op.drop_column("questions", "generation_time")
    op.drop_column("questions", "generation_prompt_version")
    op.drop_column("questions", "generation_model")
    op.drop_column("questions", "generation_provider")
    op.drop_column("questions", "source_section_title")
    op.drop_column("questions", "source_context_image_object_key")
    op.drop_column("questions", "source_image_object_key")
    op.drop_column("questions", "source_image_asset_id")
