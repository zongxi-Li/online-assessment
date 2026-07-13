"""Freeze tests for disabled legacy formal-question write paths."""

import json

import pytest
from sqlalchemy import func, select

import app.api.document_questions as document_questions_api
from app.ai.gateway import gateway
from app.database import async_session_factory
from app.models.content import Document, DocumentVersion
from app.models.operations import PaperQuestion, PaperVersion
from app.models.paper import Paper
from app.models.platform import AuditLog
from app.models.question import Question, QuestionGenerationTask, QuestionVersion
from app.models.question_detail import QuestionOption
from app.models.training import DocumentChunk
from app.services import document_question_service
from app.services import paper_version_service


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


async def _create_regeneration_fixture(workshop_id: str, *, published: bool = False) -> dict[str, str]:
    async with async_session_factory() as db:
        tenant_id = "test-tenant"
        admin_id = "test-admin-id"
        document = Document(
            tenant_id=tenant_id,
            workshop_id=workshop_id,
            title="Legacy regeneration source",
            file_type="pdf",
            file_size=1,
            file_hash="legacy-regeneration-hash",
            original_filename="legacy.pdf",
            storage_key="legacy.pdf",
            status="PARSED",
            created_by=admin_id,
        )
        db.add(document)
        await db.flush()
        version = DocumentVersion(
            tenant_id=tenant_id,
            document_id=document.id,
            version_number=1,
            storage_key=document.storage_key,
            file_hash=document.file_hash,
            parsed_status="PARSED",
            extracted_text="legacy chunk",
        )
        db.add(version)
        await db.flush()
        db.add(
            DocumentChunk(
                tenant_id=tenant_id,
                document_id=document.id,
                document_version_id=version.id,
                workshop_id=workshop_id,
                page_number=1,
                chunk_index=0,
                content="legacy chunk",
                content_hash="legacy-regeneration-chunk",
                created_by=admin_id,
            )
        )
        question = Question(
            tenant_id=tenant_id,
            workshop_id=workshop_id,
            question_type="single_choice",
            stem="Original stem",
            answer='{"selected_keys": ["A"]}',
            accepted_answers="[]",
            analysis="Original analysis",
            difficulty=0.3,
            score=10,
            status="published",
            source="MANUAL",
            source_document_id=document.id,
            source_document_version_id=version.id,
            source_page=1,
            source_quote="legacy chunk",
            created_by=admin_id,
        )
        db.add(question)
        await db.flush()
        question_version = QuestionVersion(
            tenant_id=tenant_id,
            question_id=question.id,
            version_number=1,
            question_type=question.question_type,
            stem=question.stem,
            options='[{"key": "A", "text": "Original option"}, {"key": "B", "text": "Other option"}]',
            answer=question.answer,
            accepted_answers=question.accepted_answers,
            analysis=question.analysis,
            difficulty=question.difficulty,
            score=question.score,
            source_document_id=document.id,
            source_document_version_id=version.id,
            source_page=1,
            source_quote="legacy chunk",
            created_by=admin_id,
        )
        db.add(question_version)
        await db.flush()
        db.add_all(
            [
                QuestionOption(
                    tenant_id=tenant_id,
                    question_id=question.id,
                    question_version_id=question_version.id,
                    option_key="A",
                    content="Original option",
                    sort_order=0,
                    is_correct=True,
                    created_by=admin_id,
                ),
                QuestionOption(
                    tenant_id=tenant_id,
                    question_id=question.id,
                    question_version_id=question_version.id,
                    option_key="B",
                    content="Other option",
                    sort_order=1,
                    is_correct=False,
                    created_by=admin_id,
                ),
            ]
        )
        paper = Paper(
            tenant_id=tenant_id,
            workshop_id=workshop_id,
            name="Legacy regeneration paper",
            total_score=10,
            passing_score=10,
            status="published" if published else "draft",
            created_by=admin_id,
        )
        db.add(paper)
        await db.flush()
        paper_version = PaperVersion(
            tenant_id=tenant_id,
            paper_id=paper.id,
            workshop_id=workshop_id,
            version_number=1,
            status="PUBLISHED" if published else "DRAFT",
            total_score=10,
            passing_score=10,
            created_by=admin_id,
        )
        db.add(paper_version)
        await db.flush()
        snapshot = {
            "id": question.id,
            "question_type": question.question_type,
            "stem": question.stem,
            "options": [{"key": "A", "text": "Original option"}, {"key": "B", "text": "Other option"}],
            "answer": {"selected_keys": ["A"]},
            "analysis": question.analysis,
            "score": 10,
        }
        paper_question = PaperQuestion(
            tenant_id=tenant_id,
            paper_version_id=paper_version.id,
            question_id=question.id,
            question_version_id=question_version.id,
            section_name="single_choice",
            sort_order=1,
            score=10,
            question_snapshot=json.dumps(snapshot, ensure_ascii=False),
            created_by=admin_id,
        )
        db.add(paper_question)
        await db.commit()
        return {
            "question_id": question.id,
            "paper_version_id": paper_version.id,
            "paper_question_id": paper_question.id,
        }


