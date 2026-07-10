from app.config import settings
from app.worker.celery_app import celery_app


def test_celery_routes_split_document_and_layout_queues():
    routes = celery_app.conf.task_routes

    assert routes["parse_document"]["queue"] == settings.CELERY_DOCUMENT_QUEUE
    assert routes["generate_question_candidates"]["queue"] == settings.CELERY_DOCUMENT_QUEUE
    assert routes["parse_visual_document_v2"]["queue"] == settings.CELERY_LAYOUT_QUEUE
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
