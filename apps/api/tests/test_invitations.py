"""Closed invitation registration, authorization and security tests."""

import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.access import Invitation, InvitationWorkshopScope, WorkerProfile, WorkshopAdminScope
from app.models.identity import User
from app.models.platform import AuditLog


async def login(client, username: str, password: str) -> str:
    response = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


async def create_workshop(client, code: str) -> str:
    response = await client.post("/api/workshops", json={"name": f"{code}车间", "code": code})
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


async def invite_and_register_admin(client, role: str, phone: str, username: str, workshop_ids=None):
    path = "system-admin" if role == "SYSTEM_ADMIN" else "workshop-admin"
    payload = {"phone": phone, "expiresInHours": 12}
    if workshop_ids is not None:
        payload["workshopIds"] = workshop_ids
    invitation = await client.post(f"/api/admin/invitations/{path}", json=payload)
    assert invitation.status_code == 200, invitation.text
    code = invitation.json()["data"]["invitation_code"]
    registered = await client.post("/api/auth/invitation-register", json={
        "invitationCode": code, "username": username, "phone": phone,
        "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
    })
    assert registered.status_code == 200, registered.text
    return invitation.json()["data"], registered.json()["data"]["user"]


async def create_profile(client, workshop_id: str, suffix: str):
    response = await client.post("/api/admin/workers", json={
        "employeeNo": f"EMP-{suffix}", "realName": f"工人{suffix}",
        "phone": f"139{int(suffix):08d}", "workshopId": workshop_id,
    })
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.asyncio
async def test_create_worker_profile_uses_account_and_allows_chinese_name(auth_client):
    workshop = await create_workshop(auth_client, "ACCOUNT")
    created = await auth_client.post("/api/admin/workers", json={
        "employeeNo": "worker_zhangsan",
        "realName": "张三",
        "phone": "13800001001",
        "workshopId": workshop,
    })
    assert created.status_code == 200, created.text
    profile = created.json()["data"]
    assert profile["employee_no"] == "worker_zhangsan"
    assert profile["real_name"] == "张三"

    duplicate_phone = await auth_client.post("/api/admin/workers", json={
        "employeeNo": "worker_lisi",
        "realName": "李四",
        "phone": "13800001001",
        "workshopId": workshop,
    })
    assert duplicate_phone.status_code == 409, duplicate_phone.text
    assert duplicate_phone.json()["detail"]["code"] == "WORKER_PROFILE_DUPLICATE"

    chinese_account = await auth_client.post("/api/admin/workers", json={
        "employeeNo": "张三",
        "realName": "张三",
        "phone": "13800001002",
        "workshopId": workshop,
    })
    assert chinese_account.status_code == 422


def worker_import_file(rows: list[list[str]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["工号", "姓名", "手机号", "车间编码", "班组编码", "岗位编码"])
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


@pytest.mark.asyncio
async def test_system_admin_invitation_registration_and_same_permissions(auth_client):
    invitation, user = await invite_and_register_admin(
        auth_client, "SYSTEM_ADMIN", "13800000101", "system-admin-2"
    )
    assert user["role_code"] == "SYSTEM_ADMIN"
    async with async_session_factory() as db:
        stored = await db.get(Invitation, invitation["id"])
        assert stored.code_hash != invitation["invitation_code"]
        assert len(stored.code_hash) == 64
        assert stored.status == "USED"
    token = await login(auth_client, "system-admin-2", "SecurePass123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"
    second = await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000102", "expiresInHours": 12,
    })
    assert second.status_code == 200


@pytest.mark.asyncio
async def test_workshop_admin_invitation_copies_scopes(auth_client):
    first, second = await create_workshop(auth_client, "SCOPE1"), await create_workshop(auth_client, "SCOPE2")
    _, user = await invite_and_register_admin(
        auth_client, "WORKSHOP_ADMIN", "13800000103", "scope-admin", [first, second]
    )
    assert user["role_code"] == "WORKSHOP_ADMIN"
    async with async_session_factory() as db:
        scopes = set((await db.scalars(select(WorkshopAdminScope.workshop_id).where(
            WorkshopAdminScope.user_id == user["id"]
        ))).all())
    assert scopes == {first, second}
    token = await login(auth_client, "scope-admin", "SecurePass123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"
    visible = await auth_client.get("/api/workshops")
    assert {row["id"] for row in visible.json()["data"]} == {first, second}
    assert (await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000104", "expiresInHours": 12,
    })).status_code == 403
    assert (await auth_client.post("/api/admin/invitations/workshop-admin", json={
        "phone": "13800000105", "workshopIds": [first], "expiresInHours": 12,
    })).status_code == 403


