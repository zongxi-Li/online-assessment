import asyncio
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage
from app.models.question import Question
from app.models.source_document_image import (
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.services.annotated_page_image_service import AnnotatedPageImageService
from app.services.image_binding_candidate_service import ImageBindingCandidateService
from app.services.image_knowledge_binding_service import ImageKnowledgeBindingService
from app.services.visual_image_binding_provider import (
    ImageKnowledgeBindingDraft,
    ImageKnowledgeBindingProviderResult,
    VisualImageBindingProvider,
)


def _jpeg_bytes(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    buffer = BytesIO()
    image = Image.new("RGB", (width, height), color)
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            pixels[x, y] = (
                (color[0] + x * 3 + y * 5) % 256,
                (color[1] + x * 7 + y * 2) % 256,
                (color[2] + x * 5 + y * 11) % 256,
            )
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def _pdf_with_images_and_standards(*, two_pairs: bool = False) -> bytes:
    import fitz

    image_a = _jpeg_bytes(240, 180, (220, 40, 40))
    image_b = _jpeg_bytes(240, 180, (40, 180, 80))
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 72), "A28 inspection image binding fixture", fontsize=14)
    page.insert_text((260, 170), "Inspection requirement: trim has no scatter opening and edge is flat.", fontsize=12)
    page.insert_image(fitz.Rect(60, 145, 220, 245), stream=image_a)
    if two_pairs:
        page.insert_text((260, 270), "Inspection requirement: zipper switch five times and stays smooth.", fontsize=12)
        page.insert_image(fitz.Rect(60, 245, 220, 345), stream=image_b)
    content = doc.write()
    doc.close()
    return content


async def _create_task(auth_client) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"BIND {suffix}", "code": f"BIND-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return workshop.json()["data"]["id"], task.json()["data"]["id"]


async def _upload_pdf(auth_client, task_id: str, *, two_pairs: bool = False) -> dict:
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("image-binding.pdf", _pdf_with_images_and_standards(two_pairs=two_pairs), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    return upload.json()["data"]


async def _wait_parse_task(auth_client, task_id: str) -> dict:
    for _ in range(60):
        response = await auth_client.get(f"/api/source-documents/parse-tasks/{task_id}")
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        if data["status"] in {"SUCCEEDED", "PARTIAL_SUCCEEDED", "FAILED", "CANCELLED"}:
            return data
        await asyncio.sleep(0.05)
    raise AssertionError(f"parse task {task_id} did not finish")


async def _parse_document(auth_client, *, two_pairs: bool = False) -> tuple[str, str, str, dict]:
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id, two_pairs=two_pairs)
    parsed = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    parse_task = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert parse_task["status"] == "SUCCEEDED"
    return task_id, document["id"], parsed.json()["data"]["taskId"], parse_task


async def _first_reference(document_id: str) -> SourceDocumentImageReference:
    async with async_session_factory() as session:
        reference = await session.scalar(
            select(SourceDocumentImageReference)
            .where(SourceDocumentImageReference.source_document_id == document_id)
            .order_by(SourceDocumentImageReference.created_at.asc())
        )
        assert reference is not None
        return reference


@pytest.mark.asyncio
async def test_annotated_page_image_contains_img_and_kb_labels(auth_client):
    _, document_id, _, _ = await _parse_document(auth_client)
    async with async_session_factory() as session:
        page = await session.scalar(select(DocumentPage).where(DocumentPage.document_id == document_id))
        assert page is not None
        candidate_result = await ImageBindingCandidateService().build_candidates(
            session,
            tenant_id=page.tenant_id,
            document_id=document_id,
        )
        candidates = candidate_result.candidates_by_page[1]
        occurrences = {
            row.id: row
            for row in (
                await session.scalars(select(SourceDocumentImageOccurrence).where(SourceDocumentImageOccurrence.source_document_id == document_id))
            ).all()
        }
        blocks = {
            row.id: row
            for row in (
                await session.scalars(select(DocumentKnowledgeBlock).where(DocumentKnowledgeBlock.document_id == document_id))
            ).all()
        }
        task = SimpleNamespace(id=page.document_id)
        annotated = await AnnotatedPageImageService().build_for_page(
            session,
            tenant_id=page.tenant_id,
            task=task,  # type: ignore[arg-type]
            page=page,
            occurrences=occurrences,
            knowledge_blocks=blocks,
            candidates=candidates,
        )
    assert annotated.content
    assert any(label.startswith("IMG_") for label in annotated.image_label_map)
    assert any(label.startswith("KB_") for label in annotated.knowledge_block_label_map)
    assert Image.open(BytesIO(annotated.content)).size == (annotated.width, annotated.height)


