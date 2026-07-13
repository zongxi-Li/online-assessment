import json
import uuid

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.models.document_knowledge import (
    DocumentKnowledgeBlock,
    DocumentKnowledgePoint,
    DocumentPage,
    DocumentRegion,
    SourceDocument,
)
from app.models.operations import PaperQuestion, PaperVersion
from app.models.paper import Paper
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask, QuestionVersion
from app.models.question_detail import QuestionOption
from app.services.candidate_review_publish_service import compute_candidate_content_hash


async def _create_task(auth_client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"Text Phase3 {suffix}", "code": f"TP3-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return task.json()["data"]


async def _create_confirmed_block(auth_client, *, standard: str) -> tuple[dict, str]:
    task = await _create_task(auth_client)
    async with async_session_factory() as session:
        task_row = await session.get(QuestionGenerationTask, task["id"])
        document = SourceDocument(
            tenant_id=task_row.tenant_id,
            generation_task_id=task_row.id,
            original_filename=f"{uuid.uuid4().hex}.pdf",
            storage_key="tests/text-phase3.pdf",
            mime_type="application/pdf",
            file_size=1,
            checksum=uuid.uuid4().hex,
            document_type="PDF",
            status="PARSED",
            page_count=1,
        )
        session.add(document)
        await session.flush()
        page = DocumentPage(
            tenant_id=task_row.tenant_id,
            document_id=document.id,
            page_number=1,
            raw_text=standard,
            normalized_text=standard,
            parse_status="PARSED",
        )
        session.add(page)
        await session.flush()
        block = DocumentKnowledgeBlock(
            tenant_id=task_row.tenant_id,
            document_id=document.id,
            page_id=page.id,
            page_number=1,
            source_block_ids_json="[]",
            knowledge_type="inspection_standard",
            inspection_object="front zipper",
            inspection_action="inspect",
            standard=standard,
            source_text=standard,
            bbox_json="[]",
            status="CONFIRMED",
            quality_status="PASS",
        )
        session.add(block)
        await session.commit()
        return task, block.id


async def _add_legacy_point(task_id: str, *, standard: str, obj: str = "Zipper") -> str:
    async with async_session_factory() as session:
        task = await session.get(QuestionGenerationTask, task_id)
        document_id = str(uuid.uuid4())
        page_id = str(uuid.uuid4())
        region_id = str(uuid.uuid4())
        source = SourceDocument(
            id=document_id,
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            original_filename=f"{document_id}.pdf",
            storage_key=f"question-generation/{task.tenant_id}/{task.id}/{document_id}.pdf",
            mime_type="application/pdf",
            file_size=100,
            checksum=uuid.uuid4().hex,
            document_type="PDF",
            status="PARSED",
            page_count=1,
        )
        session.add(source)
        await session.flush()
        page = DocumentPage(
            id=page_id,
            tenant_id=task.tenant_id,
            document_id=document_id,
            page_number=1,
            raw_text=f"{obj} {standard}",
            normalized_text=f"{obj} {standard}",
            parse_status="PARSED",
            parse_channel="DIRECT",
        )
        session.add(page)
        await session.flush()
        region = DocumentRegion(
            id=region_id,
            tenant_id=task.tenant_id,
            document_id=document_id,
            page_id=page_id,
            region_type="TEXT",
            extracted_text=f"{obj} {standard}",
        )
        session.add(region)
        await session.flush()
        point = DocumentKnowledgePoint(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            document_id=document_id,
            page_id=page_id,
            region_id=region_id,
            category="Front",
            inspection_object=obj,
            inspection_action="inspect",
            standard=standard,
            knowledge_text=f"Front {obj} inspect {standard}",
            source_text=f"{obj} {standard}",
            source_locator=json.dumps({"pageNumber": 1, "regionId": region_id}),
            status="CONFIRMED",
            confidence=0.95,
        )
        session.add(point)
        await session.commit()
        return point.id


async def _generate_text_candidate(auth_client, mode: str, *, standard: str) -> tuple[dict, str, dict]:
    task, block_id = await _create_confirmed_block(auth_client, standard=standard)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "generation_mode": mode, "max_candidates": 1},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["created"], data
    return task, block_id, data["created"][0]


