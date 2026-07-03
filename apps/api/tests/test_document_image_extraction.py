"""Stage 1 PDF embedded image extraction tests."""

import json
import zipfile
from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.core.security import hash_password
from app.database import async_session_factory
from app.models.identity import User
from app.models.platform import AuditLog
from app.services.document_image_service import filter_image_candidate
from app.services.image_question_service import (
    _normalize_options,
    _payload_or_fallback,
    validate_image_question_payload,
)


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


def _scan_page_png(text: str = "Connector orientation check before assembly") -> bytes:
    image = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(image)
    try:
        font_title = ImageFont.truetype("DejaVuSans.ttf", 52)
        font_body = ImageFont.truetype("DejaVuSans.ttf", 42)
    except OSError:
        font_title = ImageFont.load_default()
        font_body = ImageFont.load_default()
    draw.text((120, 120), "Inspection photo", fill="black", font=font_title)
    draw.rectangle((180, 340, 940, 980), outline="black", width=8, fill=(230, 238, 246))
    draw.rectangle((350, 520, 760, 760), outline=(20, 80, 150), width=10, fill=(180, 210, 240))
    draw.text((120, 1120), text, fill="black", font=font_body)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _mixed_channel_pdf() -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 82), "1. Standard embedded image", fontsize=14)
    page.insert_text((330, 150), "Check connector orientation and the locking tab before assembly.", fontsize=11)
    page.insert_image(fitz.Rect(72, 120, 312, 300), stream=_png_bytes())

    scanned = doc.new_page(width=595, height=842)
    scanned.insert_image(scanned.rect, stream=_scan_page_png())

    doc.new_page(width=595, height=842)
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


