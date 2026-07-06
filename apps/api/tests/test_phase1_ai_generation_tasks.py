import json

import pytest

from app.config import settings
from app.core.permissions import role_permissions
from app.core.security import create_access_token, hash_password
from app.database import async_session_factory
from app.models.access import WorkshopAdminScope
from app.models.identity import User
from app.models.question import Question, QuestionGenerationTask


@pytest.mark.asyncio
async def test_generation_task_create_list_detail_and_candidates(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "Phase1 Task", "code": "P1-TASK"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    create = await auth_client.post(
        "/api/question-generation-tasks",
        json={"workshop_id": workshop_id, "metadata": {"purpose": "phase1"}},
    )
    assert create.status_code == 200, create.text
    task = create.json()["data"]
    assert task["status"] == "PENDING"
    assert task["total_candidate_count"] == 0
    assert task["passed_candidate_count"] == 0
    assert task["failed_candidate_count"] == 0
    assert task["metadata"] == {"purpose": "phase1"}
    async with async_session_factory() as session:
        persisted_task = await session.get(QuestionGenerationTask, task["id"])
        assert persisted_task is not None
        assert persisted_task.idempotency_key is not None
        assert len(persisted_task.idempotency_key) <= 64

    detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == task["id"]

    listing = await auth_client.get("/api/question-generation-tasks", params={"workshop_id": workshop_id})
    assert listing.status_code == 200
    assert any(item["id"] == task["id"] for item in listing.json()["data"]["items"])

    candidates = await auth_client.get(f"/api/question-generation-tasks/{task['id']}/candidates")
    assert candidates.status_code == 200
    assert candidates.json()["data"]["total"] == 0

    candidate_create = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates",
        json={
            "question_type": "single_choice",
            "stem": "候选题不会进入正式题库",
            "options": [{"key": "A", "text": "候选"}],
            "correct_answers": ["A"],
            "validation_status": "PASSED",
        },
    )
    assert candidate_create.status_code == 200, candidate_create.text
    candidate = candidate_create.json()["data"]
    assert candidate["generation_task_id"] == task["id"]
    assert candidate["status"] == "DRAFT"
    assert candidate["validation_status"] == "PENDING"

    candidates = await auth_client.get(f"/api/question-generation-tasks/{task['id']}/candidates")
    assert candidates.json()["data"]["total"] == 1
    assert candidates.json()["data"]["items"][0]["stem"] == "候选题不会进入正式题库"

    updated_detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
    updated = updated_detail.json()["data"]
    assert updated["total_candidate_count"] == 1
    assert updated["passed_candidate_count"] == 0
    assert updated["failed_candidate_count"] == 0


@pytest.mark.asyncio
async def test_candidate_isolated_from_formal_question_bank_and_paper(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "Phase1 Isolation", "code": "P1-ISO"})
    workshop_id = workshop.json()["data"]["id"]
    task = (
        await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop_id})
    ).json()["data"]
    candidate_resp = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates",
        json={
            "question_type": "multiple_choice",
            "stem": "候选题隔离验证题干",
            "options": [{"key": "A", "text": "一"}, {"key": "B", "text": "二"}],
            "correct_answers": ["A", "B"],
        },
    )
    candidate = candidate_resp.json()["data"]

    questions = await auth_client.get("/api/questions", params={"keyword": "候选题隔离验证题干"})
    assert questions.status_code == 200
    assert questions.json()["data"]["total"] == 0

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": workshop_id,
            "name": "候选题不能组卷",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [
                {
                    "question_id": candidate["id"],
                    "section_name": "candidate",
                    "sort_order": 1,
                    "score": 1,
                }
            ],
        },
    )
    assert paper.status_code == 400
    assert "部分题目不存在" in paper.text


