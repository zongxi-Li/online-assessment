import asyncio
import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgePoint, DocumentPage, DocumentRegion, SourceDocument
from app.models.operations import PaperQuestion
from app.models.paper import Paper
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionDocumentAiSource,
    QuestionGenerationTask,
    QuestionVersion,
)
from app.models.question_detail import QuestionOption
from app.services.candidate_review_publish_service import compute_candidate_content_hash
from app.services.grading_service import grade_objective


async def _create_task(auth_client) -> dict:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"Phase4 {suffix}", "code": f"P4-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return task.json()["data"]


async def _add_point(
    task_id: str,
    *,
    status: str = "CONFIRMED",
    category: str = "Front",
    obj: str = "Zipper",
    action: str = "switch",
    standard: str = "5 times",
) -> str:
    async with async_session_factory() as session:
        task = await session.get(QuestionGenerationTask, task_id)
        document_id = str(uuid4())
        page_id = str(uuid4())
        region_id = str(uuid4())
        source = SourceDocument(
            id=document_id,
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            original_filename=f"{document_id}.pdf",
            storage_key=f"question-generation/{task.tenant_id}/{task.id}/{document_id}.pdf",
            mime_type="application/pdf",
            file_size=100,
            checksum=uuid4().hex,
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
            raw_text=f"{obj} {action} {standard}",
            normalized_text=f"{obj} {action} {standard}",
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
            extracted_text=f"{obj} {action} {standard}",
        )
        session.add(region)
        await session.flush()
        point = DocumentKnowledgePoint(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            document_id=document_id,
            page_id=page_id,
            region_id=region_id,
            category=category,
            inspection_object=obj,
            inspection_action=action,
            standard=standard,
            knowledge_text=f"{category} {obj} {action} {standard}",
            source_text=f"{obj} {action} {standard}",
            source_locator=json.dumps({"pageNumber": 1, "regionId": region_id}),
            status=status,
            confidence=0.95,
        )
        session.add(point)
        await session.commit()
        return point.id


async def _generate(auth_client, task_id: str, point_ids: list[str], option_count: int = 4) -> dict:
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-candidates",
        json={"knowledgePointIds": point_ids, "optionCount": option_count},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["created"][0]


@pytest.mark.asyncio
async def test_phase4_coverage_counts_statuses_and_generate_missing(auth_client):
    task = await _create_task(auth_client)
    covered = await _add_point(task["id"], standard="5 times")
    missing = await _add_point(task["id"], obj="Logo", action="position", standard="correct")
    await _add_point(task["id"], status="AUTO_EXTRACTED", standard="not denominator")
    candidate = await _generate(auth_client, task["id"], [covered])

    coverage = (await auth_client.get(f"/api/question-generation-tasks/{task['id']}/coverage")).json()["data"]
    assert coverage["confirmedKnowledgePointCount"] == 2
    assert coverage["generatedCoveredCount"] == 1
    assert coverage["validatedCoveredCount"] == 1
    assert coverage["approvedCoveredCount"] == 0

    pending = await auth_client.get(
        f"/api/question-generation-tasks/{task['id']}/coverage/knowledge-points",
        params={"coverage_status": "UNCOVERED"},
    )
    assert pending.status_code == 200, pending.text
    assert pending.json()["data"]["total"] == 1
    assert pending.json()["data"]["items"][0]["knowledgePoint"]["id"] == missing

    fill = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/coverage/generate-missing",
        json={"knowledgePointIds": [missing], "optionCount": 4},
    )
    assert fill.status_code == 200, fill.text
    assert len(fill.json()["data"]["created"]) == 1
    after = (await auth_client.get(f"/api/question-generation-tasks/{task['id']}/coverage")).json()["data"]
    assert after["validatedCoveredCount"] == 2
    assert candidate["content_hash"]


@pytest.mark.asyncio
async def test_phase4_edit_invalidates_validation_then_revalidate_and_approve(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"])
    candidate = await _generate(auth_client, task["id"], [point_id])
    old_hash = candidate["content_hash"]

    edited = await auth_client.patch(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}",
        json={"stem": "Front Zipper switch requirement?"},
    )
    assert edited.status_code == 200, edited.text
    edited_data = edited.json()["data"]
    assert edited_data["content_hash"] != old_hash
    assert edited_data["validated_content_hash"] is None
    assert edited_data["status"] == "DRAFT"

    blocked = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve", json={})
    assert blocked.status_code == 409

    validated = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/validate")
    assert validated.status_code == 200, validated.text
    assert validated.json()["data"]["content_hash"] == validated.json()["data"]["validated_content_hash"]

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "通过"},
    )
    assert approved.status_code == 200, approved.text
    approved_data = approved.json()["data"]
    assert approved_data["status"] == "APPROVED"
    assert approved_data["reviewed_content_hash"] == approved_data["content_hash"]