@pytest.mark.asyncio
async def test_channel_b_routes_scanned_and_mixed_pdf(auth_client):
    health = await auth_client.get("/api/admin/documents/layout-worker/health")
    assert health.status_code == 200, health.text
    assert health.json()["data"]["mode"] == "cpu-fallback"

    workshop = await auth_client.post("/api/workshops", json={"name": "Image Channel B", "code": "IMG-B"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Mixed channel PDF", "parse_immediately": "false"},
        files={"file": ("mixed-channel.pdf", _mixed_channel_pdf(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]

    extracted = await auth_client.post(f"/api/admin/documents/{document_id}/extract-images", json={})
    assert extracted.status_code == 200, extracted.text
    summary = extracted.json()["data"]["summary"]
    assert summary["route_counts"] == {"CHANNEL_A": 1, "CHANNEL_B": 1, "EMPTY": 1, "FAILED": 0}
    routes = [page["route"] for page in summary["pages"]]
    statuses = [page["status"] for page in summary["pages"]]
    assert routes == ["CHANNEL_A", "CHANNEL_B", "EMPTY"]
    assert statuses == ["SUCCEEDED", "SUCCEEDED", "EMPTY"]

    assets = summary["assets"]
    assert [asset["extraction_method"] for asset in assets] == ["EMBEDDED", "LAYOUT_DETECTION"]
    layout_asset = assets[1]
    assert layout_asset["raw_object_key"].endswith("/raw.jpg")
    assert layout_asset["context_object_key"].endswith("/context.png")
    assert layout_asset["thumbnail_object_key"].endswith("/thumbnail.jpg")
    assert layout_asset["width"] > 80
    assert layout_asset["height"] > 80
    assert layout_asset["detection_confidence"] > 0
    metadata = layout_asset["model_metadata"]
    assert metadata["route"] == "CHANNEL_B"
    assert metadata["layout_box"]["label"] == "IMAGE"
    assert metadata["page_render_object_key"] == f"documents/{document_id}/pages/page_2.png"

    approved = await auth_client.post(f"/api/admin/documents/image-assets/{layout_asset['id']}/approve")
    assert approved.status_code == 200, approved.text
    generated = await auth_client.post(
        "/api/admin/image-questions/generate",
        json={"asset_id": layout_asset["id"], "difficulty": "easy", "score": 1},
    )
    assert generated.status_code == 200, generated.text
    assert generated.json()["data"]["question"]["source_image_asset_id"] == layout_asset["id"]


@pytest.mark.asyncio
async def test_image_extraction_rejects_broken_and_oversized_pdf(auth_client, monkeypatch):
    from app.config import settings

    workshop = await auth_client.post("/api/workshops", json={"name": "Image Guard", "code": "IMG-GUARD"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    broken_upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Broken PDF", "parse_immediately": "false"},
        files={"file": ("broken.pdf", b"not a pdf", "application/pdf")},
    )
    assert broken_upload.status_code == 422
    assert "有效的 PDF" in broken_upload.text

    monkeypatch.setattr(settings, "DOCUMENT_IMAGE_MAX_PAGES", 1)
    large_upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "Too many pages", "parse_immediately": "false"},
        files={"file": ("too-many-pages.pdf", _pdf_with_embedded_image(page_count=2), "application/pdf")},
    )
    assert large_upload.status_code == 200, large_upload.text
    large_id = large_upload.json()["data"]["document"]["id"]
    limited = await auth_client.post(f"/api/admin/documents/{large_id}/extract-images", json={})
    assert limited.status_code == 413


async def _login(client, username: str, password: str) -> str:
    response = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


async def _prepare_extracted_document(auth_client, code: str = "IMG-RV") -> tuple[str, str, str]:
    workshop = await auth_client.post("/api/workshops", json={"name": f"Image Review {code}", "code": code})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": f"Review PDF {code}", "parse_immediately": "false"},
        files={"file": (f"review-{code}.pdf", _pdf_with_embedded_image(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]
    extracted = await auth_client.post(f"/api/admin/documents/{document_id}/extract-images", json={})
    assert extracted.status_code == 200, extracted.text
    asset_id = extracted.json()["data"]["summary"]["assets"][0]["id"]
    return workshop_id, document_id, asset_id


@pytest.mark.asyncio
async def test_review_workspace_asset_actions_and_manual_crop(auth_client):
    _, document_id, asset_id = await _prepare_extracted_document(auth_client)

    preview = await auth_client.get(f"/api/admin/documents/{document_id}/pages/1/preview")
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["url"].startswith("memory://documents/")
    assert preview_data["pdf_width"] > 0
    assert preview_data["pixel_width"] > 0

    updated = await auth_client.patch(
        f"/api/admin/documents/image-assets/{asset_id}",
        json={"section_title": "Connector inspection", "nearby_text": "Confirm orientation and lock."},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["section_title"] == "Connector inspection"
    assert updated.json()["data"]["nearby_text"] == "Confirm orientation and lock."

    approved = await auth_client.post(f"/api/admin/documents/image-assets/{asset_id}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["review_status"] == "APPROVED"
    rebuilt = await auth_client.post(f"/api/admin/documents/image-assets/{asset_id}/rebuild")
    assert rebuilt.status_code == 200, rebuilt.text

    invalid_crop = await auth_client.post(
        f"/api/admin/documents/{document_id}/image-assets/manual-crop",
        json={"page_number": 1, "bbox": {"x": 0.9, "y": 0.1, "width": 0.2, "height": 0.2}},
    )
    assert invalid_crop.status_code == 422
    manual = await auth_client.post(
        f"/api/admin/documents/{document_id}/image-assets/manual-crop",
        json={
            "page_number": 1,
            "bbox": {"x": 0.12, "y": 0.14, "width": 0.36, "height": 0.26},
            "section_title": "Manual crop",
            "nearby_text": "Manual evidence text.",
        },
    )
    assert manual.status_code == 200, manual.text
    manual_asset = manual.json()["data"]
    assert manual_asset["extraction_method"] == "MANUAL_CROP"
    assert manual_asset["review_status"] == "PENDING"
    assert manual_asset["raw_object_key"].endswith("/raw.png")

    rejected = await auth_client.post(f"/api/admin/documents/image-assets/{manual_asset['id']}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["review_status"] == "REJECTED"
    deleted = await auth_client.delete(f"/api/admin/documents/image-assets/{manual_asset['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["review_status"] == "DELETED"

    async with async_session_factory() as db:
        actions = (
            await db.scalars(
                select(AuditLog.action).where(
                    AuditLog.resource_type == "document_image_asset",
                    AuditLog.action.in_(
                        ["update_metadata", "approve", "rebuild_derivatives", "manual_crop", "reject", "delete"]
                    ),
                )
            )
        ).all()
    assert {"update_metadata", "approve", "rebuild_derivatives", "manual_crop", "reject", "delete"} <= set(actions)


@pytest.mark.asyncio
async def test_review_workspace_permissions(auth_client):
    admin_header = auth_client.headers["Authorization"]
    workshop_id, document_id, _ = await _prepare_extracted_document(auth_client, code="IMG-ACL")

    async with async_session_factory() as db:
        worker = User(
            id="image-review-worker",
            tenant_id="test-tenant",
            username="image-review-worker",
            display_name="Image Review Worker",
            hashed_password=hash_password("Worker123!"),
            user_type="worker",
            role_code="WORKER",
            permissions='["exam.participate"]',
            status="ACTIVE",
        )
        db.add(worker)
        await db.commit()
    worker_token = await _login(auth_client, "image-review-worker", "Worker123!")
    auth_client.headers["Authorization"] = f"Bearer {worker_token}"
    assert (await auth_client.get(f"/api/admin/documents/{document_id}/image-assets")).status_code == 403

    auth_client.headers["Authorization"] = admin_header
    other = await auth_client.post("/api/workshops", json={"name": "Other Image Review", "code": "IMG-OTHER"})
    other_workshop_id = other.json()["data"]["id"]
    invited = await auth_client.post(
        "/api/admin/invitations/workshop-admin",
        json={"phone": "13900008888", "workshopIds": [other_workshop_id], "expiresInHours": 12},
    )
    assert invited.status_code == 200, invited.text
    registered = await auth_client.post(
        "/api/auth/invitation-register",
        json={
            "invitationCode": invited.json()["data"]["invitation_code"],
            "username": "image-review-manager",
            "phone": "13900008888",
            "password": "Manager123!",
            "confirmPassword": "Manager123!",
        },
    )
    assert registered.status_code == 200, registered.text
    manager_token = await _login(auth_client, "image-review-manager", "Manager123!")
    auth_client.headers["Authorization"] = f"Bearer {manager_token}"
    cross_scope = await auth_client.get(f"/api/admin/documents/{document_id}/image-assets")
    assert cross_scope.status_code == 403

    auth_client.headers["Authorization"] = admin_header
    assert workshop_id != other_workshop_id


def test_image_question_payload_validation_rejects_invalid_single_choice():
    class Asset:
        nearby_text = "Confirm orientation and lock before assembly."
        section_title = "Connector inspection"

    invalid = {
        "stem": "Which option is correct?",
        "question_type": "SINGLE_CHOICE",
        "options": [{"key": "A", "content": "Valid option"}],
        "correct_answer": "B",
        "analysis": "Because of evidence.",
        "evidence": "not traceable",
    }
    with pytest.raises(ValueError):
        validate_image_question_payload(invalid, asset=Asset())


def test_image_question_payload_falls_back_when_ai_returns_non_json():
    class Asset:
        nearby_text = "2.手带眼转缝位一圈不跳针，无线头。检验要求 1功能，2受力，3部件，4外观。"
        section_title = "内页围"

    payload, used_fallback = _payload_or_fallback(
        "I can answer this, but not as JSON.",
        asset=Asset(),
        difficulty="medium",
        instruction=None,
    )
    normalized = validate_image_question_payload(payload, asset=Asset())

    assert used_fallback is True
    assert normalized["question_type"] == "single_choice"
    assert normalized["answer"]["selected_keys"] == ["A"]
    option_text = " ".join(option["content"] for option in normalized["options"])
    assert "2." not in option_text
    assert "资料无关" not in option_text
    assert "仅用于装饰" not in option_text
    assert "未提供任何相关" not in option_text
    assert "手带眼" in normalized["evidence"]


def test_image_question_option_cleanup_strips_source_marker_but_keeps_numeric_value():
    options = _normalize_options(
        [
            {"key": "A", "content": "2.手带眼转缝位一圈不跳针，无线头。"},
            {"key": "B", "content": "1.0以上视力"},
        ]
    )

    assert options[0]["content"] == "手带眼转缝位一圈不跳针，无线头"
    assert options[1]["content"] == "1.0以上视力"


def test_image_question_payload_repairs_generic_distractors():
    class Asset:
        nearby_text = "2.手带眼转缝位一圈不跳针，无线头。检验要求 1功能，2受力，3部件，4外观。"
        section_title = "内页围"

    normalized = validate_image_question_payload(
        {
            "stem": "根据图片，内页围的检验要求是什么？",
            "question_type": "SINGLE_CHOICE",
            "options": [
                {"key": "A", "content": "2.手带眼转缝位一圈不跳针，无线头。"},
                {"key": "B", "content": "该内容与上传资料无关，可以忽略。"},
                {"key": "C", "content": "图片内容仅用于装饰，不包含检验信息。"},
                {"key": "D", "content": "资料未提供任何相关操作要求。"},
            ],
            "correct_answer": "A",
            "analysis": "依据图片周边文字可知。",
            "evidence": "2.手带眼转缝位一圈不跳针，无线头。",
        },
        asset=Asset(),
    )
    option_text = " ".join(option["content"] for option in normalized["options"])
    assert normalized["options"][0]["content"].startswith("手带眼")
    assert "资料无关" not in option_text
    assert "仅用于装饰" not in option_text
    assert "未提供任何相关" not in option_text


@pytest.mark.asyncio
async def test_generate_paper_with_image_questions_reports_missing_published_questions(auth_client):
    workshop_id, document_id, _ = await _prepare_extracted_document(auth_client, code="IMG-NO-PUBLISHED")
    parsed = await auth_client.post(f"/api/training-documents/{document_id}/parse")
    assert parsed.status_code == 200, parsed.text

    response = await auth_client.post(
        "/api/ai/questions/generate-from-documents",
        json={
            "document_ids": [document_id],
            "workshop_id": workshop_id,
            "paper_name": "Missing published image question paper",
            "question_types": [
                {"question_type": "image_single_choice", "source": "image", "count": 1, "score": 2, "difficulty": "medium"}
            ],
            "passing_score": 1,
        },
    )

    assert response.status_code == 409, response.text
    assert "已发布图片题数量不足" in response.json()["detail"]


@pytest.mark.asyncio
async def test_generate_image_question_requires_approved_asset_and_keeps_snapshot(auth_client):
    workshop_id, document_id, asset_id = await _prepare_extracted_document(auth_client, code="IMG-QA")

    rejected = await auth_client.post(
        "/api/admin/image-questions/generate",
        json={"asset_id": asset_id, "difficulty": "medium", "score": 2, "role": "SYSTEM_ADMIN"},
    )
    assert rejected.status_code == 422

    not_approved = await auth_client.post(
        "/api/admin/image-questions/generate",
        json={"asset_id": asset_id, "difficulty": "medium", "score": 2},
    )
    assert not_approved.status_code == 409

    approved = await auth_client.post(f"/api/admin/documents/image-assets/{asset_id}/approve")
    assert approved.status_code == 200, approved.text

    generated = await auth_client.post(
        "/api/admin/image-questions/generate",
        json={
            "asset_id": asset_id,
            "difficulty": "medium",
            "score": 2,
            "instruction": "围绕装配前锁扣方向确认出题。",
        },
    )
    assert generated.status_code == 200, generated.text
    data = generated.json()["data"]
    question = data["question"]
    assert question["question_type"] == "single_choice"
    assert question["status"] == "draft"
    assert question["source_image_asset_id"] == asset_id
    assert question["source_image_url"].startswith("memory://documents/")
    assert question["source_context_image_url"].startswith("memory://documents/")
    assert question["generation_provider"] == "mock"
    assert question["generation_prompt_version"] == "image-question-v2"
    assert len(question["options"]) >= 2
    assert [option["key"] for option in question["options"] if option.get("is_correct")] == ["A"]
    assert json.loads(question["answer"])["selected_keys"] == ["A"]

    published = await auth_client.post(f"/api/admin/image-questions/{question['id']}/publish", json={})
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "published"

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "Image question paper",
            "workshop_id": workshop_id,
            "passing_score": 1,
            "questions": [{"question_id": question["id"], "score": 2, "sort_order": 1}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_detail = paper.json()["data"]
    snapshot = paper_detail["questions"][0]["snapshot"]
    assert snapshot["source_image_asset_id"] == asset_id
    assert snapshot["source_image_object_key"]
    assert snapshot["source_context_image_object_key"]
    assert snapshot["source_quote"]

    parsed = await auth_client.post(f"/api/training-documents/{document_id}/parse")
    assert parsed.status_code == 200, parsed.text
    generated_paper = await auth_client.post(
        "/api/ai/questions/generate-from-documents",
        json={
            "document_ids": [document_id],
            "workshop_id": workshop_id,
            "paper_name": "Image question generated paper",
            "question_types": [
                {"question_type": "image_single_choice", "source": "image", "count": 1, "score": 2, "difficulty": "medium"}
            ],
            "passing_score": 1,
        },
    )
    assert generated_paper.status_code == 200, generated_paper.text
    generated_detail = await auth_client.get(f"/api/paper-versions/{generated_paper.json()['data']['paper_version_id']}")
    assert generated_detail.status_code == 200, generated_detail.text
    generated_item = generated_detail.json()["data"]["questions"][0]
    assert generated_item["section_name"] == "image_single_choice"
    generated_snapshot = generated_item["snapshot"]
    assert generated_snapshot["source_image_asset_id"] == asset_id
    assert generated_snapshot["source_image_object_key"]
    assert generated_snapshot["source_image_url"].startswith("memory://documents/")

    exported = await auth_client.get(f"/api/paper-versions/{generated_paper.json()['data']['paper_version_id']}/export")
    assert exported.status_code == 200, exported.text
    with zipfile.ZipFile(BytesIO(exported.content)) as package:
        media_files = [name for name in package.namelist() if name.startswith("word/media/")]
    assert media_files
