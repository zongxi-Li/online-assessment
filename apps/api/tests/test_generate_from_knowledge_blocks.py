from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock
from app.models.question import GeneratedQuestionCandidate, Question
from app.services.knowledge_block_candidate_generation_service import (
    KnowledgeBlockCandidateGenerationService,
    KnowledgeBlockCandidateValidationService,
    build_generation_plan,
    question_count_for_block,
)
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
            "max_candidates": 1,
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

    appended = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert appended.status_code == 200, appended.text
    assert len(appended.json()["data"]["created"]) == 20
    async with async_session_factory() as session:
        active_count = await session.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
            )
        )
        final_questions = await session.scalar(select(func.count()).select_from(Question))
    assert active_count == 21
    assert final_questions == before_questions


@pytest.mark.asyncio
async def test_generate_from_knowledge_block_uses_dynamic_one_to_three_question_count(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    async with async_session_factory() as session:
        block = await session.get(DocumentKnowledgeBlock, block_id)
        block.standard = "拉链开关顺畅；拉头方向正确；表面无污渍"
        block.source_text = block.standard
        await session.commit()

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 3,
        },
    )
    assert response.status_code == 200, response.text
    created = response.json()["data"]["created"]
    assert len(created) == 3
    assert all(row["validation_status"] == "PASSED" for row in created)
    assert all(row["source_evidence"][0]["knowledgeBlockId"] == block_id for row in created)


@pytest.mark.asyncio
async def test_generate_from_knowledge_block_allows_user_selected_count_below_content_target(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    async with async_session_factory() as session:
        block = await session.get(DocumentKnowledgeBlock, block_id)
        block.standard = "第一项要求；第二项要求；第三项要求"
        block.source_text = block.standard
        await session.commit()

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 1,
        },
    )
    assert response.status_code == 200, response.text
    created = response.json()["data"]["created"]
    assert len(created) == 1
    assert created[0]["source_evidence"][0]["knowledgeBlockId"] == block_id


def test_text_coverage_ignores_image_candidates_and_counts_only_usable_text_candidates():
    image_candidate = SimpleNamespace(
        status="PENDING_REVIEW",
        validation_status="PASSED",
        model_metadata='{"source":"source_document_image_references","knowledgeBlockIds":["kb-1"]}',
        source_evidence='[{"sourceKnowledgeBlockId":"kb-1"}]',
    )
    text_candidate = SimpleNamespace(
        status="PENDING_REVIEW",
        validation_status="PASSED",
        model_metadata='{"source":"document_knowledge_blocks","knowledgeBlockIds":["kb-2"]}',
        source_evidence='[{"knowledgeBlockId":"kb-2"}]',
    )
    counts = KnowledgeBlockCandidateGenerationService._usable_candidate_counts([image_candidate, text_candidate])
    assert counts == {"kb-2": 1}


def test_question_count_for_block_is_capped_between_one_and_three():
    assert question_count_for_block(SimpleNamespace(standard="单项要求", acceptance_criteria=None, source_text="")) == 1
    assert question_count_for_block(SimpleNamespace(standard="要求一；要求二", acceptance_criteria=None, source_text="")) == 2
    assert question_count_for_block(SimpleNamespace(standard="要求一，要求二，要求三", acceptance_criteria=None, source_text="")) == 3
    assert question_count_for_block(
        SimpleNamespace(standard="要求一；要求二；要求三；要求四", acceptance_criteria=None, source_text="")
    ) == 3


def test_generation_plan_requires_one_question_per_uncovered_block():
    blocks = [
        SimpleNamespace(id="kb-1", standard="要求一", acceptance_criteria=None, source_text=""),
        SimpleNamespace(id="kb-2", standard="要求二", acceptance_criteria=None, source_text=""),
        SimpleNamespace(id="kb-3", standard="要求三", acceptance_criteria=None, source_text=""),
    ]
    with pytest.raises(HTTPException) as exc_info:
        build_generation_plan(blocks, {}, 2)
    assert getattr(exc_info.value, "status_code", None) == 422
    assert "至少应为 3" in exc_info.value.detail


def test_generation_plan_spreads_extra_questions_below_content_cap():
    blocks = [
        SimpleNamespace(id="kb-1", standard="要求一；要求二；要求三", acceptance_criteria=None, source_text=""),
        SimpleNamespace(id="kb-2", standard="要求四；要求五；要求六", acceptance_criteria=None, source_text=""),
    ]
    plan = build_generation_plan(blocks, {}, 3)
    assert [(block.id, count) for block, count in plan] == [("kb-1", 2), ("kb-2", 1)]