def _mode_options(option_count: int, correct_keys: list[str], block_id: str) -> list[dict]:
    labels = {
        "A": "zipper opens smoothly",
        "B": "release abnormal items without recording",
        "C": "puller direction is correct",
        "D": "inspect by experience when the standard is unclear",
    }
    return [
        {"key": key, "content": labels[key], "correct": key in correct_keys, "knowledgeBlockId": block_id}
        for key in ["A", "B", "C", "D"][:option_count]
    ]


async def _edit_and_validate(auth_client, task_id: str, candidate_id: str, payload: dict) -> dict:
    edited = await auth_client.patch(f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}", json=payload)
    assert edited.status_code == 200, edited.text
    validated = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/validate")
    assert validated.status_code == 200, validated.text
    data = validated.json()["data"]
    assert data["validation_status"] == "PASSED", data
    return data


async def _publish_candidate(auth_client, task_id: str, candidate_id: str) -> tuple[str, str]:
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/approve",
        json={"comment": "Phase3 MVP approval"},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/publish")
    assert published.status_code == 200, published.text
    data = published.json()["data"]
    return data["questionId"], data["questionVersionId"]


@pytest.mark.asyncio
async def test_binary_candidate_edit_save_succeeds(auth_client):
    task, block_id, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    data = await _edit_and_validate(
        auth_client,
        task["id"],
        candidate["id"],
        {
            "stem": "Which statement matches the inspection requirement?",
            "question_type": "single_choice",
            "options": _mode_options(2, ["A"], block_id),
            "correct_answers": ["A"],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "required_selection_count": 1,
        },
    )
    assert data["generation_mode"] == "TEXT_BINARY_SINGLE"
    assert len(data["options"]) == 2
    assert data["correct_answers"] == ["A"]
    assert data["required_selection_count"] == 1


@pytest.mark.asyncio
async def test_candidate_delete_soft_deletes_unpublished_candidate(auth_client):
    task, _, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["deleted"] is True

    listed = await auth_client.get(f"/api/question-generation-tasks/{task['id']}/candidates")
    assert listed.status_code == 200, listed.text
    assert all(item["id"] != candidate["id"] for item in listed.json()["data"]["items"])

    async with async_session_factory() as session:
        row = await session.get(GeneratedQuestionCandidate, candidate["id"])
        assert row.deleted_at is not None


@pytest.mark.asyncio
async def test_candidate_delete_soft_deletes_published_candidate_before_paper(auth_client):
    task, _, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    question_id, question_version_id = await _publish_candidate(auth_client, task["id"], candidate["id"])

    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["deleted"] is True
    assert deleted.json()["data"]["deletedQuestion"] is True

    listed = await auth_client.get(f"/api/question-generation-tasks/{task['id']}/candidates")
    assert listed.status_code == 200, listed.text
    assert all(item["id"] != candidate["id"] for item in listed.json()["data"]["items"])

    async with async_session_factory() as session:
        row = await session.get(GeneratedQuestionCandidate, candidate["id"])
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, question_version_id)
        options = (await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))).all()
        assert row.deleted_at is not None
        assert question.deleted_at is not None
        assert version.deleted_at is not None
        assert options and all(option.deleted_at is not None for option in options)


@pytest.mark.asyncio
async def test_candidate_delete_rejects_published_candidate_in_paper(auth_client):
    task, _, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    question_id, question_version_id = await _publish_candidate(auth_client, task["id"], candidate["id"])
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        paper = Paper(
            tenant_id=question.tenant_id,
            workshop_id=question.workshop_id,
            name="delete guard paper",
            created_by="test-admin-id",
        )
        session.add(paper)
        await session.flush()
        version = PaperVersion(
            tenant_id=question.tenant_id,
            paper_id=paper.id,
            workshop_id=question.workshop_id,
            version_number=1,
            status="DRAFT",
            created_by="test-admin-id",
        )
        session.add(version)
        await session.flush()
        session.add(
            PaperQuestion(
                tenant_id=question.tenant_id,
                paper_version_id=version.id,
                question_id=question_id,
                question_version_id=question_version_id,
                sort_order=1,
                question_snapshot="{}",
                created_by="test-admin-id",
            )
        )
        await session.commit()

    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}")
    assert deleted.status_code == 409
    assert "已进入试卷" in deleted.json()["detail"]


