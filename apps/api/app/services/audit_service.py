"""Small audit helper used by state-changing business endpoints."""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import User
from app.models.platform import AuditLog


def add_audit_log(
    db: AsyncSession,
    user: User,
    action: str,
    resource_type: str,
    resource_id: str | None,
    *,
    before: Any = None,
    after: Any = None,
    reason: str | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=user.tenant_id,
            user_id=user.id,
            user_name=user.display_name,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            before_value=json.dumps(before, ensure_ascii=False, default=str) if before is not None else None,
            after_value=json.dumps(after, ensure_ascii=False, default=str) if after is not None else None,
            reason=reason,
        )
    )
