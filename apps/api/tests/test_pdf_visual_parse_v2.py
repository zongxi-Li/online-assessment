import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.database import async_session_factory
from app.models.content import Document, DocumentVersion, ParseJob
from app.models.document_knowledge import (
    DocumentKnowledgeBlock,
    DocumentKnowledgePoint,
    DocumentParseTask,
    DocumentVisualBlock,
    SourceDocument,
)
from app.models.question import GeneratedQuestionCandidate, Question
from app.models.training import DocumentChunk
from app.services.model_providers.base import (
    ProviderCallMetadata,
    ProviderResponseError,
    VisualBlockResult,
    VisualPageResult,
)
from app.services.pdf_visual_parse_v2_service import PdfVisualParseV2Service
from app.services.visual_page_understanding_service import VisualPageUnderstandingService


def _pdf_with_visual_standard() -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 82), "A28 product trim inspection standard", fontsize=14)
    page.insert_text((72, 130), "Scatter opening check: trim has no scatter opening and edge is flat.", fontsize=12)
    page.insert_text((72, 168), "Zipper switch 5 times smooth; puller direction correct.", fontsize=12)
    content = doc.write()
    doc.close()
    return content


def _pdf_with_two_visual_pages() -> bytes:
    import fitz

    doc = fitz.open()
    for page_number in range(1, 3):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 82), f"A28 product trim inspection standard page {page_number}", fontsize=14)
        page.insert_text((72, 130), "Scatter opening check: trim has no scatter opening and edge is flat.", fontsize=12)
    content = doc.write()
    doc.close()
    return content


def _pdf_with_four_visual_pages() -> bytes:
    import fitz

    doc = fitz.open()
    for page_number in range(1, 5):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 82), f"A28 visual retry page {page_number}", fontsize=14)
        page.insert_text((72, 130), "Scatter opening check: trim has no scatter opening and edge is flat.", fontsize=12)
    content = doc.write()
    doc.close()
    return content


async def _create_task(auth_client) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"V2 {suffix}", "code": f"V2-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return workshop.json()["data"]["id"], task.json()["data"]["id"]