def test_generation_plan_allows_extra_questions_after_coverage_cap():
    blocks = [
        SimpleNamespace(id="kb-1", standard="requirement one", acceptance_criteria=None, source_text=""),
        SimpleNamespace(id="kb-2", standard="requirement two", acceptance_criteria=None, source_text=""),
    ]
    plan = build_generation_plan(blocks, {"kb-1": 1, "kb-2": 1}, 5)
    assert [(block.id, count) for block, count in plan] == [("kb-1", 3), ("kb-2", 2)]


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


def test_knowledge_block_validation_allows_reverse_question_and_length_difference():
    block = type(
        "Block",
        (),
        {
            "id": "kb-1",
            "status": "CONFIRMED",
            "source_text": "各部位内里平整无褶皱，缝位无跳针；瑕疵点需标识并按异常程序处理。",
            "standard": "各部位内里平整无褶皱，缝位无跳针；瑕疵点需标识并按异常程序处理。",
        },
    )()
    payload = {
        "stem": "下列哪项不属于包体内里检验标准？",
        "optionCount": 4,
        "options": [
            {"key": "A", "content": "内里保持平整无褶皱", "correct": False, "knowledgeBlockId": None},
            {"key": "B", "content": "缝位保持无跳针", "correct": False, "knowledgeBlockId": None},
            {"key": "C", "content": "缝位允许少量跳针", "correct": True, "knowledgeBlockId": "kb-1"},
            {"key": "D", "content": "瑕疵点完成标识", "correct": False, "knowledgeBlockId": None},
        ],
        "correctAnswers": ["C"],
        "knowledgeBlockIds": ["kb-1"],
        "sourceEvidence": [{"knowledgeBlockId": "kb-1", "standard": block.standard}],
    }
    result = KnowledgeBlockCandidateValidationService().validate(payload, [block])
    codes = {item["code"] for item in result["issues"]}
    assert "ANSWER_NOT_GROUNDED" not in codes
    assert "CORRECT_OPTION_LENGTH_BIAS" not in codes


def test_knowledge_block_validation_treats_short_chinese_labels_as_review_warnings():
    block = type(
        "Block",
        (),
        {
            "id": "kb-short",
            "status": "CONFIRMED",
            "source_text": "第一要求是功能，第二要求是受力，第三要求是部件，第四要求是外观。",
            "standard": "第一要求是功能，第二要求是受力，第三要求是部件，第四要求是外观。",
        },
    )()
    payload = {
        "stem": "A28产品检验要求中，第一要求是什么？",
        "optionCount": 4,
        "options": [
            {"key": "A", "content": "功能", "correct": True, "knowledgeBlockId": "kb-short"},
            {"key": "B", "content": "受力", "correct": False, "knowledgeBlockId": None},
            {"key": "C", "content": "部件", "correct": False, "knowledgeBlockId": None},
            {"key": "D", "content": "外观", "correct": False, "knowledgeBlockId": None},
        ],
        "correctAnswers": ["A"],
        "knowledgeBlockIds": ["kb-short"],
        "sourceEvidence": [{"knowledgeBlockId": "kb-short", "standard": block.standard}],
    }
    result = KnowledgeBlockCandidateValidationService().validate(payload, [block])
    assert result["passed"] is True
    short_issues = [item for item in result["issues"] if item["code"] == "OPTION_SHORT_REVIEW"]
    assert short_issues
    assert {item["severity"] for item in short_issues} == {"warning"}


@pytest.mark.asyncio
async def test_repair_routes_knowledge_block_candidate_to_knowledge_block_validator(auth_client):
    task_id, _, block_id = await _confirmed_block(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 2,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["created"][0]["id"]
    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        candidate.status = "FAILED"
        candidate.validation_status = "FAILED"
        candidate.validation_result = '{"knowledgeBlockValidation":{"passed":false,"issues":[{"code":"ANSWER_NOT_GROUNDED"}]}}'
        candidate.validated_content_hash = None
        await session.commit()

    repaired = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/repair"
    )
    assert repaired.status_code == 200, repaired.text
    data = repaired.json()["data"]
    assert data["status"] == "PENDING_REVIEW"
    assert data["validation_status"] == "PASSED"
    assert data["knowledge_point_ids"] == []
    assert data["validation_result"]["knowledgeBlockValidation"]["passed"] is True
    assert "hardValidation" not in data["validation_result"]

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        candidate.status = "FAILED"
        candidate.validation_status = "FAILED"
        candidate.validation_result = '{"knowledgeBlockValidation":{"passed":false,"issues":[]}}'
        candidate.validated_content_hash = None
        await session.commit()

    validated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/validate"
    )
    assert validated.status_code == 200, validated.text
    validated_data = validated.json()["data"]
    assert validated_data["validation_status"] == "PASSED"
    assert validated_data["validation_result"]["knowledgeBlockValidation"]["passed"] is True
    assert "hardValidation" not in validated_data["validation_result"]
