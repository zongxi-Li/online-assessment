"""remove obsolete teacher and student accounts and roles

Revision ID: 0008
Revises: 0007
Create Date: 2026-06-20
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM learning_reports WHERE user_id IN ("
        "SELECT id FROM users WHERE lower(username) IN ('teacher', 'student'))"
    )
    op.execute(
        "DELETE FROM class_members WHERE class_id IN ("
        "SELECT id FROM classes WHERE teacher_id IN ("
        "SELECT id FROM users WHERE lower(username) IN ('teacher', 'student')))"
    )
    op.execute(
        "DELETE FROM classes WHERE teacher_id IN ("
        "SELECT id FROM users WHERE lower(username) IN ('teacher', 'student'))"
    )
    op.execute("DELETE FROM users WHERE lower(username) IN ('teacher', 'student')")
    op.execute("DELETE FROM roles WHERE lower(code) IN ('teacher', 'student')")


def downgrade() -> None:
    pass
