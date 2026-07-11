import json
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, SourceDocument
from app.models.operations import PaperQuestion
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask, QuestionVersion
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.services.storage_service import put_object


def _sample_jpeg_bytes() -> bytes:
    image = Image.new("RGB", (240, 180), (230, 240, 250))
    output = BytesIO()
    image.save(output, format="JPEG")
    return output.getvalue()


async def _create_task(auth_client) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"IMG-CAND {suffix}", "code": f"IMG-CAND-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return workshop.json()["data"]["id"], task.json()["data"]["id"]


async def _seed_image_candidate_fixture(
    auth_client,
    *,
    reference_status: str = "CONFIRMED",
    block_status: str = "CONFIRMED",
    distractor_count: int = 3,
) -> dict[str, str]:
    _, task_id = await _create_task(auth_client)
    async with async_session_factory() as session:
        task = await session.get(QuestionGenerationTask, task_id)
        assert task is not None
        tenant_id = task.tenant_id
        document_id = str(uuid4())
        page_id = str(uuid4())
        asset_id = str(uuid4())
        occurrence_id = str(uuid4())
        reference_id = str(uuid4())
        storage_key = f"question-generation/{tenant_id}/{task_id}/documents/{document_id}/embedded-images/test.jpg"
        await put_object(storage_key, _sample_jpeg_bytes(), "image/jpeg")
        document = SourceDocument(
            id=document_id,
            tenant_id=tenant_id,
            generation_task_id=task_id,
            original_filename="image-candidate.pdf",
            storage_key=f"question-generation/{tenant_id}/{task_id}/documents/{document_id}/source.pdf",
            mime_type="application/pdf",
            file_size=100,
            checksum=uuid4().hex,
            document_type="PDF",
            status="V2_PARSED",
            page_count=1,
            created_by="test-admin-id",
        )
        page = DocumentPage(
            id=page_id,
            tenant_id=tenant_id,
            document_id=document_id,
            page_number=1,
            width=600,
            height=800,
            parse_status="SUCCEEDED",
        )
        target_block = DocumentKnowledgeBlock(
            id=str(uuid4()),
            tenant_id=tenant_id,
            document_id=document_id,
            page_id=page_id,
            page_number=1,
            source_block_ids_json=json.dumps(["vb-target"]),
            knowledge_type="inspection_requirement",
            inspection_object="A28剪口部位",
            inspection_action="成品检视",
            standard="剪口无散口，边位平整",
            acceptance_criteria="剪口无散口，边位平整",
            source_text="剪口部位成品检视时，应无散口，边位平整。",
            bbox_json=json.dumps([0.45, 0.2, 0.9, 0.35]),
            status=block_status,
            quality_status="PASS",
            created_by="test-admin-id",
        )
        blocks = [target_block]
        standards = [
            "拉链开合顺畅，无卡顿",
            "线迹顺直完整，无跳针",
            "表面洁净平整，无污渍",
            "商标位置端正，粘贴牢固",
        ]
        for index, standard in enumerate(standards[:distractor_count]):
            blocks.append(
                DocumentKnowledgeBlock(
                    id=str(uuid4()),
                    tenant_id=tenant_id,
                    document_id=document_id,
                    page_id=page_id,
                    page_number=1,
                    source_block_ids_json=json.dumps([f"vb-distractor-{index}"]),
                    knowledge_type="inspection_requirement",
                    inspection_object=f"A28部位{index}",
                    inspection_action="成品检视",
                    standard=standard,
                    acceptance_criteria=standard,
                    source_text=f"{standard}。",
                    bbox_json=json.dumps([0.45, 0.35 + index * 0.08, 0.9, 0.42 + index * 0.08]),
                    status="CONFIRMED",
                    quality_status="PASS",
                    created_by="test-admin-id",
                )
            )
        asset = SourceDocumentImageAsset(
            id=asset_id,
            tenant_id=tenant_id,
            source_document_id=document_id,
            generation_task_id=task_id,
            sha256=uuid4().hex + uuid4().hex,
            storage_key=storage_key,
            mime_type="image/jpeg",
            file_ext="jpg",
            width=240,
            height=180,
            file_size=12000,
            source_xref=10,
            image_index=1,
            review_status="PENDING_REVIEW",
        )
        occurrence = SourceDocumentImageOccurrence(
            id=occurrence_id,
            tenant_id=tenant_id,
            source_document_id=document_id,
            generation_task_id=task_id,
            image_asset_id=asset_id,
            page_id=page_id,
            page_number=1,
            xref=10,
            bbox_pdf_json=json.dumps([60, 120, 220, 260]),
            bbox_norm_json=json.dumps([0.1, 0.15, 0.36, 0.32]),
            display_order=1,
            confidence=1.0,
        )
        reference = SourceDocumentImageReference(
            id=reference_id,
            tenant_id=tenant_id,
            source_document_id=document_id,
            generation_task_id=task_id,
            image_asset_id=asset_id,
            image_occurrence_id=occurrence_id,
            knowledge_block_id=target_block.id,
            relation_type="INSPECTION_OBJECT_IMAGE",
            confidence=0.86,
            binding_method="MANUAL",
            review_status=reference_status,
            reason="manual confirmed binding",
        )
        session.add_all([document, page, *blocks, asset, occurrence, reference])
        await session.commit()
    return {
        "task_id": task_id,
        "document_id": document_id,
        "block_id": target_block.id,
        "asset_id": asset_id,
        "occurrence_id": occurrence_id,
        "reference_id": reference_id,
        "storage_key": storage_key,
    }


