"""align normalized question detail columns with ORM models

Revision ID: 0005
Revises: 0004
Create Date: 2026-06-19
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "question_accepted_answers",
        sa.Column("blank_index", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("question_accepted_answers", sa.Column("answer_text", sa.Text(), nullable=True))
    op.add_column("question_accepted_answers", sa.Column("normalized_text", sa.Text(), nullable=True))
    op.execute(
        "UPDATE question_accepted_answers "
        "SET answer_text = answer, normalized_text = lower(trim(answer))"
    )
    op.alter_column("question_accepted_answers", "answer_text", nullable=False)
    op.alter_column("question_accepted_answers", "normalized_text", nullable=False)
    op.drop_column("question_accepted_answers", "sort_order")
    op.drop_column("question_accepted_answers", "answer")
    op.drop_column("question_options", "is_correct")


def downgrade() -> None:
    op.add_column("question_options", sa.Column("is_correct", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column(
        "question_accepted_answers",
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("question_accepted_answers", sa.Column("answer", sa.Text(), nullable=True))
    op.execute("UPDATE question_accepted_answers SET answer = answer_text")
    op.alter_column("question_accepted_answers", "answer", nullable=False)
    op.drop_column("question_accepted_answers", "normalized_text")
    op.drop_column("question_accepted_answers", "answer_text")
    op.drop_column("question_accepted_answers", "blank_index")
