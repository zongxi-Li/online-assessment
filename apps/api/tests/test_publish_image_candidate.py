import json
from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document as WordDocument
from sqlalchemy import func, select

import app.services.question_image_evidence_service as image_evidence_module
from app.core.security import hash_password
from app.database import async_session_factory
from app.models.exam import Exam, ExamAnswer
from app.models.identity import User
from app.models.operations import PaperQuestion
from app.models.question import GeneratedQuestionCandidate, Question, QuestionSourceTrace, QuestionVersion
from app.models.question_detail import QuestionOption
from app.services.candidate_review_publish_service import CandidatePublishService
from app.services.grading_service import grade_objective
from app.services.paper_export_service import inspect_exported_paper_docx
from app.services.storage_service import get_object, remove_object
from tests.test_generate_image_candidates_from_assets import _seed_image_candidate_fixture


async def _publish_image_candidate(auth_client) -> dict:
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "image_reference_ids": [fixture["reference_id"]],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["candidateIds"][0]
    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    assert listed.status_code == 200, listed.text
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/approve",
        json={"comment": "ok", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    return {**fixture, "candidate": candidate, **published.json()["data"]}


async def _publish_image_binary_candidate(auth_client) -> dict:
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "image_reference_ids": [fixture["reference_id"]],
            "generation_mode": "IMAGE_BINARY_SINGLE",
            "option_count": 2,
            "max_candidates": 20,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["candidateIds"][0]
    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    assert listed.status_code == 200, listed.text
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/approve",
        json={"comment": "binary ok", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    return {**fixture, "candidate": candidate, **published.json()["data"]}


async def _publish_image_four_choose_two_candidate(auth_client) -> dict:
    fixture = await _seed_image_candidate_fixture(auth_client, distractor_count=4, bind_related_blocks=True)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "image_reference_ids": fixture["reference_ids"],
            "generation_mode": "IMAGE_FOUR_CHOOSE_TWO",
            "option_count": 4,
            "max_candidates": 3,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["candidateIds"][0]
    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    assert listed.status_code == 200, listed.text
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/approve",
        json={"comment": "four choose two ok", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    published = await auth_client.post(f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/publish")
    assert published.status_code == 200, published.text
    return {**fixture, "candidate": candidate, **published.json()["data"]}


@pytest.mark.asyncio
async def test_image_binary_single_candidate_publish_preserves_two_options_and_required_selection_count(auth_client):
    data = await _publish_image_binary_candidate(auth_client)
    question_id = data["questionId"]
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.scalar(select(QuestionVersion).where(QuestionVersion.question_id == question_id))
        options = (await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))).all()
        candidate = await session.get(GeneratedQuestionCandidate, data["candidate"]["id"])

    assert candidate.generation_mode == "IMAGE_BINARY_SINGLE"
    assert candidate.required_selection_count == 1
    assert question.question_type == "single_choice"
    assert question.required_selection_count == 1
    assert version.required_selection_count == 1
    assert len(options) == 2
    assert sum(1 for option in options if option.is_correct) == 1
    assert json.loads(question.answer)["selected_keys"] == json.loads(candidate.correct_answers)


@pytest.mark.asyncio
async def test_image_four_choose_two_candidate_publish_preserves_multiple_choice_answers(auth_client):
    data = await _publish_image_four_choose_two_candidate(auth_client)
    question_id = data["questionId"]
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.scalar(select(QuestionVersion).where(QuestionVersion.question_id == question_id))
        options = (await session.scalars(select(QuestionOption).where(QuestionOption.question_id == question_id))).all()
        candidate = await session.get(GeneratedQuestionCandidate, data["candidate"]["id"])

    assert candidate.generation_mode == "IMAGE_FOUR_CHOOSE_TWO"
    assert candidate.required_selection_count == 2
    assert question.question_type == "multiple_choice"
    assert question.required_selection_count == 2
    assert version.question_type == "multiple_choice"
    assert version.required_selection_count == 2
    assert len(options) == 4
    assert sum(1 for option in options if option.is_correct) == 2
    assert json.loads(question.answer)["selected_keys"] == json.loads(candidate.correct_answers)


@pytest.mark.asyncio
async def test_image_candidates_with_same_generic_stem_but_different_images_can_be_approved(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 1},
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["candidateIds"][0]

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        assert candidate is not None
        metadata = json.loads(candidate.model_metadata)
        metadata["sourceImageAssetId"] = str(uuid4())
        metadata["sourceImageReferenceId"] = str(uuid4())
        evidence = json.loads(candidate.source_evidence)
        evidence[0]["sourceImageAssetId"] = metadata["sourceImageAssetId"]
        evidence[0]["sourceImageReferenceId"] = metadata["sourceImageReferenceId"]
        peer = GeneratedQuestionCandidate(
            tenant_id=candidate.tenant_id,
            generation_task_id=candidate.generation_task_id,
            source_document_id=candidate.source_document_id,
            question_type=candidate.question_type,
            stem=candidate.stem,
            options=candidate.options,
            correct_answers=candidate.correct_answers,
            status="PENDING_REVIEW",
            validation_status="PASSED",
            validation_result=candidate.validation_result,
            generation_attempts=1,
            knowledge_point_ids=candidate.knowledge_point_ids,
            source_evidence=json.dumps(evidence),
            generation_prompt_version=candidate.generation_prompt_version,
            review_prompt_version=candidate.review_prompt_version,
            model_metadata=json.dumps(metadata),
            content_hash=candidate.content_hash,
            validated_content_hash=candidate.validated_content_hash,
        )
        session.add(peer)
        await session.commit()

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate_id}/approve",
        json={"comment": "different source image"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "APPROVED"


@pytest.mark.asyncio
async def test_image_candidates_with_same_asset_but_different_bindings_can_be_approved(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 1},
    )
    assert generated.status_code == 200, generated.text
    candidate_id = generated.json()["data"]["candidateIds"][0]

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        assert candidate is not None
        metadata = json.loads(candidate.model_metadata)
        evidence = json.loads(candidate.source_evidence)
        metadata["sourceImageReferenceId"] = str(uuid4())
        metadata["sourceKnowledgeBlockId"] = str(uuid4())
        evidence[0]["sourceImageReferenceId"] = metadata["sourceImageReferenceId"]
        evidence[0]["sourceKnowledgeBlockId"] = metadata["sourceKnowledgeBlockId"]
        peer = GeneratedQuestionCandidate(
            tenant_id=candidate.tenant_id,
            generation_task_id=candidate.generation_task_id,
            source_document_id=candidate.source_document_id,
            question_type=candidate.question_type,
            stem=candidate.stem,
            options=candidate.options,
            correct_answers=candidate.correct_answers,
            status="PENDING_REVIEW",
            validation_status="PASSED",
            validation_result=candidate.validation_result,
            generation_attempts=1,
            knowledge_point_ids=candidate.knowledge_point_ids,
            source_evidence=json.dumps(evidence),
            generation_prompt_version=candidate.generation_prompt_version,
            review_prompt_version=candidate.review_prompt_version,
            model_metadata=json.dumps(metadata),
            content_hash=candidate.content_hash,
            validated_content_hash=candidate.validated_content_hash,
        )
        session.add(peer)
        await session.commit()

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate_id}/approve",
        json={"comment": "same image asset, different binding"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "APPROVED"


async def _create_worker(tenant_id: str, workshop_id: str) -> tuple[str, str]:
    username = f"worker-{uuid4().hex[:8]}"
    async with async_session_factory() as session:
        worker = User(
            id=str(uuid4()),
            tenant_id=tenant_id,
            username=username,
            display_name="图片题测试工人",
            hashed_password=hash_password("Worker123!"),
            user_type="worker",
            role_code="WORKER",
            permissions="[]",
            status="ACTIVE",
            workshop_id=workshop_id,
        )
        session.add(worker)
        await session.commit()
        return worker.id, username


@pytest.mark.asyncio
async def test_image_to_text_candidate_publish_preserves_formal_image_evidence(auth_client):
    data = await _publish_image_candidate(auth_client)
    question_id = data["questionId"]
    version_id = data["questionVersionId"]

    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        candidate = await session.get(GeneratedQuestionCandidate, data["candidate"]["id"])
        trace = await session.scalar(select(QuestionSourceTrace).where(QuestionSourceTrace.question_id == question_id))
    assert question.question_type == "single_choice"
    assert version.question_type == "single_choice"
    assert candidate.status == "PUBLISHED"
    assert trace.source_kind == "document_ai_image"
    assert trace.knowledge_block_id == data["block_id"]
    snapshot = json.loads(trace.evidence_snapshot_json)
    question_image = snapshot["questionImage"]
    assert snapshot["imageQuestionMode"] == "IMAGE_TO_TEXT"
    assert question_image["sourceImageReferenceId"] == data["reference_id"]
    assert question_image["sourceImageAssetId"] == data["asset_id"]
    assert question_image["sourceImageOccurrenceId"] == data["occurrence_id"]
    assert question_image["sourceKnowledgeBlockId"] == data["block_id"]
    assert question_image["storageKey"].startswith(f"question-bank/{question.tenant_id}/questions/{question_id}/versions/{version_id}/media/")
    assert "question-generation/" not in question_image["storageKey"]
    assert "://" not in json.dumps(snapshot)
    assert "imageStorageKey" not in json.dumps(snapshot)
    copied_image = await get_object(question_image["storageKey"])
    assert copied_image.startswith(b"\xff\xd8")

    # Source image cleanup must not break the formal question image.
    await remove_object(data["storage_key"])
    assert await get_object(question_image["storageKey"]) == copied_image

    detail = await auth_client.get(f"/api/questions/{question_id}")
    assert detail.status_code == 200, detail.text
    detail_data = detail.json()["data"]
    assert detail_data["image_preview"]["image_url"].startswith("memory://question-bank/")
    assert detail_data["source_image_url"].startswith("memory://question-bank/")


@pytest.mark.asyncio
async def test_image_question_snapshot_exam_delivery_and_grading_are_compatible(auth_client):
    data = await _publish_image_candidate(auth_client)
    question_id = data["questionId"]

    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        tenant_id = question.tenant_id
        workshop_id = question.workshop_id
    worker_id, username = await _create_worker(tenant_id, workshop_id)

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": workshop_id,
            "name": "图片题正式试卷",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "single_choice"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_data = paper.json()["data"]
    snapshot = paper_data["questions"][0]["snapshot"]
    assert snapshot["question_type"] == "single_choice"
    assert snapshot["image_question_mode"] == "IMAGE_TO_TEXT"
    assert snapshot["question_image"]["storage_key"].startswith("question-bank/")
    assert "image_preview" in snapshot
    assert snapshot["source_image_url"].startswith("memory://question-bank/")
    stored_snapshot = json.dumps(snapshot)
    assert "question-generation/" not in stored_snapshot

    async with async_session_factory() as session:
        paper_row = await session.scalar(select(PaperQuestion).where(PaperQuestion.question_id == question_id))
        persisted = json.loads(paper_row.question_snapshot)
    assert "image_preview" not in persisted
    assert "source_image_url" not in persisted
    assert persisted["question_image"]["storage_key"].startswith("question-bank/")

    assert (await auth_client.post(f"/api/paper-versions/{paper_data['id']}/submit-review")).status_code == 200
    assert (await auth_client.post(f"/api/paper-versions/{paper_data['id']}/publish")).status_code == 200
    exam = await auth_client.post(
        "/api/exam-tasks",
        json={
            "paper_version_id": paper_data["id"],
            "workshop_id": workshop_id,
            "name": "图片题考试",
            "targets": [{"target_type": "WORKER", "target_id": worker_id}],
            "duration_minutes": 30,
            "passing_score": 1,
            "show_result_immediately": True,
            "show_answers": True,
        },
    )
    assert exam.status_code == 200, exam.text

    login = await auth_client.post("/api/auth/login", json={"username": username, "password": "Worker123!"})
    worker_token = login.json()["data"]["access_token"]
    admin_token = auth_client.headers["Authorization"]
    auth_client.headers["Authorization"] = f"Bearer {worker_token}"
    started = await auth_client.post(f"/api/worker/exams/{exam.json()['data']['id']}/start")
    assert started.status_code == 200, started.text
    delivered = started.json()["data"]["questions"][0]
    question = delivered["question"]
    assert "answer" not in question
    assert "accepted_answers" not in question
    assert "analysis" not in question
    assert question["source_image_url"].startswith("memory://question-bank/")
    assert question["image_preview"]["image_url"].startswith("memory://question-bank/")

    correct_key = json.loads((await _question_answer(question_id)))["selected_keys"][0]
    saved = await auth_client.put(
        f"/api/worker/attempts/{started.json()['data']['attempt_id']}/answers",
        json={"answers": [{"paper_question_id": delivered["paper_question_id"], "answer": {"selected_keys": [correct_key]}, "client_seq": 1}]},
    )
    assert saved.status_code == 200, saved.text
    submitted = await auth_client.post(
        f"/api/worker/attempts/{started.json()['data']['attempt_id']}/submit",
        json={"idempotency_key": "image-submit-0001"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["data"]["score"] == 2
    result = await auth_client.get(f"/api/worker/attempts/{started.json()['data']['attempt_id']}/result")
    assert result.status_code == 200, result.text
    result_question = result.json()["data"]["questions"][0]["question"]
    assert result_question["source_image_url"].startswith("memory://question-bank/")

    assert grade_objective("single_choice", {"selected_keys": [correct_key]}, {"selected_keys": [correct_key]}) == (True, 1.0)
    assert grade_objective("single_choice", {"selected_keys": [correct_key]}, {"selected_keys": ["Z"]}) == (False, 0.0)
    auth_client.headers["Authorization"] = admin_token

    async with async_session_factory() as session:
        stored_exam = await session.scalar(select(Exam).where(Exam.id == exam.json()["data"]["id"]))
        answer_rows = (await session.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == started.json()["data"]["attempt_id"]))).all()
    assert "source_image_url" not in stored_exam.exam_snapshot
    assert len(answer_rows) == 1


@pytest.mark.asyncio
async def test_image_question_paper_word_export_embeds_stem_image(auth_client):
    data = await _publish_image_candidate(auth_client)
    question_id = data["questionId"]
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        workshop_id = question.workshop_id
    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": workshop_id,
            "name": "图片题导出试卷",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [{"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "图片单选题"}],
        },
    )
    assert paper.status_code == 200, paper.text

    exported = await auth_client.get(f"/api/paper-versions/{paper.json()['data']['id']}/export")
    assert exported.status_code == 200, exported.text
    assert exported.content[:2] == b"PK"
    inspection = inspect_exported_paper_docx(exported.content)
    assert inspection["question_count"] == 1
    assert inspection["answer_count"] == 1
    assert inspection["image_count"] >= 1
    assert inspection["has_image_url_text"] is False
    word = WordDocument(BytesIO(exported.content))
    exported_text = "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert "题干图片" in exported_text
    assert "memory://" not in exported_text
    assert "/api/storage/objects" not in exported_text


async def _question_answer(question_id: str) -> str:
    async with async_session_factory() as session:
        question = await session.get(Question, question_id)
        return question.answer


@pytest.mark.asyncio
async def test_image_candidate_publish_idempotent_and_old_chain_protections(auth_client):
    data = await _publish_image_candidate(auth_client)
    second = await auth_client.post(f"/api/question-generation-tasks/{data['task_id']}/candidates/{data['candidate']['id']}/publish")
    assert second.status_code == 200, second.text
    assert second.json()["data"]["idempotent"] is True
    assert second.json()["data"]["questionId"] == data["questionId"]
    async with async_session_factory() as session:
        question_count = await session.scalar(select(func.count()).select_from(Question).where(Question.id == data["questionId"]))
        trace_count = await session.scalar(select(func.count()).select_from(QuestionSourceTrace).where(QuestionSourceTrace.question_id == data["questionId"]))
    assert question_count == 1
    assert trace_count == 1

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404
    binary = await auth_client.post(
        f"/api/question-generation-tasks/{data['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [data["reference_id"]], "option_count": 2, "max_candidates": 20},
    )
    assert binary.status_code == 422


@pytest.mark.asyncio
async def test_image_copy_is_cleaned_when_publish_db_step_fails(auth_client, monkeypatch):
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    candidate_id = generated.json()["data"]["candidateIds"][0]
    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/approve",
        json={"comment": "ok", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text

    copied_keys: list[str] = []
    original_put = image_evidence_module.put_object

    async def recording_put(storage_key, content, content_type=None):
        copied_keys.append(storage_key)
        await original_put(storage_key, content, content_type)

    async def fail_after_copy(*args, **kwargs):
        raise RuntimeError("forced db failure after image copy")

    monkeypatch.setattr(image_evidence_module, "put_object", recording_put)
    monkeypatch.setattr(CandidatePublishService, "_create_source_traces", fail_after_copy)

    with pytest.raises(RuntimeError, match="forced db failure"):
        await auth_client.post(f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate['id']}/publish")
    assert copied_keys and copied_keys[0].startswith("question-bank/")
    with pytest.raises(FileNotFoundError):
        await get_object(copied_keys[0])