@pytest.mark.asyncio
async def test_generate_image_candidates_from_confirmed_binding_writes_only_candidates(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    async with async_session_factory() as session:
        before_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        before_questions = await session.scalar(select(func.count()).select_from(Question))
        before_versions = await session.scalar(select(func.count()).select_from(QuestionVersion))
        before_paper_questions = await session.scalar(select(func.count()).select_from(PaperQuestion))

    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "image_reference_ids": [fixture["reference_id"]],
            "option_count": 4,
            "max_candidates": 20,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generatedCount"] == 1
    assert data["candidateIds"]

    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    assert listed.status_code == 200, listed.text
    candidate = listed.json()["data"]["items"][0]
    assert candidate["question_type"] == "single_choice"
    assert candidate["model_metadata"]["imageQuestionMode"] == "IMAGE_TO_TEXT"
    assert candidate["model_metadata"]["source"] == "source_document_image_references"
    assert candidate["status"] == "PENDING_REVIEW"
    assert candidate["validation_status"] == "PASSED"
    assert len(candidate["options"]) == 4
    assert len(candidate["correct_answers"]) == 1
    evidence = candidate["source_evidence"][0]
    assert evidence["sourceImageReferenceId"] == fixture["reference_id"]
    assert evidence["sourceImageAssetId"] == fixture["asset_id"]
    assert evidence["sourceImageOccurrenceId"] == fixture["occurrence_id"]
    assert evidence["imageStorageKey"] == fixture["storage_key"]
    assert evidence["pageNumber"] == 1
    assert evidence["bboxNorm"]
    assert evidence["standard"] == "剪口无散口，边位平整"
    assert candidate["image_preview"]["image_url"].startswith("memory://question-generation/")

    async with async_session_factory() as session:
        after_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        after_questions = await session.scalar(select(func.count()).select_from(Question))
        after_versions = await session.scalar(select(func.count()).select_from(QuestionVersion))
        after_paper_questions = await session.scalar(select(func.count()).select_from(PaperQuestion))
    assert after_candidates == before_candidates + 1
    assert after_questions == before_questions
    assert after_versions == before_versions
    assert after_paper_questions == before_paper_questions


@pytest.mark.asyncio
async def test_text_candidate_does_not_hide_image_candidate_for_same_knowledge_block(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)

    text_response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [fixture["block_id"]],
            "question_types": ["single_choice"],
            "option_count": 4,
            "max_candidates": 1,
        },
    )
    assert text_response.status_code == 200, text_response.text
    assert len(text_response.json()["data"]["created"]) == 1

    image_response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "knowledge_block_ids": [fixture["block_id"]],
            "image_reference_ids": [fixture["reference_id"]],
            "option_count": 4,
            "max_candidates": 1,
        },
    )
    assert image_response.status_code == 200, image_response.text
    assert image_response.json()["data"]["generatedCount"] == 1

    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert len(items) == 2
    assert sum(item["model_metadata"].get("imageQuestionMode") == "IMAGE_TO_TEXT" for item in items) == 1


@pytest.mark.asyncio
async def test_generate_image_candidates_rejects_binary_and_old_image_api(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 2, "max_candidates": 20},
    )
    assert response.status_code == 422

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_status", ["PENDING_REVIEW", "REJECTED"])
async def test_generate_image_candidates_skips_unconfirmed_references(auth_client, reference_status):
    fixture = await _seed_image_candidate_fixture(auth_client, reference_status=reference_status)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generatedCount"] == 0
    assert data["skippedUnconfirmedReference"] == 1
    async with async_session_factory() as session:
        assert (await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))) == 0


@pytest.mark.asyncio
async def test_generate_image_candidates_requires_confirmed_knowledge_block(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client, block_status="PENDING_REVIEW")
    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["generatedCount"] == 0
    async with async_session_factory() as session:
        assert (await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))) == 0


@pytest.mark.asyncio
async def test_generate_image_candidates_skips_insufficient_distractors_and_duplicates(auth_client):
    insufficient = await _seed_image_candidate_fixture(auth_client, distractor_count=2)
    skipped = await auth_client.post(
        f"/api/question-generation-tasks/{insufficient['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [insufficient["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["data"]["generatedCount"] == 0
    assert skipped.json()["data"]["skippedInsufficientDistractors"] == 1

    fixture = await _seed_image_candidate_fixture(auth_client)
    first = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert first.status_code == 200, first.text
    assert first.json()["data"]["generatedCount"] == 1
    second = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]["generatedCount"] == 0
    assert second.json()["data"]["skippedDuplicate"] == 1


@pytest.mark.asyncio
async def test_generate_image_candidates_cross_task_reference_is_not_used(auth_client):
    fixture_a = await _seed_image_candidate_fixture(auth_client)
    fixture_b = await _seed_image_candidate_fixture(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture_b['task_id']}/generate-image-candidates-from-assets",
        json={"image_reference_ids": [fixture_a["reference_id"]], "option_count": 4, "max_candidates": 20},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generatedCount"] == 0
    assert data["skippedInvalidReference"] == 1