@pytest.mark.asyncio
async def test_binary_candidate_rejects_two_correct_answers(auth_client):
    task, block_id, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    response = await auth_client.patch(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}",
        json={
            "question_type": "single_choice",
            "options": _mode_options(2, ["A", "B"], block_id),
            "correct_answers": ["A", "B"],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "required_selection_count": 1,
        },
    )
    assert response.status_code == 422
    assert "correct_answers" in response.text


@pytest.mark.asyncio
async def test_four_choose_two_candidate_edit_requires_exactly_two_correct_answers(auth_client):
    task, block_id, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_FOUR_CHOOSE_TWO",
        standard="zipper opens smoothly; puller direction is correct",
    )

    data = await _edit_and_validate(
        auth_client,
        task["id"],
        candidate["id"],
        {
            "stem": "Which two statements match the inspection requirement?",
            "question_type": "multiple_choice",
            "options": _mode_options(4, ["A", "C"], block_id),
            "correct_answers": ["A", "C"],
            "generation_mode": "TEXT_FOUR_CHOOSE_TWO",
            "required_selection_count": 2,
        },
    )
    assert data["question_type"] == "multiple_choice"
    assert len(data["options"]) == 4
    assert data["correct_answers"] == ["A", "C"]
    assert data["required_selection_count"] == 2

    for correct_keys in (["A"], ["A", "B", "C"]):
        response = await auth_client.patch(
            f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}",
            json={
                "question_type": "multiple_choice",
                "options": _mode_options(4, correct_keys, block_id),
                "correct_answers": correct_keys,
                "generation_mode": "TEXT_FOUR_CHOOSE_TWO",
                "required_selection_count": 2,
            },
        )
        assert response.status_code == 422
        assert "correct_answers" in response.text


@pytest.mark.asyncio
async def test_binary_publish_preserves_required_fields(auth_client):
    task, block_id, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_BINARY_SINGLE",
        standard="zipper opens smoothly",
    )
    await _edit_and_validate(
        auth_client,
        task["id"],
        candidate["id"],
        {
            "stem": "Which statement matches the inspection requirement?",
            "question_type": "single_choice",
            "options": _mode_options(2, ["A"], block_id),
            "correct_answers": ["A"],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "required_selection_count": 1,
        },
    )

    question_id, version_id = await _publish_candidate(auth_client, task["id"], candidate["id"])

    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        options = (await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))).all()
        assert question.question_type == "single_choice"
        assert question.required_selection_count == 1
        assert json.loads(question.answer)["selected_keys"] == ["A"]
        assert version.required_selection_count == 1
        assert json.loads(version.answer)["selected_keys"] == ["A"]
        assert len(options) == 2
        assert sum(1 for option in options if option.is_correct) == 1


@pytest.mark.asyncio
async def test_four_choose_two_publish_preserves_answers_version_and_paper_snapshot(auth_client):
    task, block_id, candidate = await _generate_text_candidate(
        auth_client,
        "TEXT_FOUR_CHOOSE_TWO",
        standard="zipper opens smoothly; puller direction is correct",
    )
    await _edit_and_validate(
        auth_client,
        task["id"],
        candidate["id"],
        {
            "stem": "Which two statements match the inspection requirement?",
            "question_type": "multiple_choice",
            "options": _mode_options(4, ["A", "C"], block_id),
            "correct_answers": ["A", "C"],
            "generation_mode": "TEXT_FOUR_CHOOSE_TWO",
            "required_selection_count": 2,
        },
    )

    question_id, version_id = await _publish_candidate(auth_client, task["id"], candidate["id"])

    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        options = (await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))).all()
        assert question.question_type == "multiple_choice"
        assert question.required_selection_count == 2
        assert json.loads(question.answer)["selected_keys"] == ["A", "C"]
        assert version.required_selection_count == 2
        assert json.loads(version.answer)["selected_keys"] == ["A", "C"]
        assert len(options) == 4
        assert sum(1 for option in options if option.is_correct) == 2

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": task["workshop_id"],
            "name": "Phase3 four choose two paper",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "文本四选二"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_question = paper.json()["data"]["questions"][0]
    assert paper_question["snapshot"]["required_selection_count"] == 2
    assert paper_question["snapshot"]["answer"]["selected_keys"] == ["A", "C"]
    async with async_session_factory() as session:
        paper_rows = (await session.scalars(select(PaperQuestion).where(PaperQuestion.question_id == question_id))).all()
        assert json.loads(paper_rows[0].question_snapshot)["required_selection_count"] == 2


