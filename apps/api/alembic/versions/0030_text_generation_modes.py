"""text generation mode and selection count fields

Revision ID: 0030
Revises: 0029
Create Date: 2026-07-13 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0030"
down_revision: Union[str, None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("generated_question_candidates", sa.Column("generation_mode", sa.String(length=50), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("required_selection_count", sa.Integer(), nullable=True))
    op.add_column("questions", sa.Column("required_selection_count", sa.Integer(), nullable=True))
    op.add_column("question_versions", sa.Column("required_selection_count", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("question_versions", "required_selection_count")
    op.drop_column("questions", "required_selection_count")
    op.drop_column("generated_question_candidates", "required_selection_count")
    op.drop_column("generated_question_candidates", "generation_mode")
