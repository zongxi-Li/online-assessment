"""candidate generation and validation fields

Revision ID: 0019
Revises: 0018
Create Date: 2026-07-01 18:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0019"
down_revision: Union[str, None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "generated_question_candidates",
        sa.Column("knowledge_point_ids", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("source_evidence", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("generation_prompt_version", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("review_prompt_version", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("model_metadata", sa.Text(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "generated_question_candidates",
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("generated_question_candidates", "validated_at")
    op.drop_column("generated_question_candidates", "generated_at")
    op.drop_column("generated_question_candidates", "model_metadata")
    op.drop_column("generated_question_candidates", "review_prompt_version")
    op.drop_column("generated_question_candidates", "generation_prompt_version")
    op.drop_column("generated_question_candidates", "source_evidence")
    op.drop_column("generated_question_candidates", "knowledge_point_ids")
