"""synchronize canonical permissions for the three business roles

Revision ID: 0007
Revises: 0006
Create Date: 2026-06-20
"""

import json
from typing import Sequence, Union

from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLE_PERMISSIONS = {
    "ADMIN": ("*",),
    "WORKSHOP_MANAGER": (
        "workshop.manage", "content.create", "content.parse", "question.create",
        "question.edit", "question.generate", "question.submit", "paper.create",
        "paper.publish", "exam.create", "exam.publish", "result.read", "result.export",
    ),
    "WORKER": ("exam.participate", "exam.result.read"),
}


def _json(role_code: str) -> str:
    return json.dumps(list(ROLE_PERMISSIONS[role_code])).replace("'", "''")


def upgrade() -> None:
    for role_code in ("ADMIN", "WORKSHOP_MANAGER", "WORKER"):
        permissions = _json(role_code)
        op.execute(f"UPDATE roles SET permissions = '{permissions}' WHERE code = '{role_code}'")
        op.execute(f"UPDATE users SET permissions = '{permissions}' WHERE role_code = '{role_code}'")


def downgrade() -> None:
    pass