@pytest.mark.asyncio
async def test_visual_model_binding_writes_reference_and_parse_metadata(auth_client):
    _, document_id, _, parse_task = await _parse_document(auth_client)
    assert parse_task["metadata"]["image_binding_status"] == "SUCCEEDED"
    assert parse_task["metadata"]["image_reference_count"] >= 1
    async with async_session_factory() as session:
        reference_count = await session.scalar(
            select(func.count()).select_from(SourceDocumentImageReference).where(SourceDocumentImageReference.source_document_id == document_id)
        )
        question_count = await session.scalar(select(func.count()).select_from(Question))
    assert reference_count >= 1
    assert question_count == 0

    listed = await auth_client.get(f"/api/source-documents/{document_id}/image-knowledge-bindings")
    assert listed.status_code == 200, listed.text
    item = listed.json()["data"]["items"][0]
    assert item["imageUrl"].startswith("memory://question-generation/")
    assert item["reviewStatus"] == "PENDING_REVIEW"
    assert item["bindingMethod"] == "VISUAL_MODEL_ANNOTATED_PAGE"

    knowledge = await auth_client.get(f"/api/source-documents/{document_id}/knowledge-blocks", params={"has_image": True})
    assert knowledge.status_code == 200, knowledge.text
    blocks = knowledge.json()["data"]["items"]
    assert blocks
    assert blocks[0]["relatedImages"]


@pytest.mark.asyncio
async def test_model_nonexistent_label_is_rejected(auth_client, monkeypatch):
    async def invalid_bind(self, *, annotated_image, page_number, candidate_pairs):  # noqa: ANN001, ARG001
        return ImageKnowledgeBindingProviderResult(
            bindings=[
                ImageKnowledgeBindingDraft(
                    knowledge_block_label="KB_999",
                    image_label="IMG_1",
                    relation_type="INSPECTION_OBJECT_IMAGE",
                    confidence=0.9,
                    reason="bad label",
                )
            ],
            metadata={"provider": "test"},
        )

    monkeypatch.setattr(VisualImageBindingProvider, "bind_page", invalid_bind)
    _, document_id, _, _ = await _parse_document(auth_client)
    response = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/run", json={"force": True})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["invalidModelBindingCount"] >= 1
    assert data["referenceCount"] == 0


def test_model_pair_outside_candidates_is_rejected_by_strong_validation():
    service = ImageKnowledgeBindingService()
    annotated = SimpleNamespace(
        knowledge_block_label_map={"KB_1": {"knowledge_block_id": "kb1", "page_number": 1}},
        image_label_map={
            "IMG_1": {"image_occurrence_id": "occ1", "page_number": 1},
            "IMG_2": {"image_occurrence_id": "occ2", "page_number": 1},
        },
    )
    candidate = SimpleNamespace()
    binding = ImageKnowledgeBindingDraft(
        knowledge_block_label="KB_1",
        image_label="IMG_2",
        relation_type="INSPECTION_OBJECT_IMAGE",
        confidence=0.9,
        reason="outside candidate pair",
    )
    assert service._validate_binding(  # noqa: SLF001
        binding,
        annotated=annotated,
        candidate_by_label_pair={("KB_1", "IMG_1"): candidate},
        page_number=1,
    ) is None


def test_cross_page_binding_is_rejected_by_strong_validation():
    service = ImageKnowledgeBindingService()
    annotated = SimpleNamespace(
        knowledge_block_label_map={"KB_1": {"knowledge_block_id": "kb1", "page_number": 1}},
        image_label_map={"IMG_1": {"image_occurrence_id": "occ1", "page_number": 2}},
    )
    candidate = SimpleNamespace()
    binding = ImageKnowledgeBindingDraft(
        knowledge_block_label="KB_1",
        image_label="IMG_1",
        relation_type="INSPECTION_OBJECT_IMAGE",
        confidence=0.9,
        reason="cross page",
    )
    assert service._validate_binding(  # noqa: SLF001
        binding,
        annotated=annotated,
        candidate_by_label_pair={("KB_1", "IMG_1"): candidate},
        page_number=1,
    ) is None


