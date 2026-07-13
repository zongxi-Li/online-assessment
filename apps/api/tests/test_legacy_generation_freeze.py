"""Freeze tests for disabled legacy formal-question write paths."""

import pytest
from sqlalchemy import func, select

import app.api.document_questions as document_questions_api
from app.ai.gateway import gateway
from app.database import async_session_factory
from app.models.operations import PaperQuestion, PaperVersion
from app.models.paper import Paper
from app.models.question import Question, QuestionGenerationTask, QuestionVersion
from app.services import document_question_service


async def _create_workshop(client, code: str) -> str:
    response = await client.post("/api/workshops", json={"name": code, "code": code})
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


async def _legacy_write_counts() -> dict[str, int]:
    async with async_session_factory() as db:
        return {
            "questions": await db.scalar(select(func.count()).select_from(Question)),
            "question_versions": await db.scalar(select(func.count()).select_from(QuestionVersion)),
            "papers": await db.scalar(select(func.count()).select_from(Paper)),
            "paper_versions": await db.scalar(select(func.count()).select_from(PaperVersion)),
            "paper_questions": await db.scalar(select(func.count()).select_from(PaperQuestion)),
            "question_generation_tasks": await db.scalar(select(func.count()).select_from(QuestionGenerationTask)),
        }


@pytest.mark.asyncio
async def test_generate_from_documents_is_disabled_without_formal_writes(auth_client, monkeypatch):
    workshop_id = await _create_workshop(auth_client, "LEGACY-DOC-DISABLED")

    async def fail_generate_document_paper(*args, **kwargs):  # noqa: ANN001, ANN002, ARG001
        raise AssertionError("legacy document generation service must not be called")

    def fail_model_gateway(*args, **kwargs):  # noqa: ANN001, ANN002, ARG001
        raise AssertionError("model gateway must not be called")

    monkeypatch.setattr(document_questions_api, "generate_document_paper", fail_generate_document_paper, raising=False)
    monkeypatch.setattr(document_question_service, "generate_document_paper", fail_generate_document_paper)
    monkeypatch.setattr(gateway, "generate_questions", fail_model_gateway)

    before = await _legacy_write_counts()
    response = await auth_client.post(
        "/api/ai/questions/generate-from-documents",
        json={
            "document_ids": ["legacy-document-id"],
            "workshop_id": workshop_id,
            "paper_name": "Legacy disabled paper",
            "question_types": [{"question_type": "true_false", "count": 1, "score": 10, "difficulty": "easy"}],
            "passing_score": 10,
        },
    )
    after = await _legacy_write_counts()

    assert response.status_code == 410, response.text
    assert response.json()["detail"]["code"] == "LEGACY_DOCUMENT_GENERATION_DISABLED"
    assert "PDF Visual Parse V2" in response.json()["detail"]["message"]
    assert after == before