@pytest.mark.asyncio
async def test_phase4_reject_regenerate_and_batch_result(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"])
    candidate = await _generate(auth_client, task["id"], [point_id])

    reject_without_reason = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/reject",
        json={"rejectionCode": "STEM_UNCLEAR", "rejectionReason": ""},
    )
    assert reject_without_reason.status_code == 422

    rejected = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/reject",
        json={"rejectionCode": "STEM_UNCLEAR", "rejectionReason": "题干不清晰"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "REJECTED"

    publish_rejected = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish")
    assert publish_rejected.status_code == 409

    regenerated = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/regenerate",
        json={"reason": "驳回后重生成"},
    )
    assert regenerated.status_code == 200, regenerated.text
    new_candidate = regenerated.json()["data"]["created"][0]
    assert new_candidate["parent_candidate_id"] == candidate["id"]
    assert new_candidate["status"] == "PENDING_REVIEW"

    batch = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/batch-approve",
        json={"candidateIds": [candidate["id"], new_candidate["id"]], "comment": "批量审核"},
    )
    assert batch.status_code == 200, batch.text
    data = batch.json()["data"]
    assert data["successCount"] == 1
    assert data["failedCount"] == 1


@pytest.mark.asyncio
async def test_phase4_duplicate_detection_blocks_approval(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"])
    first = await _generate(auth_client, task["id"], [point_id])

    async with async_session_factory() as session:
        original = await session.get(GeneratedQuestionCandidate, first["id"])
        duplicate = GeneratedQuestionCandidate(
            tenant_id=original.tenant_id,
            generation_task_id=original.generation_task_id,
            question_type=original.question_type,
            stem=original.stem,
            options=original.options,
            correct_answers=original.correct_answers,
            status="PENDING_REVIEW",
            validation_status="PASSED",
            validation_result=original.validation_result,
            generation_attempts=1,
            knowledge_point_ids=original.knowledge_point_ids,
            source_evidence=original.source_evidence,
            content_version=1,
            created_by=original.created_by,
        )
        duplicate.content_hash = compute_candidate_content_hash(duplicate)
        duplicate.validated_content_hash = duplicate.content_hash
        session.add(duplicate)
        await session.commit()
        duplicate_id = duplicate.id

    blocked = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{duplicate_id}/approve",
        json={"comment": "重复题"},
    )
    assert blocked.status_code == 409
    detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}/candidates/{duplicate_id}")
    assert detail.json()["data"]["duplicate_check_result"]["maxLevel"] == "EXACT_DUPLICATE"


@pytest.mark.asyncio
async def test_phase4_publish_creates_formal_question_source_and_supports_paper_grading(auth_client):
    task = await _create_task(auth_client)
    first = await _add_point(task["id"], standard="smooth")
    second = await _add_point(task["id"], standard="no wave")
    candidate = await _generate(auth_client, task["id"], [first, second], option_count=4)
    assert candidate["question_type"] == "multiple_choice"

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "可入库"},
    )
    assert approved.status_code == 200, approved.text

    published = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    result = published.json()["data"]
    question_id = result["questionId"]
    version_id = result["questionVersionId"]

    second_publish = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish")
    assert second_publish.status_code == 200, second_publish.text
    assert second_publish.json()["data"]["idempotent"] is True
    assert second_publish.json()["data"]["questionId"] == question_id

    listed = await auth_client.get("/api/questions", params={"source_kind": "text"})
    assert question_id in [item["id"] for item in listed.json()["data"]["items"]]

    source = await auth_client.get(f"/api/questions/{question_id}/document-ai-source")
    assert source.status_code == 200, source.text
    assert len(source.json()["data"]["sources"]) == 2

    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        options = (
            await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))
        ).all()
        source_count = await session.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(QuestionDocumentAiSource).where(
                QuestionDocumentAiSource.question_id == question_id
            )
        )
        assert question.source == "DOCUMENT_AI"
        assert question.status == "published"
        assert version.question_id == question_id
        assert len(options) == 4
        assert sum(1 for option in options if option.is_correct) == 2
        assert source_count == 2

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": task["workshop_id"],
            "name": "Phase4 paper",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "multiple_choice"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_question = paper.json()["data"]["questions"][0]
    assert paper_question["question_id"] == question_id

    is_correct, ratio = grade_objective("multiple_choice", {"selected_keys": ["A", "B"]}, {"selected_keys": ["A", "B"]})
    assert is_correct is True
    assert ratio == 1.0
    partial_correct, partial_ratio = grade_objective("multiple_choice", {"selected_keys": ["A", "B"]}, {"selected_keys": ["A"]})
    assert partial_correct is False
    assert partial_ratio == 0.5

    async with async_session_factory() as session:
        paper_rows = (await session.scalars(select(PaperQuestion).where(PaperQuestion.question_id == question_id))).all()
        assert len(paper_rows) == 1


