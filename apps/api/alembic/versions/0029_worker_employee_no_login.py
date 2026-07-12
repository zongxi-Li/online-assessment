"""make worker employee number the pending account login

Revision ID: 0029
Revises: 0028
Create Date: 2026-07-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()

    invalid = connection.execute(sa.text("""
        SELECT employee_no
        FROM worker_profiles
        WHERE employee_no IS NULL OR btrim(employee_no) = '' OR upper(btrim(employee_no)) LIKE 'LEGACY-%'
        LIMIT 1
    """)).first()
    if invalid:
        raise RuntimeError("0029 blocked: empty or unresolved LEGACY-* worker employee number exists")

    duplicate = connection.execute(sa.text("""
        SELECT upper(btrim(employee_no)) AS normalized_employee_no
        FROM worker_profiles
        GROUP BY upper(btrim(employee_no))
        HAVING count(*) > 1
        LIMIT 1
    """)).first()
    if duplicate:
        raise RuntimeError(
            f"0029 blocked: normalized worker employee number is duplicated: {duplicate.normalized_employee_no}"
        )

    ambiguous = connection.execute(sa.text("""
        SELECT wp.id
        FROM worker_profiles wp
        JOIN users u ON u.id = wp.user_id
        WHERE upper(coalesce(u.role_code, u.user_type, '')) NOT IN ('WORKER')
           OR u.tenant_id <> wp.tenant_id
        LIMIT 1
    """)).first()
    if ambiguous:
        raise RuntimeError(f"0029 blocked: worker profile has an ambiguous user binding: {ambiguous.id}")

    orphan_worker = connection.execute(sa.text("""
        SELECT u.id
        FROM users u
        WHERE upper(coalesce(u.role_code, u.user_type, '')) = 'WORKER'
          AND u.deleted_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM worker_profiles wp WHERE wp.user_id = u.id)
        LIMIT 1
    """)).first()
    if orphan_worker:
        raise RuntimeError(f"0029 blocked: WORKER user has no worker profile: {orphan_worker.id}")

    occupied = connection.execute(sa.text("""
        SELECT wp.employee_no, u.id
        FROM worker_profiles wp
        JOIN users u ON upper(btrim(u.username)) = upper(btrim(wp.employee_no))
        WHERE u.id IS DISTINCT FROM wp.user_id
        LIMIT 1
    """)).first()
    if occupied:
        raise RuntimeError(
            f"0029 blocked: employee number {occupied.employee_no} is occupied by another user {occupied.id}"
        )

    connection.execute(sa.text("UPDATE worker_profiles SET employee_no = upper(btrim(employee_no))"))
    connection.execute(sa.text("""
        UPDATE users u
        SET username = wp.employee_no,
            employee_no = wp.employee_no,
            display_name = wp.real_name,
            phone = wp.phone,
            workshop_id = wp.workshop_id,
            team_id = wp.team_id,
            position_id = wp.position_id,
            role_code = 'WORKER',
            user_type = 'worker',
            status = CASE WHEN wp.activation_status = 'ACTIVE' THEN 'ACTIVE' ELSE 'PENDING_ACTIVATION' END,
            hashed_password = CASE WHEN wp.activation_status = 'ACTIVE' THEN u.hashed_password ELSE NULL END
        FROM worker_profiles wp
        WHERE wp.user_id = u.id
    """))
    connection.execute(sa.text("""
        INSERT INTO users (
            id, tenant_id, username, phone, hashed_password, display_name, status, user_type,
            workshop_id, team_id, position_id, employee_no, role_code, permissions,
            is_super_admin, must_change_password, total_exams, total_practice,
            created_by, updated_by, created_at, updated_at
        )
        SELECT
            substr(md5('worker-account:' || wp.id), 1, 8) || '-' ||
            substr(md5('worker-account:' || wp.id), 9, 4) || '-' ||
            substr(md5('worker-account:' || wp.id), 13, 4) || '-' ||
            substr(md5('worker-account:' || wp.id), 17, 4) || '-' ||
            substr(md5('worker-account:' || wp.id), 21, 12),
            wp.tenant_id, wp.employee_no, wp.phone, NULL, wp.real_name, 'PENDING_ACTIVATION', 'worker',
            wp.workshop_id, wp.team_id, wp.position_id, wp.employee_no, 'WORKER',
            '["exam.participate", "exam.result.read"]', false, false, 0, 0,
            wp.created_by, wp.updated_by, wp.created_at, wp.updated_at
        FROM worker_profiles wp
        WHERE wp.user_id IS NULL
    """))
    connection.execute(sa.text("""
        UPDATE worker_profiles wp
        SET user_id = u.id, activation_status = 'PENDING_ACTIVATION'
        FROM users u
        WHERE wp.user_id IS NULL AND u.username = wp.employee_no AND u.role_code = 'WORKER'
    """))

    op.drop_constraint("uq_worker_profiles_tenant_employee_no", "worker_profiles", type_="unique")
    op.create_unique_constraint("uq_worker_profiles_employee_no", "worker_profiles", ["employee_no"])


def downgrade() -> None:
    op.drop_constraint("uq_worker_profiles_employee_no", "worker_profiles", type_="unique")
    op.create_unique_constraint(
        "uq_worker_profiles_tenant_employee_no", "worker_profiles", ["tenant_id", "employee_no"]
    )
    # Username normalization and generated pending users cannot be safely inferred back to their prior values.
    # Downgrade therefore restores only the prior constraint shape and intentionally preserves migrated identities.