async def _regeneration_state(question_id: str, paper_question_id: str) -> dict:
    async with async_session_factory() as db:
        question = await db.get(Question, question_id)
        paper_question = await db.get(PaperQuestion, paper_question_id)
        options = (
            await db.scalars(
                select(QuestionOption)
                .where(QuestionOption.question_id == question_id)
                .order_by(QuestionOption.option_key, QuestionOption.deleted_at)
            )
        ).all()
        return {
            "stem": question.stem,
            "answer": question.answer,
            "current_version": question.current_version,
            "version_count": await db.scalar(select(func.count()).select_from(QuestionVersion)),
            "option_count": await db.scalar(select(func.count()).select_from(QuestionOption)),
            "options": [(row.option_key, row.content, row.deleted_at is not None) for row in options],
            "paper_question_version_id": paper_question.question_version_id,
            "paper_question_snapshot": paper_question.question_snapshot,
            "regenerate_audit_count": await db.scalar(
                select(func.count()).select_from(AuditLog).where(AuditLog.action == "regenerate")
            ),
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint", "published"),
    [
        ("single", False),
        ("type", False),
        ("whole", False),
        ("whole", True),
    ],
)
async def test_paper_regeneration_endpoints_are_disabled_without_mutations(auth_client, monkeypatch, endpoint, published):
    workshop_id = await _create_workshop(auth_client, f"REGEN-DISABLED-{endpoint}-{published}")
    fixture = await _create_regeneration_fixture(workshop_id, published=published)

    async def fail_regenerate(*args, **kwargs):  # noqa: ANN001, ANN002, ARG001
        raise AssertionError("legacy paper regeneration service must not be called")

    def fail_gateway(*args, **kwargs):  # noqa: ANN001, ANN002, ARG001
        raise AssertionError("model gateway must not be called")

    monkeypatch.setattr(paper_version_service, "regenerate_paper_question", fail_regenerate)
    monkeypatch.setattr(gateway, "generate_questions", fail_gateway)

    before = await _regeneration_state(fixture["question_id"], fixture["paper_question_id"])
    if endpoint == "single":
        url = f"/api/paper-versions/{fixture['paper_version_id']}/questions/{fixture['paper_question_id']}/regenerate"
    elif endpoint == "type":
        url = f"/api/paper-versions/{fixture['paper_version_id']}/question-types/single_choice/regenerate"
    else:
        url = f"/api/paper-versions/{fixture['paper_version_id']}/regenerate"
    response = await auth_client.post(url, json={"preserve_manual_changes": True})
    after = await _regeneration_state(fixture["question_id"], fixture["paper_question_id"])

    assert response.status_code == 410, response.text
    assert response.json()["detail"]["code"] == "LEGACY_PAPER_REGENERATION_DISABLED"
    assert after == before
