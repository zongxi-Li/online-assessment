import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.question import Question
from app.models.source_document_image import SourceDocumentImageAsset, SourceDocumentImageOccurrence
from app.services.storage_service import get_object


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


def _pdf_with_embedded_images() -> bytes:
    import fitz

    large = _jpeg_bytes(240, 180, (220, 40, 40))
    small = _jpeg_bytes(40, 40, (40, 40, 220))
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 72), "A28 image extraction fixture", fontsize=14)
    xref = page.insert_image(fitz.Rect(80, 120, 260, 260), stream=large)
    page.insert_image(fitz.Rect(300, 120, 480, 260), xref=xref)
    page.insert_image(fitz.Rect(80, 320, 120, 360), stream=small)
    content = doc.write()
    doc.close()
    return content


async def _create_task(auth_client) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"IMG {suffix}", "code": f"IMG-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return workshop.json()["data"]["id"], task.json()["data"]["id"]


async def _upload_pdf(auth_client, task_id: str) -> dict:
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("embedded-images.pdf", _pdf_with_embedded_images(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    return upload.json()["data"]


@pytest.mark.asyncio
async def test_extract_source_document_image_assets_and_occurrences(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)

    response = await auth_client.post(f"/api/source-documents/{document['id']}/image-assets/extract", json={})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["documentId"] == document["id"]
    assert data["imageAssetCount"] == 1
    assert data["imageOccurrenceCount"] == 2
    assert data["skippedSmallImageCount"] >= 1

    async with async_session_factory() as session:
        asset = await session.scalar(
            select(SourceDocumentImageAsset).where(SourceDocumentImageAsset.source_document_id == document["id"])
        )
        assert asset is not None
        assert asset.storage_key.startswith(f"question-generation/{asset.tenant_id}/{task_id}/documents/{document['id']}/embedded-images/")
        assert await get_object(asset.storage_key)
        occurrences = (
            await session.scalars(
                select(SourceDocumentImageOccurrence)
                .where(SourceDocumentImageOccurrence.image_asset_id == asset.id)
                .order_by(SourceDocumentImageOccurrence.display_order.asc())
            )
        ).all()
        assert len(occurrences) == 2
        assert all(item.page_number == 1 for item in occurrences)
        assert all(item.bbox_pdf_json for item in occurrences)
        assert all(item.bbox_norm_json for item in occurrences)

    listed = await auth_client.get(f"/api/source-documents/{document['id']}/image-assets")
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["imageUrl"].startswith("memory://question-generation/")
    assert len(items[0]["occurrences"]) == 2
    assert items[0]["occurrences"][0]["bbox_pdf"]
    assert items[0]["occurrences"][0]["bbox_norm"]

    page_filtered = await auth_client.get(f"/api/source-documents/{document['id']}/image-assets", params={"page_number": 1})
    assert page_filtered.status_code == 200, page_filtered.text
    assert page_filtered.json()["data"]["total"] == 1

    duplicate = await auth_client.post(f"/api/source-documents/{document['id']}/image-assets/extract", json={})
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["data"]["embeddedImageExtractionStatus"] == "SKIPPED_EXISTING"
    assert duplicate.json()["data"]["imageAssetCount"] == 1
    assert duplicate.json()["data"]["imageOccurrenceCount"] == 2


@pytest.mark.asyncio
async def test_parse_v2_records_embedded_image_metadata_and_does_not_write_questions(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    async with async_session_factory() as session:
        before_questions = await session.scalar(select(func.count()).select_from(Question))

    parsed = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    parse_task = parsed.json()["data"]

    finished = None
    for _ in range(40):
        poll = await auth_client.get(f"/api/source-documents/parse-tasks/{parse_task['taskId']}")
        assert poll.status_code == 200, poll.text
        finished = poll.json()["data"]
        if finished["status"] in {"SUCCEEDED", "PARTIAL_SUCCEEDED", "FAILED", "CANCELLED"}:
            break
        await asyncio.sleep(0.05)
    assert finished is not None
    assert finished["status"] == "SUCCEEDED"
    assert finished["metadata"]["image_asset_count"] == 1
    assert finished["metadata"]["image_occurrence_count"] == 2
    assert finished["metadata"]["embedded_image_extraction_status"] in {"SUCCEEDED", "SKIPPED_EXISTING"}

    async with async_session_factory() as session:
        after_questions = await session.scalar(select(func.count()).select_from(Question))
    assert after_questions == before_questions


@pytest.mark.asyncio
async def test_old_image_question_api_still_missing_and_option_count_two_rejected(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404

    rejected = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": ["missing"], "question_types": ["single_choice"], "option_count": 2, "max_candidates": 1},
    )
    assert rejected.status_code == 422