@pytest.mark.asyncio
async def test_low_confidence_binding_is_rejected(auth_client, monkeypatch):
    async def low_confidence_bind(self, *, annotated_image, page_number, candidate_pairs):  # noqa: ANN001, ARG001
        return ImageKnowledgeBindingProviderResult(
            bindings=[
                ImageKnowledgeBindingDraft(
                    knowledge_block_label="KB_1",
                    image_label="IMG_1",
                    relation_type="INSPECTION_OBJECT_IMAGE",
                    confidence=0.2,
                    reason="too weak",
                )
            ],
            metadata={"provider": "test"},
        )

    monkeypatch.setattr(VisualImageBindingProvider, "bind_page", low_confidence_bind)
    _, document_id, _, _ = await _parse_document(auth_client)
    response = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/run", json={"force": True})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["modelRejectedCount"] >= 1
    assert data["referenceCount"] == 0


@pytest.mark.asyncio
async def test_force_false_idempotent_and_force_true_keeps_manual(auth_client):
    _, document_id, _, _ = await _parse_document(auth_client, two_pairs=True)
    first_count = (
        await auth_client.get(f"/api/source-documents/{document_id}/image-knowledge-bindings")
    ).json()["data"]["total"]
    second = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/run", json={})
    assert second.status_code == 200, second.text
    assert second.json()["data"]["imageBindingStatus"] == "SKIPPED_EXISTING"
    assert second.json()["data"]["referenceCount"] == first_count

    listed = await auth_client.get(f"/api/source-documents/{document_id}/image-knowledge-bindings")
    reference = listed.json()["data"]["items"][0]
    manual = await auth_client.post(
        f"/api/source-documents/{document_id}/knowledge-blocks/{reference['knowledgeBlockId']}/image-references",
        json={
            "image_asset_id": reference["imageAssetId"],
            "image_occurrence_id": reference["imageOccurrenceId"],
            "relation_type": "INSPECTION_OBJECT_IMAGE",
        },
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["data"]["bindingMethod"] == "MANUAL"
    assert manual.json()["data"]["reviewStatus"] == "CONFIRMED"

    rerun = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/run", json={"force": True})
    assert rerun.status_code == 200, rerun.text
    after = await auth_client.get(f"/api/source-documents/{document_id}/image-knowledge-bindings")
    methods = {item["bindingMethod"] for item in after.json()["data"]["items"]}
    assert "MANUAL" in methods


@pytest.mark.asyncio
async def test_confirm_reject_and_manual_binding_apis(auth_client):
    _, document_id, _, _ = await _parse_document(auth_client)
    reference = await _first_reference(document_id)

    confirm = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/{reference.id}/confirm")
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["data"]["reviewStatus"] == "CONFIRMED"

    reject = await auth_client.post(f"/api/source-documents/{document_id}/image-knowledge-bindings/{reference.id}/reject")
    assert reject.status_code == 200, reject.text
    assert reject.json()["data"]["reviewStatus"] == "REJECTED"

    manual = await auth_client.post(
        f"/api/source-documents/{document_id}/knowledge-blocks/{reference.knowledge_block_id}/image-references",
        json={
            "image_asset_id": reference.image_asset_id,
            "image_occurrence_id": reference.image_occurrence_id,
            "relation_type": "INSPECTION_OBJECT_IMAGE",
        },
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["data"]["reviewStatus"] == "CONFIRMED"
    assert manual.json()["data"]["bindingMethod"] == "MANUAL"


@pytest.mark.asyncio
async def test_old_image_api_still_404_and_option_count_two_rejected(auth_client):
    _, task_id = await _create_task(auth_client)
    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404

    rejected = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": ["missing"], "question_types": ["single_choice"], "option_count": 2, "max_candidates": 1},
    )
    assert rejected.status_code == 422
