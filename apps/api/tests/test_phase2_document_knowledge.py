from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgePoint
from app.models.question import GeneratedQuestionCandidate


def _png_bytes() -> bytes:
    image = Image.new("RGB", (320, 180), (230, 240, 250))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _pdf_with_text_image_and_blank() -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 82), "Front lining inspection", fontsize=14)
    page.insert_text(
        (72, 120),
        "Zipper switch 5 times smooth; puller direction correct; no zipper wave.",
        fontsize=12,
    )
    page.insert_image(fitz.Rect(72, 180, 260, 290), stream=_png_bytes())
    doc.new_page(width=595, height=842)
    content = doc.write()
    doc.close()
    return content


def _docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph("后片检验：商标位置正确，缝线无断线。")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "拉链"
    table.rows[0].cells[1].text = "开关5次"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


async def _create_task(auth_client) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"Phase2 {suffix}", "code": f"P2-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop_id})
    assert task.status_code == 200, task.text
    return workshop_id, task.json()["data"]["id"]


@pytest.mark.asyncio
async def test_phase2_pdf_parse_extract_and_manual_knowledge_flow(auth_client):
    _, task_id = await _create_task(auth_client)

    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("inspection.pdf", _pdf_with_text_image_and_blank(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document = upload.json()["data"]
    assert document["document_type"] == "PDF"
    assert document["status"] == "UPLOADED"

    parsed = await auth_client.post(f"/api/question-generation-tasks/{task_id}/documents/{document['id']}/parse")
    assert parsed.status_code == 200, parsed.text
    parsed_document = parsed.json()["data"]["document"]
    assert parsed_document["status"] == "PARSED"
    assert parsed_document["page_count"] == 2

    pages = await auth_client.get(f"/api/question-generation-tasks/{task_id}/documents/{document['id']}/pages")
    assert pages.status_code == 200, pages.text
    page_items = pages.json()["data"]
    assert [page["page_number"] for page in page_items] == [1, 2]
    assert page_items[0]["parse_channel"] == "DIRECT"
    assert page_items[1]["parse_channel"] == "RENDERED"
    assert page_items[0]["rendered_image_url"].startswith("memory://question-generation/")

    page_detail = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/documents/{document['id']}/pages/{page_items[0]['id']}"
    )
    assert page_detail.status_code == 200, page_detail.text
    regions = page_detail.json()["data"]["regions"]
    assert any(region["region_type"] == "TEXT" and 0 <= region["x"] <= 1 for region in regions)
    assert any(region["region_type"] == "IMAGE" and region["image_url"].startswith("memory://") for region in regions)

    extracted = await auth_client.post(f"/api/question-generation-tasks/{task_id}/extract-knowledge-points")
    assert extracted.status_code == 200, extracted.text
    assert extracted.json()["data"]["created"] >= 4

    listing = await auth_client.get(f"/api/question-generation-tasks/{task_id}/knowledge-points", params={"page_size": 50})
    assert listing.status_code == 200, listing.text
    points = listing.json()["data"]["items"]
    texts = [point["knowledge_text"] for point in points]
    assert any("5 times" in text for text in texts)
    assert any("smooth" in text.lower() for text in texts)
    assert any("direction correct" in text.lower() for text in texts)
    assert all(point["source_text"] for point in points)
    assert all(point["source_locator"]["pageNumber"] >= 1 for point in points)

    point_id = points[0]["id"]
    updated = await auth_client.patch(
        f"/api/question-generation-tasks/{task_id}/knowledge-points/{point_id}",
        json={"category": "前内里检验", "inspection_object": "拉链", "knowledge_text": "拉链需来回开关5次"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["category"] == "前内里检验"

    confirmed = await auth_client.post(f"/api/question-generation-tasks/{task_id}/knowledge-points/{point_id}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["data"]["status"] == "CONFIRMED"
    confirmed_listing = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/knowledge-points",
        params={"status": "CONFIRMED", "page_size": 50},
    )
    assert confirmed_listing.status_code == 200, confirmed_listing.text
    assert point_id in [item["id"] for item in confirmed_listing.json()["data"]["items"]]

    disabled_id = points[1]["id"]
    disabled = await auth_client.post(f"/api/question-generation-tasks/{task_id}/knowledge-points/{disabled_id}/disable")
    assert disabled.status_code == 200
    assert disabled.json()["data"]["status"] == "DISABLED"

    split = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/knowledge-points/{point_id}/split",
        json={
            "points": [
                {"knowledge_text": "拉链需来回开关5次", "inspection_object": "拉链", "standard": "5次"},
                {"knowledge_text": "拉链开关需顺畅", "inspection_object": "拉链", "standard": "顺畅"},
            ]
        },
    )
    assert split.status_code == 200, split.text
    created = split.json()["data"]["created"]
    assert len(created) == 2
    assert all(item["source_locator"]["regionId"] for item in created)

    merge = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/knowledge-points/merge",
        json={
            "point_ids": [created[0]["id"], created[1]["id"]],
            "knowledge_text": "拉链需来回开关5次且开关顺畅",
            "inspection_object": "拉链",
            "inspection_action": "来回开关",
            "standard": "5次且顺畅",
        },
    )
    assert merge.status_code == 200, merge.text
    assert merge.json()["data"]["source_locator"]["mergedFrom"] == [created[0]["id"], created[1]["id"]]

    deleted = await auth_client.delete(f"/api/question-generation-tasks/{task_id}/knowledge-points/{created[0]['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] is True

    invalid = await auth_client.patch(
        f"/api/question-generation-tasks/{task_id}/knowledge-points/{created[1]['id']}",
        json={"status": "READY"},
    )
    assert invalid.status_code == 422

    _, other_task_id = await _create_task(auth_client)
    cross_task = await auth_client.get(f"/api/question-generation-tasks/{other_task_id}/knowledge-points/{point_id}")
    assert cross_task.status_code == 404

    candidates = await auth_client.get(f"/api/question-generation-tasks/{task_id}/candidates")
    assert candidates.status_code == 200
    assert candidates.json()["data"]["total"] == 0
    detail = await auth_client.get(f"/api/question-generation-tasks/{task_id}")
    assert detail.json()["data"]["total_candidate_count"] == 0
    async with async_session_factory() as session:
        candidate_count = len((await session.scalars(select(GeneratedQuestionCandidate))).all())
        assert candidate_count == 0


@pytest.mark.asyncio
async def test_phase2_attach_existing_training_document_to_task(auth_client):
    workshop_id, task_id = await _create_task(auth_client)
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Reusable inspection PDF", "parse_immediately": "false"},
        files={"file": ("reusable-inspection.pdf", _pdf_with_text_image_and_blank(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    training_document = upload.json()["data"]["document"]

    attached = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents/attach-existing",
        json={"document_id": training_document["id"]},
    )
    assert attached.status_code == 200, attached.text
    source_document = attached.json()["data"]
    assert source_document["original_filename"] == "reusable-inspection.pdf"
    assert source_document["status"] == "UPLOADED"

    duplicate = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents/attach-existing",
        json={"document_id": training_document["id"]},
    )
    assert duplicate.status_code == 409

    parsed = await auth_client.post(f"/api/question-generation-tasks/{task_id}/documents/{source_document['id']}/parse")
    assert parsed.status_code == 200, parsed.text
    assert parsed.json()["data"]["document"]["status"] == "PARSED"


@pytest.mark.asyncio
async def test_phase2_docx_image_and_upload_validation(auth_client, monkeypatch):
    _, task_id = await _create_task(auth_client)

    docx_upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("inspection.docx", _docx_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert docx_upload.status_code == 200, docx_upload.text
    docx_doc = docx_upload.json()["data"]
    assert docx_doc["document_type"] == "DOCX"
    docx_parse = await auth_client.post(f"/api/question-generation-tasks/{task_id}/documents/{docx_doc['id']}/parse")
    assert docx_parse.status_code == 200, docx_parse.text
    docx_pages = await auth_client.get(f"/api/question-generation-tasks/{task_id}/documents/{docx_doc['id']}/pages")
    assert docx_pages.json()["data"][0]["metadata"]["locatorType"] == "DOCX_DOCUMENT"

    image_upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("inspection.png", _png_bytes(), "image/png")},
    )
    assert image_upload.status_code == 200, image_upload.text
    image_doc = image_upload.json()["data"]
    assert image_doc["document_type"] == "IMAGE"
    image_parse = await auth_client.post(f"/api/question-generation-tasks/{task_id}/documents/{image_doc['id']}/parse")
    assert image_parse.status_code == 200, image_parse.text
    image_pages = await auth_client.get(f"/api/question-generation-tasks/{task_id}/documents/{image_doc['id']}/pages")
    assert image_pages.json()["data"][0]["parse_channel"] == "RENDERED"

    duplicate = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("inspection-copy.png", _png_bytes(), "image/png")},
    )
    assert duplicate.status_code == 409

    mismatch = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("wrong.jpg", _pdf_with_text_image_and_blank(), "image/jpeg")},
    )
    assert mismatch.status_code == 422

    empty = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 422

    import app.services.document_knowledge_service as service

    monkeypatch.setattr(service, "MAX_SOURCE_DOCUMENT_BYTES", 8)
    oversized = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("small-limit.png", _png_bytes(), "image/png")},
    )
    assert oversized.status_code == 413

    docx_extract = await auth_client.post(f"/api/question-generation-tasks/{task_id}/extract-knowledge-points")
    assert docx_extract.status_code == 200, docx_extract.text
    points = (
        await auth_client.get(
            f"/api/question-generation-tasks/{task_id}/knowledge-points",
            params={"keyword": "商标", "page": 1, "page_size": 20},
        )
    ).json()["data"]["items"]
    assert any("商标位置正确" in point["knowledge_text"] for point in points)


@pytest.mark.asyncio
async def test_phase2_requires_parsed_documents_and_valid_task_document_relation(auth_client):
    _, task_id = await _create_task(auth_client)
    _, other_task_id = await _create_task(auth_client)
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("inspection.pdf", _pdf_with_text_image_and_blank(), "application/pdf")},
    )
    document_id = upload.json()["data"]["id"]

    early_extract = await auth_client.post(f"/api/question-generation-tasks/{task_id}/extract-knowledge-points")
    assert early_extract.status_code == 409

    wrong_task_parse = await auth_client.post(
        f"/api/question-generation-tasks/{other_task_id}/documents/{document_id}/parse"
    )
    assert wrong_task_parse.status_code == 404

    async with async_session_factory() as session:
        auto_points = (
            await session.scalars(
                select(DocumentKnowledgePoint).where(DocumentKnowledgePoint.generation_task_id == task_id)
            )
        ).all()
        assert auto_points == []
