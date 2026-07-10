import pytest
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock
from app.models.question import GeneratedQuestionCandidate, Question
from tests.test_pdf_visual_parse_v2 import _create_task, _upload_pdf


async def _confirmed_block(auth_client) -> tuple[str, str, str]:
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text
    clean = await auth_client.post(f"/api/source-documents/{document['id']}/knowledge-blocks/clean", json={})
    assert clean.status_code == 200, clean.text
    blocks = (await auth_client.get(f"/api/source-documents/{document['id']}/knowledge-blocks")).json()["data"]["items"]
    block = next(item for item in blocks if item["quality_status"] in {"PASS", "WARNING"})
    updated = await auth_client.patch(
        f"/api/knowledge-blocks/{block['id']}",
        json={
            "status": "CONFIRMED",
            "inspection_object": block["inspection_object"] or "A28 product trim",
            "inspection_action": block["inspection_action"] or "inspection",
            "standard": block["standard"] or "trim edge is flat",
        },
    )
    assert updated.status_code == 200, updated.text
    return task_id, document["id"], block["id"]


@pytest.mark.asyncio
async def test_generate_from_knowledge_blocks_writes_only_candidates(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    async with async_session_factory() as session:
        before_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        before_questions = await session.scalar(select(func.count()).select_from(Question))

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert response.status_code == 200, response.text
    created = response.json()["data"]["created"]
    assert len(created) == 1
    candidate = created[0]
    assert candidate["status"] == "PENDING_REVIEW"
    assert candidate["validation_status"] == "PASSED"
    assert candidate["question_type"] == "SINGLE_CHOICE"
    assert [option["key"] for option in candidate["options"]] == ["A", "B", "C", "D"]
    assert len(candidate["correct_answers"]) == 1
    assert candidate["source_evidence"][0]["knowledgeBlockId"] == block_id

    async with async_session_factory() as session:
        after_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        after_questions = await session.scalar(select(func.count()).select_from(Question))
    assert after_candidates == before_candidates + 1
    assert after_questions == before_questions

    duplicate = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["data"]["created"] == []
    async with async_session_factory() as session:
        active_count = await session.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
            )
        )
    assert active_count == 1


@pytest.mark.asyncio
async def test_regeneration_supersedes_failed_candidate_for_same_knowledge_block(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    payload = {
        "knowledge_block_ids": [block_id],
        "question_types": ["single_choice"],
        "option_count": 4,
        "max_candidates": 1,
    }
    first = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json=payload,
    )
    assert first.status_code == 200, first.text
    first_id = first.json()["data"]["created"][0]["id"]
    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, first_id)
        candidate.status = "FAILED"
        candidate.validation_status = "FAILED"
        await session.commit()

    second = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json=payload,
    )
    assert second.status_code == 200, second.text
    assert len(second.json()["data"]["created"]) == 1
    async with async_session_factory() as session:
        old_candidate = await session.get(GeneratedQuestionCandidate, first_id)
        active_count = await session.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
            )
        )
    assert old_candidate.deleted_at is not None
    assert active_count == 1


@pytest.mark.asyncio
async def test_generate_from_knowledge_blocks_requires_confirmed_and_four_options(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    async with async_session_factory() as session:
        block = await session.get(DocumentKnowledgeBlock, block_id)
        block.status = "PENDING_REVIEW"
        await session.commit()

    not_confirmed = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "question_types": ["single_choice"], "option_count": 4, "max_candidates": 20},
    )
    assert not_confirmed.status_code == 422

    binary = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "question_types": ["single_choice"], "option_count": 2, "max_candidates": 20},
    )
    assert binary.status_code == 422

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404
