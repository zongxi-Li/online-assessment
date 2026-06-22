"""Security and account lifecycle regression tests discovered during system audit."""

import pytest

from app.database import async_session_factory
from app.models.identity import User


@pytest.mark.asyncio
async def test_initial_admin_must_change_password_before_management(auth_client):
    async with async_session_factory() as db:
        admin = await db.get(User, "test-admin-id")
        admin.must_change_password = True
        await db.commit()

    blocked = await auth_client.get("/api/workshops")
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "PASSWORD_CHANGE_REQUIRED"
    assert (await auth_client.get("/api/auth/me")).status_code == 200

    wrong = await auth_client.post(
        "/api/auth/change-password",
        json={
            "currentPassword": "wrong-password",
            "newPassword": "NewStrongPassword1!",
            "confirmPassword": "NewStrongPassword1!",
        },
    )
    assert wrong.status_code == 400
    changed = await auth_client.post(
        "/api/auth/change-password",
        json={
            "currentPassword": "admin123",
            "newPassword": "NewStrongPassword1!",
            "confirmPassword": "NewStrongPassword1!",
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["must_change_password"] is False
    assert (
        await auth_client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    ).status_code == 401
    assert (
        await auth_client.post(
            "/api/auth/login", json={"username": "admin", "password": "NewStrongPassword1!"}
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_generic_user_patch_cannot_bypass_account_lifecycle_guards(auth_client):
    response = await auth_client.patch("/api/users/test-admin-id", json={"status": "DISABLED"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "USER_STATUS_MANAGED_SEPARATELY"
    async with async_session_factory() as db:
        admin = await db.get(User, "test-admin-id")
        assert admin.status == "ACTIVE"