async def _upload_pdf(auth_client, task_id: str) -> dict:
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("visual-v2.pdf", _pdf_with_visual_standard(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    return upload.json()["data"]


async def _upload_two_page_pdf(auth_client, task_id: str) -> dict:
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("visual-v2-two-pages.pdf", _pdf_with_two_visual_pages(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    return upload.json()["data"]


async def _upload_four_page_pdf(auth_client, task_id: str) -> dict:
    upload = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents",
        files={"file": ("visual-v2-four-pages.pdf", _pdf_with_four_visual_pages(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    return upload.json()["data"]


def _success_visual_block(page):  # noqa: ANN001
    return DocumentVisualBlock(
        tenant_id=page.tenant_id,
        document_id=page.document_id,
        page_id=page.id,
        page_number=page.page_number,
        block_type="STANDARD",
        text=f"page {page.page_number} inspection standard",
        bbox_json="[0.1, 0.1, 0.9, 0.2]",
        confidence=0.9,
        related_block_ids_json="[]",
        visual_tags_json="[]",
        raw_model_output_json="{}",
        status="DETECTED",
    )


async def _wait_parse_task(auth_client, task_id: str) -> dict:
    for _ in range(40):
        response = await auth_client.get(f"/api/source-documents/parse-tasks/{task_id}")
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        if data["status"] in {"SUCCEEDED", "PARTIAL_SUCCEEDED", "FAILED", "CANCELLED"}:
            return data
        await asyncio.sleep(0.05)
    raise AssertionError(f"parse task {task_id} did not finish")


@pytest.mark.asyncio
async def test_uploaded_training_pdf_skips_legacy_parse_and_runs_v2(auth_client):
    workshop_id, task_id = await _create_task(auth_client)
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "V2 reusable PDF"},
        files={"file": ("v2-reusable.pdf", _pdf_with_visual_standard(), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    upload_data = upload.json()["data"]
    training_document = upload_data["document"]
    assert training_document["status"] == "UPLOADED"
    assert training_document["v2_compatible"] is True
    assert upload_data["v2_ready"] is True
    assert "parse_job_id" not in upload_data

    async with async_session_factory() as session:
        assert await session.scalar(
            select(func.count()).select_from(DocumentVersion).where(
                DocumentVersion.document_id == training_document["id"]
            )
        ) == 0
        assert await session.scalar(
            select(func.count()).select_from(ParseJob).where(ParseJob.document_id == training_document["id"])
        ) == 0
        assert await session.scalar(
            select(func.count()).select_from(DocumentChunk).where(
                DocumentChunk.document_id == training_document["id"]
            )
        ) == 0
        stored = await session.get(Document, training_document["id"])
        assert stored is not None and stored.storage_key

    legacy_parse = await auth_client.post(f"/api/training-documents/{training_document['id']}/parse")
    assert legacy_parse.status_code == 404

    attached = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/documents/attach-existing",
        json={"document_id": training_document["id"]},
    )
    assert attached.status_code == 200, attached.text
    source_document = attached.json()["data"]
    assert source_document["status"] == "UPLOADED"
    assert source_document["document_type"] == "PDF"
    assert source_document["metadata"]["attachedFromTrainingDocumentId"] == training_document["id"]

    parsed = await auth_client.post(
        f"/api/source-documents/{source_document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    parse_task = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert parse_task["status"] == "SUCCEEDED"
    assert parse_task["document_id"] == source_document["id"]

    non_pdf = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id},
        files={"file": ("legacy.txt", b"legacy text", "text/plain")},
    )
    assert non_pdf.status_code == 400


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_creates_visual_and_knowledge_blocks_without_questions(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    async with async_session_factory() as session:
        before_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        before_questions = await session.scalar(select(func.count()).select_from(Question))

    parsed = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    task_data = parsed.json()["data"]
    assert task_data["taskId"]
    assert task_data["document_id"] == document["id"]
    assert task_data["current_stage"] == "CREATED"

    data = await _wait_parse_task(auth_client, task_data["taskId"])
    assert data["document_id"] == document["id"]
    assert data["status"] == "SUCCEEDED"
    assert data["progress_percent"] == 100
    assert data["current_stage"] == "COMPLETED"
    assert data["total_pages"] == 1
    assert data["processed_pages"] == 1
    assert data["metadata"]["page_count"] == 1
    assert data["metadata"]["visual_block_count"] >= 2
    assert data["metadata"]["knowledge_block_count"] >= 1

    visual = await auth_client.get(f"/api/source-documents/{document['id']}/visual-blocks")
    assert visual.status_code == 200, visual.text
    visual_data = visual.json()["data"]
    assert visual_data["pages"][0]["rendered_image_url"].startswith("memory://question-generation/")
    visual_blocks = visual_data["blocks"]["items"]
    assert any(block["block_type"] == "TITLE" for block in visual_blocks)
    assert any(block["block_type"] == "STANDARD" for block in visual_blocks)
    assert all(block["page_number"] == 1 for block in visual_blocks)

    knowledge = await auth_client.get(f"/api/source-documents/{document['id']}/knowledge-blocks")
    assert knowledge.status_code == 200, knowledge.text
    knowledge_blocks = knowledge.json()["data"]["items"]
    assert knowledge_blocks
    assert all(block["status"] == "PENDING_REVIEW" for block in knowledge_blocks)
    assert all(block["source_block_ids"] for block in knowledge_blocks)
    assert all(block["page_number"] >= 1 for block in knowledge_blocks)

    async with async_session_factory() as session:
        visual_count = await session.scalar(select(func.count()).select_from(DocumentVisualBlock))
        knowledge_count = await session.scalar(select(func.count()).select_from(DocumentKnowledgeBlock))
        after_candidates = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        after_questions = await session.scalar(select(func.count()).select_from(Question))
    assert visual_count == data["metadata"]["visual_block_count"]
    assert knowledge_count == data["metadata"]["knowledge_block_count"]
    assert after_candidates == before_candidates
    assert after_questions == before_questions


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_persists_provider_failure_without_rolling_back_pages(auth_client, monkeypatch):
    class FailingVisualProvider:
        provider_name = "minimax"
        model_name = "MiniMax-M3"
        prompt_version = "test"

        async def understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
            raise ProviderResponseError(
                "MiniMax visual provider failed: ReadTimeout",
                metadata={"retry_count": 2, "provider_timeout_count": 3, "attempts": [{"error_type": "ReadTimeout"}]},
            )

    monkeypatch.setattr(
        "app.services.model_providers.provider_factory.create_visual_understanding_provider",
        lambda: FailingVisualProvider(),
    )
    monkeypatch.setattr(
        "app.services.visual_page_understanding_service.create_visual_understanding_provider",
        lambda: FailingVisualProvider(),
    )
    monkeypatch.setattr(settings, "VISUAL_MODEL_RETRY_DELAYS", [0, 0, 0])

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert data["status"] == "FAILED"
    assert data["metadata"]["page_count"] == 1
    assert data["metadata"]["visual_block_count"] == 1
    assert data["metadata"]["knowledge_block_count"] == 0
    assert data["metadata"]["success_page_count"] == 0
    assert data["metadata"]["failed_page_count"] == 1
    assert data["metadata"]["retry_count"] == 1
    assert data["metadata"]["provider_timeout_count"] == 2
    assert data["metadata"]["stored_attempts"] == 2
    assert [item["attempt"] for item in data["metadata"]["attempt_history"]] == [1, 2]

    async with async_session_factory() as session:
        visual_blocks = (
            await session.scalars(
                select(DocumentVisualBlock).where(DocumentVisualBlock.document_id == document["id"])
            )
        ).all()
        assert len(visual_blocks) == 1
        assert visual_blocks[0].status == "FAILED"
        assert "ReadTimeout" in (visual_blocks[0].summary or "")
        raw_output = json.loads(visual_blocks[0].raw_model_output_json)
        assert raw_output["metadata"]["stored_attempts"] == 2
        assert raw_output["metadata"]["retry_count"] == 1
        assert raw_output["metadata"]["provider_timeout_count"] == 2

    pages = await auth_client.get(f"/api/question-generation-tasks/{task_id}/documents/{document['id']}/pages")
    assert pages.status_code == 200, pages.text
    assert len(pages.json()["data"]) == 1


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_retries_existing_failed_page_without_force(auth_client, monkeypatch):
    calls = 0

    class FlakyVisualProvider:
        provider_name = "minimax"
        model_name = "MiniMax-M3"
        prompt_version = "test"

        async def understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ProviderResponseError(
                    "MiniMax visual provider failed: ReadTimeout",
                    metadata={"retry_count": 2, "provider_timeout_count": 3, "attempts": [{"error_type": "ReadTimeout"}]},
                )
            return VisualPageResult(
                page_index=page.page_number,
                visual_blocks=[
                    VisualBlockResult(
                        block_type="STANDARD",
                        bbox=[0.1, 0.2, 0.9, 0.3],
                        text="复核要求：剪口无散口，边位平整",
                        confidence=0.9,
                    )
                ],
                knowledge_blocks=[],
                metadata=ProviderCallMetadata(provider="minimax", model_name="MiniMax-M3", prompt_version="test"),
            )

    monkeypatch.setattr(
        "app.services.visual_page_understanding_service.create_visual_understanding_provider",
        lambda: FlakyVisualProvider(),
    )
    # This test specifically verifies a later parse task retries a persisted
    # failed page; page-level provider retries are covered below.
    monkeypatch.setattr(settings, "VISUAL_MODEL_MAX_ATTEMPTS", 1)

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    first = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert first.status_code == 200, first.text
    first_data = await _wait_parse_task(auth_client, first.json()["data"]["taskId"])
    assert first_data["status"] == "FAILED"
    assert first_data["metadata"]["failed_page_count"] == 1

    second = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert second.status_code == 200, second.text
    second_data = await _wait_parse_task(auth_client, second.json()["data"]["taskId"])
    assert calls == 2
    assert second_data["status"] == "SUCCEEDED"
    assert second_data["metadata"]["failed_page_count"] == 0
    assert second_data["metadata"]["visual_block_count"] == 1


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_respects_page_concurrency_one(auth_client, monkeypatch):
    active_calls = 0
    max_active_calls = 0

    async def fake_understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
        nonlocal active_calls, max_active_calls
        active_calls += 1
        max_active_calls = max(max_active_calls, active_calls)
        await asyncio.sleep(0.02)
        active_calls -= 1
        return [self.failure_block(page, "", "simulated page result")]

    monkeypatch.setattr(settings, "VISUAL_MODEL_PAGE_CONCURRENCY", 1)
    monkeypatch.setattr(VisualPageUnderstandingService, "understand_page", fake_understand_page)

    _, task_id = await _create_task(auth_client)
    document = await _upload_two_page_pdf(auth_client, task_id)
    parsed = await auth_client.post(
        f"/api/source-documents/{document['id']}/parse-v2",
        json={"mode": "auto", "enable_visual": True, "force_reparse": False},
    )
    assert parsed.status_code == 200, parsed.text
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert data["status"] == "FAILED"
    assert data["metadata"]["page_count"] == 2
    assert max_active_calls == 1


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_four_pages_are_strictly_serial_and_report_page_counts(auth_client, monkeypatch):
    active_calls = 0
    max_active_calls = 0
    call_order: list[int] = []

    async def fake_understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
        nonlocal active_calls, max_active_calls
        active_calls += 1
        max_active_calls = max(max_active_calls, active_calls)
        call_order.append(page.page_number)
        await asyncio.sleep(0)
        active_calls -= 1
        return [_success_visual_block(page)]

    monkeypatch.setattr(VisualPageUnderstandingService, "understand_page", fake_understand_page)
    _, task_id = await _create_task(auth_client)
    document = await _upload_four_page_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])

    assert call_order == [1, 2, 3, 4]
    assert max_active_calls == 1
    assert data["status"] == "SUCCEEDED"
    assert data["metadata"]["processed_pages"] == 4
    assert data["metadata"]["success_page_count"] == 4
    assert data["metadata"]["failed_page_count"] == 0


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_retries_429_with_visible_backoff_and_continues(auth_client, monkeypatch):
    calls: dict[int, int] = {}
    status_updates: list[dict] = []

    async def fake_understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
        calls[page.page_number] = calls.get(page.page_number, 0) + 1
        if page.page_number == 2 and calls[2] == 1:
            raise ProviderResponseError(
                "HTTP 429 RequestBurstTooFast",
                metadata={"http_status_code": 429, "provider_error_code": "RequestBurstTooFast"},
            )
        return [_success_visual_block(page)]

    from app.services.document_parse_task_service import DocumentParseTaskService

    original_update = DocumentParseTaskService.update_progress

    async def capture_update(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        status_updates.append({"stage": kwargs.get("stage"), "message": kwargs.get("message"), "metadata": kwargs.get("metadata")})
        return await original_update(self, *args, **kwargs)

    monkeypatch.setattr(settings, "VISUAL_MODEL_RETRY_DELAYS", [0, 0, 0])
    monkeypatch.setattr(VisualPageUnderstandingService, "understand_page", fake_understand_page)
    monkeypatch.setattr(DocumentParseTaskService, "update_progress", capture_update)
    _, task_id = await _create_task(auth_client)
    document = await _upload_four_page_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])

    assert calls[2] == 2
    assert calls[3] == 1 and calls[4] == 1
    assert any(update["stage"] == "RATE_LIMIT_BACKOFF" for update in status_updates)
    assert any("Minimax M3限流" in str(update["message"]) for update in status_updates)
    assert data["status"] == "SUCCEEDED"
    assert data["metadata"]["retry_count"] == 1


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_marks_429_page_failed_after_two_attempts_and_continues(auth_client, monkeypatch):
    calls: dict[int, int] = {}
    attempts: dict[int, list[tuple[int, int]]] = {}

    async def fake_understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
        calls[page.page_number] = calls.get(page.page_number, 0) + 1
        attempts.setdefault(page.page_number, []).append((attempt, max_attempts))
        if page.page_number == 2:
            raise ProviderResponseError(
                "HTTP 429",
                metadata={
                    "http_status_code": 429,
                    "retry_count": 999,
                    "attempts": [{"attempt": attempt, "error_type": "HTTPStatusError"}],
                },
            )
        return [_success_visual_block(page)]

    monkeypatch.setattr(settings, "VISUAL_MODEL_RETRY_DELAYS", [0, 0, 0])
    monkeypatch.setattr(VisualPageUnderstandingService, "understand_page", fake_understand_page)
    _, task_id = await _create_task(auth_client)
    document = await _upload_four_page_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])

    assert calls[2] == 2
    assert attempts[2] == [(1, 2), (2, 2)]
    assert calls[3] == 1 and calls[4] == 1
    assert data["status"] == "PARTIAL_SUCCEEDED"
    assert data["metadata"]["failed_page_numbers"] == [2]
    assert data["metadata"]["failed_page_count"] == 1
    visual = await auth_client.get(f"/api/source-documents/{document['id']}/visual-blocks", params={"page_number": 2})
    failed_block = visual.json()["data"]["blocks"]["items"][0]
    assert failed_block["status"] == "FAILED"
    history = failed_block["raw_model_output"]["metadata"]["attempt_history"]
    assert [item["attempt"] for item in history] == [1, 2]
    assert failed_block["raw_model_output"]["metadata"]["stored_attempts"] == 2
    assert failed_block["raw_model_output"]["metadata"]["retry_count"] == 1
    assert calls[3] == 1


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_retries_timeout_and_json_but_not_permanent_400(auth_client, monkeypatch):
    calls: dict[int, int] = {}
    observed_messages: list[str] = []

    async def fake_understand_page(self, page, *, attempt=1, max_attempts=1):  # noqa: ANN001
        calls[page.page_number] = calls.get(page.page_number, 0) + 1
        if page.page_number == 1 and calls[1] == 1:
            raise ProviderResponseError("ReadTimeout", metadata={"error_kind": "REQUEST_TIMEOUT"})
        if page.page_number == 2:
            raise ProviderResponseError("HTTP 400 invalid image", metadata={"http_status_code": 400})
        if page.page_number == 3 and calls[3] == 1:
            raise ProviderResponseError("visual provider JSON schema is invalid")
        return [_success_visual_block(page)]

    from app.services.document_parse_task_service import DocumentParseTaskService

    original_update = DocumentParseTaskService.update_progress

    async def capture_update(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        observed_messages.append(str(kwargs.get("message") or ""))
        return await original_update(self, *args, **kwargs)

    monkeypatch.setattr(settings, "VISUAL_MODEL_RETRY_DELAYS", [0, 0, 0])
    monkeypatch.setattr(VisualPageUnderstandingService, "understand_page", fake_understand_page)
    monkeypatch.setattr(DocumentParseTaskService, "update_progress", capture_update)
    _, task_id = await _create_task(auth_client)
    document = await _upload_four_page_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])

    assert calls[1] == 2
    assert calls[2] == 1
    assert calls[3] == 2
    assert calls[4] == 1
    assert any("模型请求超时" in message for message in observed_messages)
    assert any("模型输出格式异常" in message for message in observed_messages)
    assert data["status"] == "PARTIAL_SUCCEEDED"
    assert data["metadata"]["failed_page_numbers"] == [2]


@pytest.mark.asyncio
async def test_soft_deleted_source_document_cancels_without_calling_provider(auth_client, monkeypatch):
    from app.services.document_parse_task_service import DocumentParseTaskService

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    provider_called = False

    async def fail_if_parse_called(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        nonlocal provider_called
        provider_called = True
        raise AssertionError("provider orchestration must not run for a deleted document")

    monkeypatch.setattr(PdfVisualParseV2Service, "parse_document", fail_if_parse_called)
    async with async_session_factory() as session:
        parse_task = await DocumentParseTaskService().create_parse_task(
            session,
            tenant_id="test-tenant",
            document_id=document["id"],
            user_id="test-admin-id",
        )
        source_document = await session.get(SourceDocument, document["id"])
        source_document.deleted_at = datetime.now(UTC)
        await session.commit()
        parse_task_id = parse_task.id

    await DocumentParseTaskService().run_visual_parse_v2_task(
        parse_task_id,
        enable_visual=True,
        force_reparse=False,
    )

    async with async_session_factory() as session:
        cancelled = await session.get(DocumentParseTask, parse_task_id)
        assert cancelled.status == "CANCELLED"
        assert cancelled.current_stage == "CANCELLED"
        assert cancelled.error_message == "SOURCE_DOCUMENT_UNAVAILABLE"
        assert json.loads(cancelled.metadata_json)["error_code"] == "SOURCE_DOCUMENT_UNAVAILABLE"
    assert provider_called is False


@pytest.mark.asyncio
async def test_cancel_parse_task_endpoint_marks_running_task_cancelled(auth_client):
    from app.services.document_parse_task_service import DocumentParseTaskService

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    async with async_session_factory() as session:
        source_document = await session.get(SourceDocument, document["id"])
        parse_task = await DocumentParseTaskService().create_parse_task(
            session,
            tenant_id=source_document.tenant_id,
            document_id=source_document.id,
            user_id=source_document.created_by or "test-admin-id",
            metadata={"status_message": "running"},
        )
        parse_task.status = "RUNNING"
        parse_task.current_stage = "VISUAL_MODEL_REQUEST"
        parse_task.progress_percent = 48
        parse_task_id = parse_task.id
        await session.commit()

    response = await auth_client.post(f"/api/source-documents/parse-tasks/{parse_task_id}/cancel")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "CANCELLED"
    assert data["current_stage"] == "CANCELLED"
    assert data["progress_percent"] == 48
    assert data["error_message"] == "USER_CANCELLED"
    assert data["metadata"]["cancel_requested"] is True
    assert data["metadata"]["error_code"] == "USER_CANCELLED"

    async with async_session_factory() as session:
        cancelled = await session.get(DocumentParseTask, parse_task_id)
        source_document = await session.get(SourceDocument, document["id"])
        assert cancelled.status == "CANCELLED"
        assert json.loads(cancelled.metadata_json)["cancel_requested"] is True
        assert source_document.status == "CANCELLED"
        assert source_document.error_message == "USER_CANCELLED"


@pytest.mark.asyncio
async def test_cancelled_parse_task_exits_without_calling_visual_parse(auth_client, monkeypatch):
    from app.services.document_parse_task_service import DocumentParseTaskService

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parse_called = False

    async def fail_if_parse_called(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        nonlocal parse_called
        parse_called = True
        raise AssertionError("visual parse must not run after cancellation")

    monkeypatch.setattr(PdfVisualParseV2Service, "parse_document", fail_if_parse_called)
    async with async_session_factory() as session:
        source_document = await session.get(SourceDocument, document["id"])
        parse_task = await DocumentParseTaskService().create_parse_task(
            session,
            tenant_id=source_document.tenant_id,
            document_id=source_document.id,
            user_id=source_document.created_by or "test-admin-id",
        )
        parse_task.status = "CANCELLED"
        parse_task.metadata_json = json.dumps({"cancel_requested": True})
        parse_task_id = parse_task.id
        await session.commit()

    await DocumentParseTaskService().run_visual_parse_v2_task(
        parse_task_id,
        enable_visual=True,
        force_reparse=False,
    )

    async with async_session_factory() as session:
        cancelled = await session.get(DocumentParseTask, parse_task_id)
        assert cancelled.status == "CANCELLED"
        assert json.loads(cancelled.metadata_json)["error_code"] == "USER_CANCELLED"
    assert parse_called is False


@pytest.mark.asyncio
async def test_knowledge_block_can_be_confirmed_and_edited(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text
    task_data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert task_data["status"] == "SUCCEEDED"
    blocks = (await auth_client.get(f"/api/source-documents/{document['id']}/knowledge-blocks")).json()["data"]["items"]
    block = blocks[0]

    updated = await auth_client.patch(
        f"/api/knowledge-blocks/{block['id']}",
        json={
            "status": "CONFIRMED",
            "inspection_object": "A28 product trim",
            "inspection_action": "scatter opening check",
            "standard": "trim has no scatter opening and edge is flat",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["status"] == "CONFIRMED"
    assert updated.json()["data"]["inspection_object"] == "A28 product trim"

    points = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/knowledge-points",
        params={"status": "CONFIRMED", "page_size": 50},
    )
    assert points.status_code == 200, points.text
    point_items = points.json()["data"]["items"]
    assert len(point_items) == 1
    assert point_items[0]["inspection_object"] == "A28 product trim"
    assert point_items[0]["source_locator"]["knowledgeBlockId"] == block["id"]

    batch = await auth_client.post(
        f"/api/source-documents/{document['id']}/knowledge-blocks/batch-confirm",
        json={"block_ids": [block["id"]]},
    )
    assert batch.status_code == 200, batch.text
    assert batch.json()["data"]["confirmed"] == 1

    points_after_batch = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/knowledge-points",
        params={"status": "CONFIRMED", "page_size": 50},
    )
    assert points_after_batch.status_code == 200, points_after_batch.text
    assert len(points_after_batch.json()["data"]["items"]) == 1

    extracted = await auth_client.post(f"/api/question-generation-tasks/{task_id}/extract-knowledge-points")
    assert extracted.status_code == 200, extracted.text
    points_after_legacy_extract = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/knowledge-points",
        params={"status": "CONFIRMED", "page_size": 50},
    )
    assert points_after_legacy_extract.status_code == 200, points_after_legacy_extract.text
    assert [
        item["source_locator"]["knowledgeBlockId"] for item in points_after_legacy_extract.json()["data"]["items"]
    ] == [block["id"]]

    async with async_session_factory() as session:
        point = await session.scalar(
            select(DocumentKnowledgePoint).where(
                DocumentKnowledgePoint.generation_task_id == task_id,
                DocumentKnowledgePoint.deleted_at.is_(None),
            )
        )
        assert point is not None
        point.status = "DISABLED"
        point.deleted_at = datetime.now(UTC)
        await session.commit()

    restore = await auth_client.post(
        f"/api/source-documents/{document['id']}/knowledge-blocks/batch-confirm",
        json={"block_ids": [block["id"]]},
    )
    assert restore.status_code == 200, restore.text
    restored_points = await auth_client.get(
        f"/api/question-generation-tasks/{task_id}/knowledge-points",
        params={"status": "CONFIRMED", "page_size": 50},
    )
    assert restored_points.status_code == 200, restored_points.text
    restored_items = restored_points.json()["data"]["items"]
    assert len(restored_items) == 1
    assert restored_items[0]["source_locator"]["knowledgeBlockId"] == block["id"]


def test_visual_understanding_rejects_invalid_json_without_persisting_blocks():
    with pytest.raises(ValueError):
        VisualPageUnderstandingService().parse_model_output("not-json")


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_guards_old_binary_and_image_question_apis(auth_client):
    _, task_id = await _create_task(auth_client)
    binary = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-candidates",
        json={"knowledgePointIds": [], "optionCount": 2},
    )
    assert binary.status_code == 422

    old_image = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert old_image.status_code == 404


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_marks_parse_task_failed_on_exception(auth_client, monkeypatch):
    async def fail_parse_document(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ARG001
        raise RuntimeError("simulated parse failure")

    monkeypatch.setattr(PdfVisualParseV2Service, "parse_document", fail_parse_document)

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text
    task_data = await _wait_parse_task(auth_client, parsed.json()["data"]["taskId"])
    assert task_data["status"] == "FAILED"
    assert task_data["current_stage"] == "FAILED"
    assert "simulated parse failure" in task_data["error_message"]

    async with async_session_factory() as session:
        parse_task = await session.get(DocumentParseTask, task_data["taskId"])
        assert parse_task is not None
        assert parse_task.status == "FAILED"
        assert "simulated parse failure" in (parse_task.error_message or "")


@pytest.mark.asyncio
async def test_pdf_visual_parse_v2_reuses_active_task_for_same_document(auth_client):
    from app.services.document_parse_task_service import DocumentParseTaskService

    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    async with async_session_factory() as session:
        source_document = await session.get(SourceDocument, document["id"])
        active = await DocumentParseTaskService().create_parse_task(
            session,
            tenant_id=source_document.tenant_id,
            document_id=source_document.id,
            user_id=source_document.created_by or "",
        )
        active.status = "RUNNING"
        active_id = active.id
        await session.commit()

    response = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["taskId"] == active_id
    assert data["reusedActiveTask"] is True

    documents = await auth_client.get(f"/api/question-generation-tasks/{task_id}/documents")
    assert documents.status_code == 200, documents.text
    document_payload = next(item for item in documents.json()["data"] if item["id"] == document["id"])
    assert document_payload["active_parse_task"]["taskId"] == active_id
    assert document_payload["activeParseTask"]["status"] == "RUNNING"