@pytest.mark.asyncio
async def test_worker_registration_is_bound_to_profile_and_rejects_injection(auth_client):
    admin_token = auth_client.headers["Authorization"]
    workshop = await create_workshop(auth_client, "WORKER")
    profile = await create_profile(auth_client, workshop, "201")
    invitation = await auth_client.post(
        f"/api/admin/workers/{profile['id']}/invitation", json={"expiresInHours": 72}
    )
    code = invitation.json()["data"]["invitation_code"]
    injected = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": code, "username": "injected", "phone": profile["phone"],
        "password": "WorkerPass123!", "confirmPassword": "WorkerPass123!",
        "employeeNo": profile["employee_no"], "role": "SYSTEM_ADMIN", "workshopIds": ["other"],
    })
    assert injected.status_code == 422
    wrong_employee = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": code, "username": "wrong-employee", "phone": profile["phone"],
        "password": "WorkerPass123!", "confirmPassword": "WorkerPass123!", "employeeNo": "WRONG",
    })
    assert wrong_employee.status_code == 409
    assert wrong_employee.json()["detail"]["code"] == "EMPLOYEE_NO_MISMATCH"
    registered = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": code, "username": "worker-201", "phone": profile["phone"],
        "password": "WorkerPass123!", "confirmPassword": "WorkerPass123!",
        "employeeNo": profile["employee_no"],
    })
    assert registered.status_code == 200, registered.text
    worker = registered.json()["data"]["user"]
    assert worker["role_code"] == "WORKER"
    assert worker["workshop_id"] == workshop
    async with async_session_factory() as db:
        stored = await db.get(WorkerProfile, profile["id"])
        assert stored.user_id == worker["id"]
        assert stored.activation_status == "ACTIVE"
    token = await login(auth_client, "worker-201", "WorkerPass123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"
    assert (await auth_client.get("/api/admin/invitations")).status_code == 403
    assert (await auth_client.get("/api/questions")).status_code == 403
    assert (await auth_client.get("/api/papers")).status_code == 403
    assert (await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000299", "expiresInHours": 12,
    })).status_code == 403
    auth_client.headers["Authorization"] = admin_token
    rebound = await auth_client.post(f"/api/admin/workers/{profile['id']}/invitation", json={})
    assert rebound.status_code == 409
    assert rebound.json()["detail"]["code"] == "WORKER_ALREADY_BOUND"


