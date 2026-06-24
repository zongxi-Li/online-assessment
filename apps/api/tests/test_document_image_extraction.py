"""Stage 1 PDF embedded image extraction tests."""

from io import BytesIO

import pytest
from PIL import Image

from app.services.document_image_service import filter_image_candidate


def _png_bytes(color: tuple[int, int, int] = (220, 20, 20), size: tuple[int, int] = (240, 180)) -> bytes:
    image = Image.new("RGB", size, color)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _pdf_with_embedded_image(page_count: int = 1) -> bytes:
    import fitz

    doc = fitz.open()
    for page_number in range(1, page_count + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 82), f"2.{page_number} Inspection image", fontsize=14)
        page.insert_text((330, 150), "Check connector orientation and the locking tab before assembly.", fontsize=11)
        rect = fitz.Rect(72, 120, 312, 300)
        page.insert_image(rect, stream=_png_bytes())
    content = doc.write()
    doc.close()
    return content


def test_channel_a_filter_rejects_decorative_images():
    accepted, reason = filter_image_candidate(
        width=24,
        height=24,
        bbox=(10, 10, 28, 28),
        page_width=595,
        page_height=842,
    )
    assert accepted is False
    assert reason == "raw_dimension_too_small"

    accepted, reason = filter_image_candidate(
        width=2000,
        height=1500,
        bbox=(0, 0, 590, 838),
        page_width=595,
        page_height=842,
    )
    assert accepted is False
    assert reason == "nearly_whole_page"


@pytest.mark.asyncio
async def test_extract_pdf_embedded_images_and_keep_idempotent_assets(auth_client):
    import fitz  # noqa: F401

    workshop = await auth_client.post("/api/workshops", json={"name": "Image Stage 1", "code": "IMG-S1"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Image extraction PDF", "parse_immediately": "false"},
        files={"file": ("image-extraction.pdf", _pdf_with_embedded_image(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]

    extracted = await auth_client.post(f"/api/admin/documents/{document_id}/extract-images", json={})
    assert extracted.status_code == 200, extracted.text
    payload = extracted.json()["data"]
    assert payload["status"] == "succeeded"
    summary = payload["summary"]
    assert summary["embedded_image_count"] == 1
    assert summary["accepted_image_count"] == 1
    assert summary["pages"][0]["status"] == "SUCCEEDED"

    asset = summary["assets"][0]
    assert asset["extraction_method"] == "EMBEDDED"
    assert asset["review_status"] == "PENDING"
    assert asset["section_title"] == "2.1 Inspection image"
    assert "connector orientation" in asset["nearby_text"]
    assert asset["raw_object_key"].startswith(f"documents/{document_id}/assets/{asset['id']}/raw.")
    assert asset["context_object_key"] == f"documents/{document_id}/assets/{asset['id']}/context.png"
    assert asset["thumbnail_object_key"] == f"documents/{document_id}/assets/{asset['id']}/thumbnail.jpg"
    assert asset["raw_url"].startswith("memory://documents/")
    assert asset["context_url"].startswith("memory://documents/")
    assert asset["thumbnail_url"].startswith("memory://documents/")
    assert asset["width"] == 240
    assert asset["height"] == 180
    assert len(asset["sha256"]) == 64
    assert len(asset["perceptual_hash"]) == 16

    repeated = await auth_client.post(f"/api/admin/documents/{document_id}/extract-images", json={})
    assert repeated.status_code == 200, repeated.text
    repeated_summary = repeated.json()["data"]["summary"]
    assert repeated_summary["accepted_image_count"] == 1
    assert repeated_summary["assets"][0]["id"] == asset["id"]

    listed = await auth_client.get(f"/api/admin/documents/{document_id}/image-assets")
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["data"]) == 1


@pytest.mark.asyncio
async def test_single_page_failure_does_not_stop_other_pages(auth_client, monkeypatch):
    import app.services.document_image_service as service

    workshop = await auth_client.post("/api/workshops", json={"name": "Image Failure Isolation", "code": "IMG-FI"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Image extraction failure PDF", "parse_immediately": "false"},
        files={"file": ("image-extraction-failure.pdf", _pdf_with_embedded_image(page_count=2), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]

    original_candidate = service._candidate_from_pdf

    def flaky_candidate(pdf_doc, page, page_number, xref, rect, ref_count):
        if page_number == 1:
            raise RuntimeError("forced page failure")
        return original_candidate(pdf_doc, page, page_number, xref, rect, ref_count)

    monkeypatch.setattr(service, "_candidate_from_pdf", flaky_candidate)
    extracted = await auth_client.post(f"/api/admin/documents/{document_id}/extract-images", json={})
    assert extracted.status_code == 200, extracted.text
    pages = extracted.json()["data"]["summary"]["pages"]
    assert [page["status"] for page in pages] == ["FAILED", "SUCCEEDED"]
    assert extracted.json()["data"]["summary"]["accepted_image_count"] == 1