@pytest.mark.asyncio
async def test_generation_task_is_linked_when_v2_paper_draft_is_created(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"], standard="smooth")
    candidate = await _generate(auth_client, task["id"], [point_id])
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "V2 入库前批准"},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    question_id = published.json()["data"]["questionId"]

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": task["workshop_id"],
            "name": "V2 任务来源试卷",
            "passing_score": 1,
            "duration_minutes": 30,
            "config": {"source": "v2-review-workbench", "generation_task_id": task["id"]},
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "single_choice"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_data = paper.json()["data"]

    task_detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
    assert task_detail.status_code == 200, task_detail.text
    task_data = task_detail.json()["data"]
    assert task_data["paper_id"] == paper_data["paper_id"]
    assert task_data["paper_version_id"] == paper_data["id"]
    assert task_data["stage"] == "paper_created"
    assert task_data["progress"] == 100

    async with async_session_factory() as session:
        linked_task = await session.get(QuestionGenerationTask, task["id"])
        linked_paper = await session.get(Paper, paper_data["paper_id"])
        assert linked_task.paper_id == paper_data["paper_id"]
        assert linked_task.paper_version_id == paper_data["id"]
        assert linked_paper.is_generated is True


@pytest.mark.asyncio
async def test_generation_task_paper_source_rejects_wrong_task_questions(auth_client):
    source_task = await _create_task(auth_client)
    wrong_task = await _create_task(auth_client)
    point_id = await _add_point(source_task["id"], standard="smooth")
    candidate = await _generate(auth_client, source_task["id"], [point_id])
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{source_task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "V2 入库前批准"},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(
        f"/api/question-generation-tasks/{source_task['id']}/candidates/{candidate['id']}/publish"
    )
    assert published.status_code == 200, published.text
    question_id = published.json()["data"]["questionId"]

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": wrong_task["workshop_id"],
            "name": "错误任务来源试卷",
            "passing_score": 1,
            "duration_minutes": 30,
            "config": {"source": "v2-review-workbench", "generation_task_id": wrong_task["id"]},
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "single_choice"}],
        },
    )
    assert paper.status_code == 422
    assert "试卷题目必须全部来自当前 AI 出题任务已入库候选题" in paper.text


@pytest.mark.asyncio
async def test_phase4_published_generation_task_can_be_deleted_without_deleting_formal_question(auth_client):
    task = await _create_task(auth_client)
    first = await _add_point(task["id"], standard="smooth")
    candidate = await _generate(auth_client, task["id"], [first])

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "可入库"},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    question_id = published.json()["data"]["questionId"]

    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"] == {"deleted": True, "id": task["id"]}

    task_detail = await auth_client.get(f"/api/question-generation-tasks/{task['id']}")
    assert task_detail.status_code == 404
    question_detail = await auth_client.get(f"/api/questions/{question_id}")
    assert question_detail.status_code == 200, question_detail.text

    async with async_session_factory() as session:
        formal_question = await session.get(Question, question_id)
        published_candidate = await session.get(GeneratedQuestionCandidate, candidate["id"])
        source_count = await session.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(QuestionDocumentAiSource).where(
                QuestionDocumentAiSource.question_id == question_id
            )
        )
        assert formal_question.deleted_at is None
        assert published_candidate.deleted_at is None
        assert source_count == 1


@pytest.mark.asyncio
async def test_phase4_batch_publish_reports_each_candidate(auth_client):
    task = await _create_task(auth_client)
    first = await _add_point(task["id"], obj="A", standard="correct")
    second = await _add_point(task["id"], obj="B", standard="smooth")
    candidate_a = await _generate(auth_client, task["id"], [first])
    candidate_b = await _generate(auth_client, task["id"], [second])

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/batch-approve",
        json={"candidateIds": [candidate_a["id"], candidate_b["id"]], "comment": "批量通过"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["successCount"] == 2

    published = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/batch-publish",
        json={"candidateIds": [candidate_a["id"], candidate_b["id"]]},
    )
    assert published.status_code == 200, published.text
    data = published.json()["data"]
    assert data["successCount"] == 2
    assert all(item["success"] for item in data["items"])
    coverage = (await auth_client.get(f"/api/question-generation-tasks/{task['id']}/coverage")).json()["data"]
    assert coverage["publishedCoverageRate"] == 1.0


@pytest.mark.asyncio
async def test_phase4_concurrent_publish_is_idempotent(auth_client):
    if "sqlite" in os.environ.get("DATABASE_URL", ""):
        pytest.skip("SQLite test database locks concurrent writes; PostgreSQL verifies row-lock idempotency")
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"], standard="5 times")
    candidate = await _generate(auth_client, task["id"], [point_id])
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/approve",
        json={"comment": "并发发布前批准"},
    )
    assert approved.status_code == 200, approved.text

    responses = await asyncio.gather(
        auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish"),
        auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/publish"),
    )
    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    question_ids = [response.json()["data"]["questionId"] for response in responses]
    assert len(set(question_ids)) == 1

    async with async_session_factory() as session:
        count = await session.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(Question).where(Question.id == question_ids[0])
        )
        source_count = await session.scalar(
            select(__import__("sqlalchemy").func.count()).select_from(QuestionDocumentAiSource).where(
                QuestionDocumentAiSource.candidate_id == candidate["id"]
            )
        )
        assert count == 1
        assert source_count == 1