@pytest.mark.asyncio
async def test_workshop_admin_worker_scope_prevents_idor(auth_client):
    admin_token = auth_client.headers["Authorization"]
    own, other = await create_workshop(auth_client, "OWN"), await create_workshop(auth_client, "OTHER")
    own_profile = await create_profile(auth_client, own, "301")
    other_profile = await create_profile(auth_client, other, "302")
    await invite_and_register_admin(auth_client, "WORKSHOP_ADMIN", "13800000301", "own-admin", [own])
    token = await login(auth_client, "own-admin", "SecurePass123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"
    own_invite = await auth_client.post(f"/api/admin/workers/{own_profile['id']}/invitation", json={})
    assert own_invite.status_code == 200
    cross = await auth_client.post(f"/api/admin/workers/{other_profile['id']}/invitation", json={})
    assert cross.status_code == 403
    invitations = await auth_client.get("/api/admin/invitations")
    assert all(item["target_role"] == "WORKER" for item in invitations.json()["data"])
    auth_client.headers["Authorization"] = admin_token


@pytest.mark.asyncio
async def test_batch_worker_invitation_reports_partial_results(auth_client):
    workshop = await create_workshop(auth_client, "BATCH")
    profile = await create_profile(auth_client, workshop, "350")
    response = await auth_client.post("/api/admin/workers/invitations/batch", json={
        "workerProfileIds": [profile["id"], "missing-profile"], "expiresInHours": 72,
    })
    assert response.status_code == 200
    body = response.json()["data"]
    assert body["success_count"] == 1
    assert body["failed_count"] == 1
    assert body["items"][0]["invitation_code"]


@pytest.mark.asyncio
async def test_worker_excel_template_and_partial_import(auth_client):
    workshop_id = await create_workshop(auth_client, "XLSX")
    team = await auth_client.post(
        "/api/teams", json={"workshop_id": workshop_id, "name": "导入班组", "code": "XLSX-T"}
    )
    position = await auth_client.post("/api/positions", json={"name": "导入岗位", "code": "XLSX-P"})
    assert team.status_code == position.status_code == 200

    template = await auth_client.get("/api/admin/workers/import-template")
    assert template.status_code == 200
    workbook = load_workbook(BytesIO(template.content), read_only=True)
    assert [cell.value for cell in next(workbook.active.iter_rows())] == [
        "工号", "姓名", "手机号", "车间编码", "班组编码", "岗位编码"
    ]
    workbook.close()

    payload = worker_import_file(
        [
            ["EMP-XLSX-1", "导入工人", "13800000701", "XLSX", "XLSX-T", "XLSX-P"],
            ["EMP-XLSX-2", "错误车间", "13800000702", "MISSING", "", ""],
            ["", "", "", "", "", ""],
        ]
    )
    imported = await auth_client.post(
        "/api/admin/workers/import-file",
        data={"generate_invitations": "true", "expires_in_hours": "72"},
        files={"file": ("工人名单.xlsx", payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imported.status_code == 200, imported.text
    result = imported.json()["data"]
    assert result["success_count"] == 1
    assert result["failed_count"] == 1
    assert result["items"][0]["invitation_code"]
    assert "车间" in result["items"][1]["error"]

    broken = await auth_client.post(
        "/api/admin/workers/import-file",
        files={"file": ("broken.xlsx", b"PK-not-a-workbook", "application/octet-stream")},
    )
    assert broken.status_code == 422


@pytest.mark.asyncio
async def test_workshop_admin_excel_import_cannot_cross_scope(auth_client):
    admin_token = auth_client.headers["Authorization"]
    own = await create_workshop(auth_client, "XLSX-OWN")
    await create_workshop(auth_client, "XLSX-OTHER")
    await invite_and_register_admin(
        auth_client, "WORKSHOP_ADMIN", "13800000703", "xlsx-scope-admin", [own]
    )
    token = await login(auth_client, "xlsx-scope-admin", "SecurePass123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"
    payload = worker_import_file(
        [["EMP-XLSX-3", "越权工人", "13800000704", "XLSX-OTHER", "", ""]]
    )
    imported = await auth_client.post(
        "/api/admin/workers/import-file",
        files={"file": ("workers.xlsx", payload, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imported.status_code == 200
    assert imported.json()["data"]["success_count"] == 0
    assert imported.json()["data"]["failed_count"] == 1
    auth_client.headers["Authorization"] = admin_token


@pytest.mark.asyncio
async def test_disabled_worker_cannot_login(auth_client):
    workshop = await create_workshop(auth_client, "DISABLE")
    profile = await create_profile(auth_client, workshop, "360")
    invitation = await auth_client.post(f"/api/admin/workers/{profile['id']}/invitation", json={})
    registered = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": invitation.json()["data"]["invitation_code"], "username": "disabled-worker",
        "phone": profile["phone"], "password": "WorkerPass123!", "confirmPassword": "WorkerPass123!",
        "employeeNo": profile["employee_no"],
    })
    worker_id = registered.json()["data"]["user"]["id"]
    disabled = await auth_client.post(f"/api/admin/users/{worker_id}/disable", json={"workerStatus": "RESIGNED"})
    assert disabled.status_code == 200
    assert (await auth_client.post("/api/auth/login", json={
        "username": "disabled-worker", "password": "WorkerPass123!",
    })).status_code == 401
    restored = await auth_client.patch(
        f"/api/admin/workers/{profile['id']}/status", json={"employmentStatus": "ACTIVE"}
    )
    assert restored.status_code == 200
    assert (await auth_client.post("/api/auth/login", json={
        "username": "disabled-worker", "password": "WorkerPass123!",
    })).status_code == 200


@pytest.mark.asyncio
async def test_invitation_expired_revoked_used_and_failure_lock(auth_client):
    first = await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000401", "expiresInHours": 1,
    })
    first_data = first.json()["data"]
    async with async_session_factory() as db:
        row = await db.get(Invitation, first_data["id"])
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    expired = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": first_data["invitation_code"], "username": "expired-admin",
        "phone": "13800000401", "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
    })
    assert expired.status_code == 409 and expired.json()["detail"]["code"] == "INVITATION_EXPIRED"

    second = await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000402", "expiresInHours": 12,
    })
    second_data = second.json()["data"]
    assert (await auth_client.post(f"/api/admin/invitations/{second_data['id']}/revoke")).status_code == 200
    revoked = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": second_data["invitation_code"], "username": "revoked-admin",
        "phone": "13800000402", "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
    })
    assert revoked.json()["detail"]["code"] == "INVITATION_REVOKED"

    third, _ = await invite_and_register_admin(auth_client, "SYSTEM_ADMIN", "13800000403", "used-admin")
    used = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": third["invitation_code"], "username": "used-again",
        "phone": "13800000403", "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
    })
    assert used.json()["detail"]["code"] == "INVITATION_USED"

    locked = await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000404", "expiresInHours": 12,
    })
    lock_data = locked.json()["data"]
    for index in range(5):
        response = await auth_client.post("/api/auth/invitation-register", json={
            "invitationCode": lock_data["invitation_code"], "username": f"wrong-{index}",
            "phone": "13800000999", "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
        })
    assert response.json()["detail"]["code"] == "INVITATION_LOCKED"


