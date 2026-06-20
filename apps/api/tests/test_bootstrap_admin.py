"""First system administrator CLI tests."""

import pytest
from sqlalchemy import select

from app.cli.bootstrap_admin import bootstrap_initial_admin
from app.database import async_session_factory
from app.models.identity import Tenant, User
from app.models.platform import AuditLog


@pytest.mark.asyncio
async def test_bootstrap_admin_success_and_no_plaintext_output(capsys):
    async with async_session_factory() as db:
        db.add(Tenant(id="bootstrap-tenant", name="初始化公司", code="bootstrap", status="active"))
        await db.commit()
        user = await bootstrap_initial_admin(db, "first-admin", "13810000001", "StrongPassword1!")
        assert user.role_code == "SYSTEM_ADMIN"
        assert user.status == "ACTIVE"
        assert user.must_change_password is True
        assert "StrongPassword1!" not in capsys.readouterr().out
        audit = await db.scalar(select(AuditLog).where(AuditLog.action == "bootstrap_system_admin"))
        assert audit is not None


@pytest.mark.asyncio
async def test_bootstrap_admin_rejects_duplicate_and_missing_configuration():
    async with async_session_factory() as db:
        db.add(Tenant(id="bootstrap-tenant-2", name="初始化公司", code="bootstrap2", status="active"))
        db.add(User(
            tenant_id="bootstrap-tenant-2", username="existing-admin", display_name="现有管理员",
            phone="13810000002", hashed_password="not-used", role_code="SYSTEM_ADMIN", status="ACTIVE",
        ))
        await db.commit()
        with pytest.raises(RuntimeError, match="禁止重复初始化"):
            await bootstrap_initial_admin(db, "second-admin", "13810000003", "StrongPassword1!")
        with pytest.raises(RuntimeError, match="缺少必要环境变量"):
            await bootstrap_initial_admin(db, "", "", "")
