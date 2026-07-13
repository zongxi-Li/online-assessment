from app.config import settings
from app.worker.celery_app import celery_app


def test_celery_routes_split_document_and_layout_queues():
    routes = celery_app.conf.task_routes

    assert routes["generate_question_candidates"]["queue"] == settings.CELERY_DOCUMENT_QUEUE
    assert routes["parse_visual_document_v2"]["queue"] == settings.CELERY_LAYOUT_QUEUE
    assert set(routes) == {"generate_question_candidates", "parse_visual_document_v2"}
    assert celery_app.conf.task_default_queue == settings.CELERY_DOCUMENT_QUEUE


def test_celery_registry_contains_only_formal_worker_tasks():
    formal_tasks = {"generate_question_candidates", "parse_visual_document_v2"}
    removed_tasks = {"parse_document", "generate_questions", "grade_submission", "generate_report"}

    assert formal_tasks.issubset(celery_app.tasks)
    assert removed_tasks.isdisjoint(celery_app.tasks)
    assert "parse_visual_document_v2" in celery_app.tasks


async def test_layout_worker_health_reports_background_executor(auth_client, monkeypatch):
    monkeypatch.setattr(settings, "PDF_VISUAL_PARSE_EXECUTOR", "background")
    monkeypatch.setattr(settings, "LAYOUT_WORKER_MODE", "cpu-fallback")

    resp = await auth_client.get("/api/admin/documents/layout-worker/health")

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "healthy"
    assert data["mode"] == "cpu-fallback"
    assert data["worker"] == "web-background"
    assert data["executor"] == "background"
    assert data["queue"] == settings.CELERY_LAYOUT_QUEUE
