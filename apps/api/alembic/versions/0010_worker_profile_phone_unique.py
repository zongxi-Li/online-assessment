"""enforce worker profile phone uniqueness

Revision ID: 0010
Revises: 0009
Create Date: 2026-06-20
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE worker_profiles SET phone='LEGACY-' || substr(replace(id, '-', ''), 1, 13) "
        "WHERE phone LIKE 'LEGACY-%'"
    )
    op.create_unique_constraint(
        "uq_worker_profiles_tenant_phone", "worker_profiles", ["tenant_id", "phone"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_worker_profiles_tenant_phone", "worker_profiles", type_="unique")