@pytest.mark.asyncio
async def test_legacy_four_choice_publish_unaffected(auth_client):
    task, block_id = await _create_confirmed_block(auth_client, standard="zipper opens smoothly")
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-from-knowledge-blocks",
            json={
                "knowledge_block_ids": [block_id],
                "question_types": ["single_choice"],
                "option_count": 4,
                "max_candidates": 1,
            },
    )
    assert generated.status_code == 200, generated.text
    candidate = generated.json()["data"]["created"][0]
    assert candidate["generation_mode"] is None
    assert candidate["question_type"].lower() == "single_choice"
    assert len(candidate["options"]) == 4
    assert len(candidate["correct_answers"]) == 1

    question_id, version_id = await _publish_candidate(auth_client, task["id"], candidate["id"])
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        assert question.question_type == "single_choice"
        assert question.required_selection_count == 1
        assert version.required_selection_count == 1


@pytest.mark.asyncio
async def test_historical_multiple_choice_without_generation_mode_is_not_four_choose_two(auth_client):
    task = await _create_task(auth_client)
    first = await _add_legacy_point(task["id"], standard="smooth")
    second = await _add_legacy_point(task["id"], standard="no wave", obj="Seam")
    async with async_session_factory() as session:
        task_row = await session.get(QuestionGenerationTask, task["id"])
        first_point = await session.get(DocumentKnowledgePoint, first)
        second_point = await session.get(DocumentKnowledgePoint, second)
        options = [
            {"key": "A", "content": "Zipper smooth", "correct": True, "knowledgePointId": first},
            {"key": "B", "content": "Seam no wave", "correct": True, "knowledgePointId": second},
            {"key": "C", "content": "Release without recording", "correct": False, "knowledgePointId": None},
            {"key": "D", "content": "Inspect by experience only", "correct": False, "knowledgePointId": None},
        ]
        evidence = [
            {
                "knowledgePointId": first,
                "sourceText": first_point.source_text,
                "documentId": first_point.document_id,
                "pageId": first_point.page_id,
                "regionId": first_point.region_id,
            },
            {
                "knowledgePointId": second,
                "sourceText": second_point.source_text,
                "documentId": second_point.document_id,
                "pageId": second_point.page_id,
                "regionId": second_point.region_id,
            },
        ]
        candidate_row = GeneratedQuestionCandidate(
            tenant_id=task_row.tenant_id,
            generation_task_id=task_row.id,
            question_type="multiple_choice",
            stem="Which two statements are correct?",
            options=json.dumps(options),
            correct_answers=json.dumps(["A", "B"]),
            generation_mode=None,
            required_selection_count=None,
            status="PENDING_REVIEW",
            validation_status="PASSED",
            validation_result=json.dumps({"historicalMultipleChoice": True}),
            generation_attempts=1,
            knowledge_point_ids=json.dumps([first, second]),
            source_evidence=json.dumps(evidence),
            content_version=1,
            created_by="test-admin-id",
        )
        candidate_row.content_hash = compute_candidate_content_hash(candidate_row)
        candidate_row.validated_content_hash = candidate_row.content_hash
        session.add(candidate_row)
        await session.commit()
        candidate_id = candidate_row.id

    question_id, version_id = await _publish_candidate(auth_client, task["id"], candidate_id)
    async with async_session_factory() as session:
        candidate_row = await session.get(GeneratedQuestionCandidate, candidate_id)
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        assert candidate_row.generation_mode is None
        assert question.question_type == "multiple_choice"
        assert question.required_selection_count is None
        assert version.required_selection_count is None
