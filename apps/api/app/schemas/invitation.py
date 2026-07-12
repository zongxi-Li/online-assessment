"""Invitation registration, worker profile and admin management contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PHONE_PATTERN = r"^1[3-9]\d{9}$"
ACCOUNT_PATTERN = r"^[A-Za-z0-9_.-]+$"


def normalize_employee_no(value: str) -> str:
    return value.strip().upper()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SystemAdminInvitationCreate(StrictModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    expires_in_hours: int = Field(default=12, alias="expiresInHours", ge=1, le=24)


class WorkshopAdminInvitationCreate(SystemAdminInvitationCreate):
    workshop_ids: list[str] = Field(alias="workshopIds", min_length=1, max_length=100)


class WorkerInvitationCreate(StrictModel):
    expires_in_hours: int = Field(default=72, alias="expiresInHours", ge=1, le=168)


class WorkerInvitationBatch(WorkerInvitationCreate):
    worker_profile_ids: list[str] = Field(alias="workerProfileIds", min_length=1, max_length=1000)


class InvitationRegister(StrictModel):
    invitation_code: str = Field(alias="invitationCode", min_length=20, max_length=200)
    username: str | None = Field(default=None, min_length=3, max_length=100, pattern=ACCOUNT_PATTERN)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(alias="confirmPassword", min_length=8, max_length=128)
    employee_no: str | None = Field(default=None, alias="employeeNo", max_length=100)

    @model_validator(mode="after")
    def validate_passwords(self):
        if self.password != self.confirm_password:
            raise ValueError("两次输入的密码不一致")
        if not any(ch.isalpha() for ch in self.password) or not any(ch.isdigit() for ch in self.password):
            raise ValueError("密码必须同时包含字母和数字")
        return self


class WorkerProfileCreate(StrictModel):
    employee_no: str = Field(alias="employeeNo", min_length=3, max_length=100, pattern=ACCOUNT_PATTERN)
    real_name: str = Field(alias="realName", min_length=1, max_length=100)
    phone: str = Field(pattern=PHONE_PATTERN)
    workshop_id: str = Field(alias="workshopId")
    team_id: str | None = Field(default=None, alias="teamId")
    position_id: str | None = Field(default=None, alias="positionId")

    @field_validator("employee_no", mode="before")
    @classmethod
    def normalize_account(cls, value: str) -> str:
        return normalize_employee_no(value)


class WorkerProfileImport(StrictModel):
    workers: list[WorkerProfileCreate] = Field(min_length=1, max_length=1000)
    generate_invitations: bool = Field(default=False, alias="generateInvitations")
    expires_in_hours: int = Field(default=72, alias="expiresInHours", ge=1, le=168)


class WorkshopScopeUpdate(StrictModel):
    workshop_ids: list[str] = Field(alias="workshopIds", min_length=1, max_length=100)


class UserDisableRequest(StrictModel):
    reason: str | None = Field(default=None, max_length=500)
    worker_status: Literal["DISABLED", "RESIGNED"] = Field(default="DISABLED", alias="workerStatus")


class WorkerProfileStatusUpdate(StrictModel):
    employment_status: Literal["ACTIVE", "DISABLED", "RESIGNED"] = Field(alias="employmentStatus")
    reason: str | None = Field(default=None, max_length=500)


class InvitationOut(BaseModel):
    id: str
    target_role: str
    target_phone: str
    worker_profile_id: str | None
    inviter_user_id: str
    status: str
    expires_at: datetime
    failed_attempts: int
    max_attempts: int
    used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
