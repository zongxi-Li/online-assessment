import pytest
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.question import Question, QuestionSourceTrace
from tests.test_generate_from_knowledge_blocks import _confirmed_block
from tests.test_pdf_visual_parse_v2 import _create_task


async def _published_knowledge_block_candidate(auth_client):
    task_id, document_id, block_id = await _confirmed_block(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate = generated.json()["data"]["created"][0]
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate['id']}/approve",
        json={"comment": "ok", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    return task_id, document_id, block_id, candidate, published.json()["data"]


@pytest.mark.asyncio
async def test_publish_knowledge_block_candidate_creates_source_trace(auth_client):
    _, document_id, block_id, candidate, published = await _published_knowledge_block_candidate(auth_client)
    question_id = published["questionId"]
    version_id = published["questionVersionId"]

    async with async_session_factory() as session:
        rows = (await session.scalars(select(QuestionSourceTrace).where(QuestionSourceTrace.question_id == question_id))).all()
    assert len(rows) == 1
    trace = rows[0]
    assert trace.question_id == question_id
    assert trace.question_version_id == version_id
    assert trace.candidate_id == candidate["id"]
    assert trace.knowledge_block_id == block_id
    assert trace.source_document_id == document_id
    assert trace.source_page == 1
    assert trace.visual_block_ids_json != "[]"
    assert trace.source_text
    assert "inspection_object" in trace.evidence_snapshot_json
    assert "inspection_action" in trace.evidence_snapshot_json
    assert "standard" in trace.evidence_snapshot_json

    response = await auth_client.get(f"/api/questions/{question_id}/source-traces")
    assert response.status_code == 200, response.text
    api_trace = response.json()["data"]["traces"][0]
    assert api_trace["source_kind"] == "knowledge_block"
    assert api_trace["candidate_id"] == candidate["id"]
    assert api_trace["knowledge_block_id"] == block_id
    assert api_trace["source_document_id"] == document_id
    assert api_trace["source_page"] == 1
    assert api_trace["visual_block_ids"]
    assert api_trace["source_text"]
    assert api_trace["evidence_snapshot"]["inspection_object"]
    assert api_trace["evidence_snapshot"]["inspection_action"]
    assert api_trace["evidence_snapshot"]["standard"]


@pytest.mark.asyncio
async def test_source_trace_publish_guards_non_approved_binary_and_old_image(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "question_types": ["single_choice"], "option_count": 4, "max_candidates": 20},
    )
    assert generated.status_code == 200, generated.text
    candidate = generated.json()["data"]["created"][0]

    not_approved = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate['id']}/publish")
    assert not_approved.status_code == 409

    binary = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "question_types": ["single_choice"], "option_count": 2, "max_candidates": 20},
    )
    assert binary.status_code == 422

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404


@pytest.mark.asyncio
async def test_manual_question_without_source_trace_is_not_broken(auth_client):
    workshop_id, _ = await _create_task(auth_client)
    created = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "single_choice",
            "stem": "手工题是否可以保存？",
            "options": [{"key": "A", "text": "可以"}, {"key": "B", "text": "不可以"}],
            "answer": '{"selected_keys":["A"]}',
            "difficulty": 0.5,
            "score": 1,
        },
    )
    assert created.status_code == 200, created.text
    question_id = created.json()["data"]["id"]
    traces = await auth_client.get(f"/api/questions/{question_id}/source-traces")
    assert traces.status_code == 200, traces.text
    assert traces.json()["data"]["traces"] == []
    async with async_session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Question).where(Question.id == question_id)) == 1