@pytest.mark.asyncio
async def test_delete_invitation_record_removes_non_used_records_only(auth_client):
    workshop = await create_workshop(auth_client, "DEL-INV")
    invitation = await auth_client.post("/api/admin/invitations/workshop-admin", json={
        "phone": "13800000451", "workshopIds": [workshop], "expiresInHours": 12,
    })
    assert invitation.status_code == 200, invitation.text
    invitation_data = invitation.json()["data"]
    assert (await auth_client.post(f"/api/admin/invitations/{invitation_data['id']}/revoke")).status_code == 200

    deleted = await auth_client.delete(f"/api/admin/invitations/{invitation_data['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"] == {"deleted": True, "id": invitation_data["id"]}
    listed = await auth_client.get("/api/admin/invitations")
    assert invitation_data["id"] not in {row["id"] for row in listed.json()["data"]}
    async with async_session_factory() as db:
        assert await db.get(Invitation, invitation_data["id"]) is None
        remaining_scopes = await db.scalar(
            select(func.count()).select_from(InvitationWorkshopScope).where(
                InvitationWorkshopScope.invitation_id == invitation_data["id"]
            )
        )
        assert remaining_scopes == 0

    used, _ = await invite_and_register_admin(auth_client, "SYSTEM_ADMIN", "13800000452", "used-delete-admin")
    used_deleted = await auth_client.delete(f"/api/admin/invitations/{used['id']}")
    assert used_deleted.status_code == 409
    assert used_deleted.json()["detail"]["code"] == "INVITATION_STATUS_INVALID"


@pytest.mark.asyncio
async def test_regenerate_revokes_old_and_concurrent_registration_is_single_use(auth_client):
    original = await auth_client.post("/api/admin/invitations/system-admin", json={
        "phone": "13800000501", "expiresInHours": 12,
    })
    original_data = original.json()["data"]
    regenerated = await auth_client.post(f"/api/admin/invitations/{original_data['id']}/regenerate")
    assert regenerated.status_code == 200
    old_use = await auth_client.post("/api/auth/invitation-register", json={
        "invitationCode": original_data["invitation_code"], "username": "old-code",
        "phone": "13800000501", "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
    })
    assert old_use.json()["detail"]["code"] == "INVITATION_REVOKED"
    code = regenerated.json()["data"]["invitation_code"]
    def payload(username):
        return {
            "invitationCode": code, "username": username, "phone": "13800000501",
            "password": "SecurePass123!", "confirmPassword": "SecurePass123!",
        }
    first, second = await asyncio.gather(
        auth_client.post("/api/auth/invitation-register", json=payload("concurrent-a")),
        auth_client.post("/api/auth/invitation-register", json=payload("concurrent-b")),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]


@pytest.mark.asyncio
async def test_last_system_admin_cannot_be_disabled_and_audit_is_retained(auth_client):
    _, second = await invite_and_register_admin(
        auth_client, "SYSTEM_ADMIN", "13800000601", "disable-target-admin"
    )
    disabled = await auth_client.post(
        f"/api/admin/users/{second['id']}/disable", json={"reason": "安全测试"}
    )
    assert disabled.status_code == 200
    async with async_session_factory() as db:
        admin = await db.scalar(select(User).where(User.username == "admin"))
        admin_id = admin.id
        target_audits = await db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.resource_id == second["id"])
        )
        assert target_audits >= 1
    response = await auth_client.post(f"/api/admin/users/{admin_id}/disable", json={"reason": "test"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LAST_SYSTEM_ADMIN_CANNOT_DISABLE"
