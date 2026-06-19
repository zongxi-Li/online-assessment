"""backfill exam tenant ownership and harden idempotency constraints

Revision ID: 0003
Revises: 0002
Create Date: 2026-06-19
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE exam_answers AS answer
        SET tenant_id = attempt.tenant_id
        FROM exam_attempts AS attempt
        WHERE answer.attempt_id = attempt.id AND answer.tenant_id IS NULL
        """
    )
    op.execute(
        """
        UPDATE exam_events AS event
        SET tenant_id = attempt.tenant_id
        FROM exam_attempts AS attempt
        WHERE event.attempt_id = attempt.id AND event.tenant_id IS NULL
        """
    )
    op.alter_column("exam_answers", "tenant_id", existing_type=sa.String(36), nullable=False)
    op.alter_column("exam_events", "tenant_id", existing_type=sa.String(36), nullable=False)
    op.create_unique_constraint(
        "uq_exam_answers_snapshot_question", "exam_answers", ["attempt_id", "paper_question_id"]
    )
    op.create_unique_constraint("uq_exam_targets_scope", "exam_targets", ["exam_id", "target_type", "target_id"])


def downgrade() -> None:
    op.drop_constraint("uq_exam_targets_scope", "exam_targets", type_="unique")
    op.drop_constraint("uq_exam_answers_snapshot_question", "exam_answers", type_="unique")
    op.alter_column("exam_events", "tenant_id", existing_type=sa.String(36), nullable=True)
    op.alter_column("exam_answers", "tenant_id", existing_type=sa.String(36), nullable=True)
