from app.database import async_session_factory
from app.models.aiops import AITask
from app.models.question import QuestionGenerationTask


async def test_ai_task_monitor_combines_general_and_generation_tasks(auth_client):
    async with async_session_factory() as db:
        db.add(AITask(
            tenant_id="test-tenant", task_type="document_parse", status="succeeded",
            progress=100, stage="completed", model_used="ocr-model",
            tokens_input=20, tokens_output=30, latency_ms=120,
        ))
        db.add(QuestionGenerationTask(
            tenant_id="test-tenant", question_type="single_choice", count=2,
            status="succeeded", progress=100, stage="completed", model_used="question-model",
            tokens_used=400,
        ))
        await db.commit()

    response = await auth_client.get("/api/ai/tasks")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 2
    by_type = {item["task_type"]: item for item in payload["items"]}
    assert by_type["document_parse"]["tokens_used"] == 50
    assert by_type["document_parse"]["latency_ms"] == 120
    assert by_type["question_generate"]["tokens_used"] == 400
    assert by_type["question_generate"]["model_used"] == "question-model"


async def test_ai_task_monitor_status_filter_applies_to_all_sources(auth_client):
    async with async_session_factory() as db:
        db.add(AITask(tenant_id="test-tenant", task_type="document_parse", status="failed"))
        db.add(QuestionGenerationTask(
            tenant_id="test-tenant", question_type="single_choice", count=1, status="succeeded",
        ))
        await db.commit()

    response = await auth_client.get("/api/ai/tasks", params={"status": "failed"})

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 1
    assert payload["items"][0]["status"] == "failed"
