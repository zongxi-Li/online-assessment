"""normalize question workflow status values

Revision ID: 0006
Revises: 0005
Create Date: 2026-06-20
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE questions SET status = lower(status) "
        "WHERE status IN ('DRAFT', 'PENDING_REVIEW', 'PUBLISHED', 'DISABLED', 'ARCHIVED')"
    )


def downgrade() -> None:
    pass
