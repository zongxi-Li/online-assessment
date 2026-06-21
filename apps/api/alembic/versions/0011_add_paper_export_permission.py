"""add paper export permission

Revision ID: 0011
Revises: 0010
Create Date: 2026-06-21
"""

import json
from typing import Sequence, Union

from alembic import op

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


WORKSHOP_ADMIN_PERMISSIONS = (
    "workshop.manage", "content.create", "content.parse", "question.create", "question.edit",
    "question.generate", "question.submit", "paper.create", "paper.publish", "paper.export",
    "exam.create", "exam.publish", "result.read", "result.export",
)


def _permissions_json() -> str:
    return json.dumps(list(WORKSHOP_ADMIN_PERMISSIONS)).replace("'", "''")


def upgrade() -> None:
    permissions = _permissions_json()
    op.execute(f"UPDATE roles SET permissions = '{permissions}' WHERE code IN ('WORKSHOP_ADMIN', 'WORKSHOP_MANAGER')")
    op.execute(f"UPDATE users SET permissions = '{permissions}' WHERE role_code IN ('WORKSHOP_ADMIN', 'WORKSHOP_MANAGER')")


def downgrade() -> None:
    pass
