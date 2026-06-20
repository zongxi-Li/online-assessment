"""Closed invitation registration and workshop authorization models."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class WorkerProfile(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "worker_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "employee_no", name="uq_worker_profiles_tenant_employee_no"),
        UniqueConstraint("tenant_id", "phone", name="uq_worker_profiles_tenant_phone"),
        UniqueConstraint("user_id", name="uq_worker_profiles_user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    employee_no: Mapped[str] = mapped_column(String(100), nullable=False)
    real_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    workshop_id: Mapped[str] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=False)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("teams.id"), index=True)
    position_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("positions.id"), index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    employment_status: Mapped[str] = mapped_column(String(30), default="ACTIVE", nullable=False)
    activation_status: Mapped[str] = mapped_column(String(30), default="PENDING_ACTIVATION", nullable=False)


class WorkshopAdminScope(TimestampMixin, TenantMixin, AuditMixin, Base):
    __tablename__ = "workshop_admin_scopes"
    __table_args__ = (
        UniqueConstraint("user_id", "workshop_id", name="uq_workshop_admin_scopes_user_workshop"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    workshop_id: Mapped[str] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=False)


class Invitation(TimestampMixin, TenantMixin, Base):
    __tablename__ = "invitations"
    __table_args__ = (UniqueConstraint("code_hash", name="uq_invitations_code_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    target_role: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    target_phone: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    worker_profile_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("worker_profiles.id"), index=True)
    inviter_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="UNUSED", index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_ip: Mapped[str | None] = mapped_column(String(50))


class InvitationWorkshopScope(TimestampMixin, TenantMixin, Base):
    __tablename__ = "invitation_workshop_scopes"
    __table_args__ = (
        UniqueConstraint("invitation_id", "workshop_id", name="uq_invitation_workshop_scopes_invitation_workshop"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    invitation_id: Mapped[str] = mapped_column(String(36), ForeignKey("invitations.id"), index=True, nullable=False)
    workshop_id: Mapped[str] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=False)
