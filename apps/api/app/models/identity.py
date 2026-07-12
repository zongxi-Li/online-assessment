"""Identity 模块 - 租户、组织、用户、班级、角色"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class Tenant(TimestampMixin, AuditMixin, Base):
    """租户 - 机构或客户"""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    config: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    max_users: Mapped[int] = mapped_column(Integer, default=1000)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Organization(TimestampMixin, TenantMixin, AuditMixin, Base):
    """组织 - 树形结构（校区/部门/学院）"""

    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    parent_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("organizations.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    path: Mapped[str] = mapped_column(String(500), default="", nullable=False)  # 层级路径
    org_type: Mapped[str] = mapped_column(String(50), default="department")  # school/campus/department
    status: Mapped[str] = mapped_column(String(20), default="active")

    children: Mapped[list["Organization"]] = relationship(
        "Organization", backref="parent", remote_side="Organization.id", foreign_keys="Organization.parent_id"
    )


class Class(TimestampMixin, TenantMixin, AuditMixin, Base):
    """班级 / 培训组"""

    __tablename__ = "classes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    course_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    teacher_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    student_count: Mapped[int] = mapped_column(Integer, default=0)


class ClassMember(TimestampMixin, Base):
    """班级成员关联"""

    __tablename__ = "class_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    class_id: Mapped[str] = mapped_column(String(36), ForeignKey("classes.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(50), default="student")  # student/teacher/assistant


class Role(TimestampMixin, TenantMixin, Base):
    """角色"""

    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    permissions: Mapped[str] = mapped_column(Text, default="[]")  # JSON array
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)


class User(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """用户 - 统一账号主体"""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    username: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    hashed_password: Mapped[str | None] = mapped_column(String(500), nullable=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    avatar: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")  # PENDING_ACTIVATION/ACTIVE/DISABLED/LOCKED
    user_type: Mapped[str] = mapped_column(String(50), default="worker")

    # 微信
    wechat_openid: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    wechat_unionid: Mapped[str | None] = mapped_column(String(100), nullable=True)
    wechat_nickname: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # 组织
    organization_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("organizations.id"), nullable=True)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("teams.id"), index=True, nullable=True)
    position_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("positions.id"), index=True, nullable=True)
    employee_no: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # 角色
    role_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("roles.id"), nullable=True)
    role_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    permissions: Mapped[str] = mapped_column(Text, default="[]")  # JSON array of permission strings
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # 学习相关
    total_exams: Mapped[int] = mapped_column(Integer, default=0)
    total_practice: Mapped[int] = mapped_column(Integer, default=0)

    @property
    def permission_list(self) -> list[str]:
        import json

        try:
            return json.loads(self.permissions or "[]")
        except Exception:
            return []
