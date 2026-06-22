"""Identity Schema - 认证、用户、组织"""

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    username: str
    password: str


class WechatLoginRequest(BaseModel):
    code: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    current_password: str = Field(alias="currentPassword", min_length=1, max_length=128)
    new_password: str = Field(alias="newPassword", min_length=12, max_length=128)
    confirm_password: str = Field(alias="confirmPassword", min_length=12, max_length=128)

    @model_validator(mode="after")
    def validate_new_password(self):
        if self.new_password != self.confirm_password:
            raise ValueError("两次输入的新密码不一致")
        if not all(
            (
                any(ch.islower() for ch in self.new_password),
                any(ch.isupper() for ch in self.new_password),
                any(ch.isdigit() for ch in self.new_password),
                any(not ch.isalnum() for ch in self.new_password),
            )
        ):
            raise ValueError("新密码必须包含大小写字母、数字和特殊字符")
        return self


class UserCreate(BaseModel):
    username: str
    password: str
    display_name: str
    email: str | None = None
    phone: str | None = None
    user_type: str = "worker"
    role_code: str | None = None
    organization_id: str | None = None


class UserUpdate(BaseModel):
    display_name: str | None = None
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None
    status: str | None = None


def _parse_json_list(v: Any) -> list[str]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            parsed = json.loads(v)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []
    return []


class UserOut(BaseModel):
    id: str
    username: str | None
    display_name: str
    email: str | None
    phone: str | None
    avatar: str | None
    status: str
    user_type: str
    role_code: str | None
    is_super_admin: bool
    tenant_id: str
    organization_id: str | None
    workshop_id: str | None = None
    team_id: str | None = None
    position_id: str | None = None
    employee_no: str | None = None
    permissions: list[str] = Field(default_factory=list)
    must_change_password: bool = False
    last_login_at: datetime | None = None
    created_at: datetime | None = None

    @field_validator("permissions", mode="before")
    @classmethod
    def parse_permissions(cls, v):
        return _parse_json_list(v)

    model_config = {"from_attributes": True}


class TenantOut(BaseModel):
    id: str
    name: str
    code: str
    status: str
    model_config = {"from_attributes": True}


class OrganizationOut(BaseModel):
    id: str
    parent_id: str | None
    name: str
    code: str
    path: str
    org_type: str
    status: str
    model_config = {"from_attributes": True}


class ClassOut(BaseModel):
    id: str
    organization_id: str
    name: str
    code: str
    course_name: str | None
    teacher_id: str | None
    status: str
    student_count: int
    model_config = {"from_attributes": True}


class RoleOut(BaseModel):
    id: str
    name: str
    code: str
    description: str | None
    permissions: list[str] = Field(default_factory=list)
    is_system: bool

    @field_validator("permissions", mode="before")
    @classmethod
    def parse_permissions(cls, v):
        return _parse_json_list(v)

    model_config = {"from_attributes": True}
