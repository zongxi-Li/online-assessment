
import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock
from app.services.knowledge_block_cleaning_service import KnowledgeBlockCleaningService, json_loads
from tests.test_pdf_visual_parse_v2 import _create_task, _upload_pdf


@pytest.mark.asyncio
async def test_knowledge_block_cleaning_filters_noise_and_preserves_source_blocks(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text

    async with async_session_factory() as session:
        page = await session.scalar(select(DocumentPage).where(DocumentPage.document_id == document["id"]))
        visual = DocumentVisualBlock(
            tenant_id="test-tenant",
            document_id=document["id"],
            page_id=page.id,
            page_number=1,
            block_type="FOOTER",
            text="第 1 页",
            bbox_json="[0,800,595,842]",
            status="DETECTED",
        )
        session.add(visual)
        await session.flush()
        noise = DocumentKnowledgeBlock(
            tenant_id="test-tenant",
            document_id=document["id"],
            page_id=page.id,
            page_number=1,
            source_block_ids_json=f'["{visual.id}"]',
            knowledge_type="NOISE",
            source_text="第 1 页",
            status="PENDING_REVIEW",
        )
        session.add(noise)
        await session.commit()

    cleaned = await auth_client.post(f"/api/source-documents/{document['id']}/knowledge-blocks/clean", json={})
    assert cleaned.status_code == 200, cleaned.text

    blocks = (await auth_client.get(f"/api/source-documents/{document['id']}/knowledge-blocks")).json()["data"]["items"]
    noise_block = next(block for block in blocks if block["source_text"] == "第 1 页")
    assert noise_block["status"] == "DISABLED"
    assert noise_block["quality_status"] == "FAILED"
    assert any(issue["code"] == "NOISE_BLOCK" for issue in noise_block["quality_issues"])
    assert noise_block["source_block_ids"]
    assert noise_block["page_number"] == 1


@pytest.mark.asyncio
async def test_knowledge_block_cleaning_deduplicates_and_marks_missing_standard(auth_client):
    _, task_id = await _create_task(auth_client)
    document = await _upload_pdf(auth_client, task_id)
    parsed = await auth_client.post(f"/api/source-documents/{document['id']}/parse-v2", json={})
    assert parsed.status_code == 200, parsed.text

    async with async_session_factory() as session:
        page = await session.scalar(select(DocumentPage).where(DocumentPage.document_id == document["id"]))
        visual = DocumentVisualBlock(
            tenant_id="test-tenant",
            document_id=document["id"],
            page_id=page.id,
            page_number=1,
            block_type="STANDARD",
            text="袋口检查：袋口平整",
            bbox_json="[10,10,200,80]",
            status="DETECTED",
        )
        session.add(visual)
        await session.flush()
        for index in range(2):
            session.add(
                DocumentKnowledgeBlock(
                    tenant_id="test-tenant",
                    document_id=document["id"],
                    page_id=page.id,
                    page_number=1,
                    source_block_ids_json=f'["{visual.id}"]',
                    knowledge_type="INSPECTION_STANDARD",
                    inspection_object="袋口",
                    inspection_action="袋口检查",
                    standard="袋口平整",
                    source_text="袋口检查：袋口平整",
                    status="PENDING_REVIEW",
                    metadata_json=f'{{"index": {index}}}',
                )
            )
        missing = DocumentKnowledgeBlock(
            tenant_id="test-tenant",
            document_id=document["id"],
            page_id=page.id,
            page_number=1,
            source_block_ids_json=f'["{visual.id}"]',
            knowledge_type="UNKNOWN",
            inspection_object="",
            inspection_action="",
            standard="",
            source_text="检查",
            status="PENDING_REVIEW",
        )
        session.add(missing)
        await session.commit()

    async with async_session_factory() as session:
        result = await KnowledgeBlockCleaningService().clean_document(
            session,
            tenant_id="test-tenant",
            document_id=document["id"],
            user_id="test-admin-id",
        )
        await session.commit()
        assert result["disabled"] >= 1
        rows = (await session.scalars(select(DocumentKnowledgeBlock).where(DocumentKnowledgeBlock.document_id == document["id"]))).all()

    duplicates = [row for row in rows if row.source_text == "袋口检查：袋口平整"]
    assert any(row.status == "DISABLED" and row.quality_status == "FAILED" for row in duplicates)
    assert all(json_loads(row.source_block_ids_json, []) for row in duplicates)
    missing_rows = [row for row in rows if row.source_text == "检查"]
    assert missing_rows[0].quality_status in {"FAILED", "WARNING"}
