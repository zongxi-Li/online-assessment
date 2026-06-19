"""normalize legacy account roles to the workshop business roles

Revision ID: 0004
Revises: 0003
Create Date: 2026-06-19
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE users SET role_code = 'ADMIN', user_type = 'admin' WHERE lower(role_code) IN ('admin', 'super_admin')")
    op.execute(
        "UPDATE users SET role_code = 'WORKSHOP_MANAGER', user_type = 'workshop_manager' "
        "WHERE lower(role_code) IN ('teacher', 'workshop_manager')"
    )
    op.execute(
        "UPDATE users SET role_code = 'WORKER', user_type = 'worker' "
        "WHERE lower(role_code) IN ('student', 'worker')"
    )


def downgrade() -> None:
    op.execute("UPDATE users SET role_code = 'admin', user_type = 'admin' WHERE role_code = 'ADMIN'")
    op.execute(
        "UPDATE users SET role_code = 'teacher', user_type = 'teacher' WHERE role_code = 'WORKSHOP_MANAGER'"
    )
    op.execute("UPDATE users SET role_code = 'student', user_type = 'student' WHERE role_code = 'WORKER'")