@pytest.mark.asyncio
async def test_generation_task_can_be_deleted_before_publish(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "Phase1 Delete", "code": "P1-DEL"})
    workshop_id = workshop.json()["data"]["id"]
    task = (
        await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop_id})
    ).json()["data"]
    candidate = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates",
        json={
            "question_type": "single_choice",
            "stem": "待删除候选题",
            "options": [{"key": "A", "text": "保留"}, {"key": "B", "text": "删除"}],
            "correct_answers": ["A"],
        },
    )
    assert candidate.status_code == 200, candidate.text

    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"] == {"deleted": True, "id": task["id"]}

    detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
    assert detail.status_code == 404
    listing = await auth_client.get("/api/question-generation-tasks", params={"workshop_id": workshop_id})
    assert all(item["id"] != task["id"] for item in listing.json()["data"]["items"])


@pytest.mark.asyncio
async def test_generation_task_permission_scope(auth_client):
    workshop_a = await auth_client.post("/api/workshops", json={"name": "Phase1 A", "code": "P1-A"})
    workshop_b = await auth_client.post("/api/workshops", json={"name": "Phase1 B", "code": "P1-B"})
    workshop_a_id = workshop_a.json()["data"]["id"]
    workshop_b_id = workshop_b.json()["data"]["id"]
    task = (
        await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop_a_id})
    ).json()["data"]

    async with async_session_factory() as session:
        scoped_user = User(
            id="phase1-workshop-admin",
            tenant_id="test-tenant",
            username="phase1_manager",
            display_name="Phase1 Manager",
            hashed_password=hash_password("phase1-password"),
            user_type="workshop_admin",
            role_code="WORKSHOP_ADMIN",
            permissions=json.dumps(role_permissions("WORKSHOP_ADMIN")),
            status="ACTIVE",
        )
        session.add(scoped_user)
        session.add(
            WorkshopAdminScope(
                tenant_id="test-tenant",
                user_id=scoped_user.id,
                workshop_id=workshop_b_id,
                created_by="test-admin-id",
            )
        )
        await session.commit()

    token = create_access_token("phase1-workshop-admin")
    old_auth = auth_client.headers["Authorization"]
    auth_client.headers["Authorization"] = f"Bearer {token}"
    try:
        denied = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
        assert denied.status_code == 403
    finally:
        auth_client.headers["Authorization"] = old_auth


@pytest.mark.asyncio
async def test_candidate_validation_rejects_bad_status_and_missing_task(auth_client):
    missing_task = await auth_client.post(
        "/api/question-generation-tasks/not-exists/candidates",
        json={"question_type": "single_choice", "stem": "缺少任务", "status": "DRAFT"},
    )
    assert missing_task.status_code == 404

    task = (await auth_client.post("/api/question-generation-tasks", json={})).json()["data"]
    bad_status = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates",
        json={"question_type": "single_choice", "stem": "非法状态", "status": "READY"},
    )
    assert bad_status.status_code == 422


@pytest.mark.asyncio
async def test_generation_task_async_candidate_enqueue_returns_fresh_task(auth_client, monkeypatch):
    workshop = await auth_client.post("/api/workshops", json={"name": "Phase1 Async", "code": "P1-ASYNC"})
    task = (await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})).json()["data"]

    queued_payloads = []

    class StubTask:
        @staticmethod
        def delay(task_id, tenant_id, user_id, payload):
            queued_payloads.append((task_id, tenant_id, user_id, payload))

    monkeypatch.setattr(settings, "APP_ENV", "dev")
    import app.worker.celery_app as celery_app

    monkeypatch.setattr(celery_app, "generate_question_candidates_task", StubTask)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [], "optionCount": 4},
    )
    monkeypatch.setattr(settings, "APP_ENV", "test")

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["queued"] is True
    assert data["task"]["status"] == "PROCESSING"
    assert data["task"]["stage"] == "candidate_generation_queued"
    assert data["task"]["updated_at"]
    assert queued_payloads[0][0] == task["id"]


@pytest.mark.asyncio
async def test_manual_question_source_is_compatible(auth_client, db_session):
    created = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "true_false",
            "stem": "历史人工题来源兼容",
            "answer": '{"value": true}',
        },
    )
    assert created.status_code == 200
    assert created.json()["data"]["source"] == "MANUAL"

    question = await db_session.get(Question, created.json()["data"]["id"])
    assert question.source == "MANUAL"
