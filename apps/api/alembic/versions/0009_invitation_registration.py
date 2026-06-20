"""add closed invitation registration domain

Revision ID: 0009
Revises: 0008
Create Date: 2026-06-20
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint("uq_users_phone", "users", ["phone"])
    op.add_column("audit_logs", sa.Column("result", sa.String(20)))
    op.add_column("audit_logs", sa.Column("detail", sa.Text()))

    op.execute("UPDATE users SET role_code='SYSTEM_ADMIN', user_type='system_admin', is_super_admin=false WHERE role_code='ADMIN'")
    op.execute("UPDATE users SET role_code='WORKSHOP_ADMIN', user_type='workshop_admin' WHERE role_code='WORKSHOP_MANAGER'")
    op.execute("UPDATE users SET status=upper(status) WHERE status IN ('active','disabled','locked')")
    op.alter_column("users", "status", server_default="ACTIVE")
    op.execute("UPDATE roles SET code='SYSTEM_ADMIN', name='系统管理员', is_super_admin=false WHERE code='ADMIN'")
    op.execute("UPDATE roles SET code='WORKSHOP_ADMIN', name='车间管理员' WHERE code='WORKSHOP_MANAGER'")
    op.execute("UPDATE roles SET name='工人' WHERE code='WORKER'")
    op.execute("UPDATE users SET role_id=NULL WHERE role_id IN (SELECT id FROM roles WHERE code NOT IN ('SYSTEM_ADMIN','WORKSHOP_ADMIN','WORKER'))")
    op.execute("DELETE FROM roles WHERE code NOT IN ('SYSTEM_ADMIN','WORKSHOP_ADMIN','WORKER')")

    op.create_table(
        "worker_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("employee_no", sa.String(100), nullable=False),
        sa.Column("real_name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id"), nullable=False),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("teams.id")),
        sa.Column("position_id", sa.String(36), sa.ForeignKey("positions.id")),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("employment_status", sa.String(30), server_default="ACTIVE", nullable=False),
        sa.Column("activation_status", sa.String(30), server_default="PENDING_ACTIVATION", nullable=False),
        sa.Column("created_by", sa.String(36)), sa.Column("updated_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "employee_no", name="uq_worker_profiles_tenant_employee_no"),
        sa.UniqueConstraint("user_id", name="uq_worker_profiles_user_id"),
    )
    for column in ("tenant_id", "workshop_id", "team_id", "position_id", "user_id", "deleted_at"):
        op.create_index(f"ix_worker_profiles_{column}", "worker_profiles", [column])

    op.create_table(
        "workshop_admin_scopes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id"), nullable=False),
        sa.Column("created_by", sa.String(36)), sa.Column("updated_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "workshop_id", name="uq_workshop_admin_scopes_user_workshop"),
    )
    for column in ("tenant_id", "user_id", "workshop_id"):
        op.create_index(f"ix_workshop_admin_scopes_{column}", "workshop_admin_scopes", [column])

    op.create_table(
        "invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("target_role", sa.String(30), nullable=False),
        sa.Column("target_phone", sa.String(20), nullable=False),
        sa.Column("worker_profile_id", sa.String(36), sa.ForeignKey("worker_profiles.id")),
        sa.Column("inviter_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="UNUSED", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)), sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("request_ip", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code_hash", name="uq_invitations_code_hash"),
    )
    for column in ("tenant_id", "target_role", "target_phone", "worker_profile_id", "inviter_user_id", "status"):
        op.create_index(f"ix_invitations_{column}", "invitations", [column])

    op.create_table(
        "invitation_workshop_scopes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("invitation_id", sa.String(36), sa.ForeignKey("invitations.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("invitation_id", "workshop_id", name="uq_invitation_workshop_scopes_invitation_workshop"),
    )
    for column in ("tenant_id", "invitation_id", "workshop_id"):
        op.create_index(f"ix_invitation_workshop_scopes_{column}", "invitation_workshop_scopes", [column])

    op.execute(
        "INSERT INTO worker_profiles (id,tenant_id,employee_no,real_name,phone,workshop_id,team_id,position_id,user_id,employment_status,activation_status,created_by) "
        "SELECT id,tenant_id,COALESCE(NULLIF(employee_no,''),'LEGACY-'||substr(id,1,8)),display_name,COALESCE(NULLIF(phone,''),'LEGACY-'||substr(id,1,8)),workshop_id,team_id,position_id,id,'ACTIVE','ACTIVE',created_by "
        "FROM users WHERE role_code='WORKER' AND workshop_id IS NOT NULL"
    )
    op.execute(
        "INSERT INTO workshop_admin_scopes (id,tenant_id,user_id,workshop_id,created_by) "
        "SELECT md5(id||workshop_id),tenant_id,id,workshop_id,created_by FROM users "
        "WHERE role_code='WORKSHOP_ADMIN' AND workshop_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_table("invitation_workshop_scopes")
    op.drop_table("invitations")
    op.drop_table("workshop_admin_scopes")
    op.drop_table("worker_profiles")
    op.drop_column("audit_logs", "detail")
    op.drop_column("audit_logs", "result")
    op.drop_constraint("uq_users_phone", "users", type_="unique")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "must_change_password")
