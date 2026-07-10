"""IMAGE_TO_TEXT formal question evidence and preview helpers."""

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, Question, QuestionSourceTrace, QuestionVersion
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.services.storage_service import get_object, presigned_get_object, put_object

logger = logging.getLogger(__name__)

IMAGE_TO_TEXT = "IMAGE_TO_TEXT"


def json_loads(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _value(data: dict[str, Any] | None, *keys: str) -> Any:
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return None


def _clean_id(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return json_loads(value, [])
    return []


def _contains_url(value: Any) -> bool:
    if isinstance(value, str):
        return "://" in value or value.startswith("/api/storage/objects?")
    if isinstance(value, dict):
        return any(_contains_url(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_url(item) for item in value)
    return False


class QuestionImageEvidenceService:
    def is_image_to_text_candidate(self, candidate: GeneratedQuestionCandidate) -> bool:
        metadata = json_loads(candidate.model_metadata, {})
        evidence = json_loads(candidate.source_evidence, [])
        meta_mode = _value(metadata, "imageQuestionMode", "image_question_mode")
        evidence_mode = next(
            (
                _value(item, "imageQuestionMode", "image_question_mode")
                for item in evidence
                if _value(item, "imageQuestionMode", "image_question_mode")
            ),
            None,
        )
        return (
            str(candidate.question_type or "").lower() == "single_choice"
            and (meta_mode == IMAGE_TO_TEXT or evidence_mode == IMAGE_TO_TEXT)
        )

    def extract_candidate_image_evidence(self, candidate: GeneratedQuestionCandidate) -> dict[str, Any] | None:
        metadata = json_loads(candidate.model_metadata, {})
        evidence_items = json_loads(candidate.source_evidence, [])
        image_item = next(
            (
                item
                for item in evidence_items
                if _value(item, "imageStorageKey", "image_storage_key")
                and (
                    _value(item, "imageQuestionMode", "image_question_mode") == IMAGE_TO_TEXT
                    or _value(metadata, "imageQuestionMode", "image_question_mode") == IMAGE_TO_TEXT
                )
            ),
            None,
        )
        if not image_item:
            return None
        return {
            "imageQuestionMode": IMAGE_TO_TEXT,
            "sourceImageReferenceId": _clean_id(
                _value(image_item, "sourceImageReferenceId", "source_image_reference_id")
                or _value(metadata, "sourceImageReferenceId", "source_image_reference_id")
            ),
            "sourceImageAssetId": _clean_id(
                _value(image_item, "sourceImageAssetId", "source_image_asset_id")
                or _value(metadata, "sourceImageAssetId", "source_image_asset_id")
            ),
            "sourceImageOccurrenceId": _clean_id(
                _value(image_item, "sourceImageOccurrenceId", "source_image_occurrence_id")
                or _value(metadata, "sourceImageOccurrenceId", "source_image_occurrence_id")
            ),
            "sourceKnowledgeBlockId": _clean_id(
                _value(image_item, "sourceKnowledgeBlockId", "source_knowledge_block_id", "knowledgeBlockId")
                or _value(metadata, "sourceKnowledgeBlockId", "source_knowledge_block_id")
            ),
            "sourceDocumentId": _clean_id(
                _value(image_item, "sourceDocumentId", "source_document_id")
                or _value(metadata, "sourceDocumentId", "source_document_id")
            ),
            "sourceStorageKey": _value(image_item, "imageStorageKey", "image_storage_key"),
            "mimeType": _value(image_item, "imageMimeType", "image_mime_type"),
            "pageNumber": _value(image_item, "pageNumber", "page_number", "sourcePage"),
            "bboxNorm": _json_list(_value(image_item, "bboxNorm", "bbox_norm")),
            "sourceText": _value(image_item, "sourceText", "source_text"),
            "inspectionObject": _value(image_item, "inspectionObject", "inspection_object"),
            "inspectionAction": _value(image_item, "inspectionAction", "inspection_action"),
            "standard": _value(image_item, "standard"),
            "acceptanceCriteria": _value(image_item, "acceptanceCriteria", "acceptance_criteria"),
            "bindingConfidence": _value(image_item, "bindingConfidence", "binding_confidence"),
            "bindingReason": _value(image_item, "bindingReason", "binding_reason"),
            "relationType": _value(image_item, "relationType", "relation_type"),
            "sourceBlockIds": _json_list(_value(image_item, "sourceBlockIds", "source_block_ids")),
        }

    async def copy_image_for_question_version(
        self,
        db: AsyncSession,
        *,
        candidate: GeneratedQuestionCandidate,
        question: Question,
        question_version: QuestionVersion,
        task_id: str,
        tenant_id: str,
    ) -> dict[str, Any] | None:
        evidence = self.extract_candidate_image_evidence(candidate)
        if not evidence:
            return None
        source_key = str(evidence.get("sourceStorageKey") or "").strip()
        if not source_key:
            raise HTTPException(status_code=422, detail="图片候选题缺少 imageStorageKey")
        reference_id = evidence.get("sourceImageReferenceId")
        asset_id = evidence.get("sourceImageAssetId")
        occurrence_id = evidence.get("sourceImageOccurrenceId")
        block_id = evidence.get("sourceKnowledgeBlockId")
        if not all([reference_id, asset_id, occurrence_id, block_id]):
            raise HTTPException(status_code=422, detail="图片候选题缺少完整图片来源证据")

        row = await db.execute(
            select(SourceDocumentImageReference, SourceDocumentImageAsset, SourceDocumentImageOccurrence, DocumentKnowledgeBlock, SourceDocument)
            .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageReference.image_asset_id)
            .join(SourceDocumentImageOccurrence, SourceDocumentImageOccurrence.id == SourceDocumentImageReference.image_occurrence_id)
            .join(DocumentKnowledgeBlock, DocumentKnowledgeBlock.id == SourceDocumentImageReference.knowledge_block_id)
            .join(SourceDocument, SourceDocument.id == SourceDocumentImageReference.source_document_id)
            .where(
                SourceDocumentImageReference.id == reference_id,
                SourceDocumentImageReference.tenant_id == tenant_id,
                SourceDocumentImageReference.generation_task_id == task_id,
                SourceDocumentImageReference.review_status == "CONFIRMED",
                SourceDocumentImageReference.image_asset_id == asset_id,
                SourceDocumentImageReference.image_occurrence_id == occurrence_id,
                SourceDocumentImageReference.knowledge_block_id == block_id,
                SourceDocumentImageAsset.id == asset_id,
                SourceDocumentImageAsset.tenant_id == tenant_id,
                SourceDocumentImageAsset.generation_task_id == task_id,
                SourceDocumentImageOccurrence.id == occurrence_id,
                SourceDocumentImageOccurrence.tenant_id == tenant_id,
                SourceDocumentImageOccurrence.generation_task_id == task_id,
                DocumentKnowledgeBlock.id == block_id,
                DocumentKnowledgeBlock.tenant_id == tenant_id,
                DocumentKnowledgeBlock.status == "CONFIRMED",
                SourceDocument.generation_task_id == task_id,
                SourceDocument.tenant_id == tenant_id,
                SourceDocument.deleted_at.is_(None),
            )
        )
        bundle = row.first()
        if not bundle:
            raise HTTPException(status_code=422, detail="图片候选题来源图片或知识块未确认，不能发布")
        reference, asset, occurrence, block, source_document = bundle
        if asset.storage_key != source_key:
            raise HTTPException(status_code=422, detail="图片候选题 imageStorageKey 与图片资产不一致")
        content = await get_object(asset.storage_key)
        digest = hashlib.sha256(content).hexdigest()
        ext = (asset.file_ext or Path(asset.storage_key).suffix.lstrip(".") or "bin").lower()
        if ext in {"jpeg"}:
            ext = "jpg"
        formal_key = (
            f"question-bank/{tenant_id}/questions/{question.id}/versions/{question_version.id}/media/{digest}.{ext}"
        )
        await put_object(formal_key, content, asset.mime_type)
        bbox_norm = _json_list(occurrence.bbox_norm_json) or evidence.get("bboxNorm") or []
        page_number = occurrence.page_number or evidence.get("pageNumber")
        return {
            "storageKey": formal_key,
            "mimeType": asset.mime_type,
            "sha256": digest,
            "sourceImageReferenceId": reference.id,
            "sourceImageAssetId": asset.id,
            "sourceImageOccurrenceId": occurrence.id,
            "sourceKnowledgeBlockId": block.id,
            "sourceDocumentId": source_document.id,
            "pageNumber": page_number,
            "bboxNorm": bbox_norm,
            "bindingConfidence": reference.confidence,
            "bindingReason": reference.reason,
            "relationType": reference.relation_type,
            "standard": block.standard or evidence.get("standard"),
            "inspectionObject": block.inspection_object or evidence.get("inspectionObject"),
            "inspectionAction": block.inspection_action or evidence.get("inspectionAction"),
            "sourceText": block.source_text or evidence.get("sourceText"),
            "sourceBlockIds": _json_list(block.source_block_ids_json) or evidence.get("sourceBlockIds") or [],
            "sourceStorageKey": asset.storage_key,
            "copied": True,
        }

    def build_image_trace_payload(self, question_image: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        evidence = {
            "sourceType": "DOCUMENT_AI_IMAGE",
            "imageQuestionMode": IMAGE_TO_TEXT,
            "questionImage": {
                "storageKey": question_image["storageKey"],
                "mimeType": question_image.get("mimeType"),
                "sha256": question_image.get("sha256"),
                "sourceImageReferenceId": question_image.get("sourceImageReferenceId"),
                "sourceImageAssetId": question_image.get("sourceImageAssetId"),
                "sourceImageOccurrenceId": question_image.get("sourceImageOccurrenceId"),
                "sourceKnowledgeBlockId": question_image.get("sourceKnowledgeBlockId"),
                "sourceDocumentId": question_image.get("sourceDocumentId"),
                "pageNumber": question_image.get("pageNumber"),
                "bboxNorm": question_image.get("bboxNorm") or [],
                "bindingConfidence": question_image.get("bindingConfidence"),
                "bindingReason": question_image.get("bindingReason"),
                "relationType": question_image.get("relationType"),
                "standard": question_image.get("standard"),
                "inspectionObject": question_image.get("inspectionObject"),
                "inspectionAction": question_image.get("inspectionAction"),
            },
        }
        locator = {
            "sourceDocumentId": question_image.get("sourceDocumentId"),
            "pageNumber": question_image.get("pageNumber"),
            "bboxNorm": question_image.get("bboxNorm") or [],
            "sourceKnowledgeBlockId": question_image.get("sourceKnowledgeBlockId"),
            "sourceImageReferenceId": question_image.get("sourceImageReferenceId"),
        }
        return evidence, locator

    async def build_question_image_preview(self, image_evidence: dict[str, Any] | None) -> dict[str, Any] | None:
        question_image = self.extract_question_image(image_evidence)
        if not question_image:
            return None
        storage_key = question_image.get("storageKey") or question_image.get("storage_key")
        if not storage_key:
            return None
        try:
            image_url = await presigned_get_object(str(storage_key))
        except Exception as exc:  # noqa: BLE001
            logger.warning("failed to build question image preview for %s: %s", storage_key, exc)
            return {
                "storage_key": storage_key,
                "storageKey": storage_key,
                "image_question_mode": IMAGE_TO_TEXT,
                "imageQuestionMode": IMAGE_TO_TEXT,
                "warning": "IMAGE_PREVIEW_UNAVAILABLE",
            }
        preview = {
            "image_url": image_url,
            "imageUrl": image_url,
            "storage_key": storage_key,
            "storageKey": storage_key,
            "image_question_mode": IMAGE_TO_TEXT,
            "imageQuestionMode": IMAGE_TO_TEXT,
            "mime_type": question_image.get("mimeType") or question_image.get("mime_type"),
            "mimeType": question_image.get("mimeType") or question_image.get("mime_type"),
            "page_number": question_image.get("pageNumber") or question_image.get("page_number"),
            "pageNumber": question_image.get("pageNumber") or question_image.get("page_number"),
            "bbox_norm": question_image.get("bboxNorm") or question_image.get("bbox_norm") or [],
            "bboxNorm": question_image.get("bboxNorm") or question_image.get("bbox_norm") or [],
        }
        return preview

    def extract_question_image(self, image_evidence: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(image_evidence, dict):
            return None
        if image_evidence.get("imageQuestionMode") == IMAGE_TO_TEXT and isinstance(image_evidence.get("questionImage"), dict):
            return image_evidence["questionImage"]
        if image_evidence.get("image_question_mode") == IMAGE_TO_TEXT and isinstance(image_evidence.get("question_image"), dict):
            return image_evidence["question_image"]
        return None

    async def image_evidence_for_question(
        self,
        db: AsyncSession,
        question_id: str,
        *,
        question_version_id: str | None = None,
        tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        query = select(QuestionSourceTrace).where(QuestionSourceTrace.question_id == question_id)
        if tenant_id:
            query = query.where(QuestionSourceTrace.tenant_id == tenant_id)
        if question_version_id:
            query = query.where(QuestionSourceTrace.question_version_id == question_version_id)
        rows = (await db.scalars(query.order_by(QuestionSourceTrace.created_at.desc()))).all()
        for row in rows:
            snapshot = json_loads(row.evidence_snapshot_json, {})
            if self.extract_question_image(snapshot):
                return snapshot
        if question_version_id:
            return await self.image_evidence_for_question(db, question_id, tenant_id=tenant_id)
        return None

    async def add_preview_to_question_payload(self, db: AsyncSession, payload: dict[str, Any], *, tenant_id: str | None = None) -> dict[str, Any]:
        evidence = await self.image_evidence_for_question(
            db,
            str(payload.get("id") or payload.get("question_id") or ""),
            tenant_id=tenant_id,
        )
        preview = await self.build_question_image_preview(evidence)
        if preview:
            payload["image_preview"] = preview
            payload["imagePreview"] = preview
            payload["source_image_url"] = preview.get("image_url")
            payload["sourceImageUrl"] = preview.get("image_url")
        return payload

    async def add_preview_to_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        preview = await self.build_question_image_preview({"imageQuestionMode": IMAGE_TO_TEXT, "questionImage": snapshot.get("question_image")})
        if preview:
            snapshot["image_preview"] = preview
            snapshot["imagePreview"] = preview
            snapshot["source_image_url"] = preview.get("image_url")
            snapshot["sourceImageUrl"] = preview.get("image_url")
        return snapshot

    def snapshot_image_fields(self, image_evidence: dict[str, Any] | None) -> dict[str, Any]:
        question_image = self.extract_question_image(image_evidence)
        if not question_image:
            return {}
        storage_key = question_image.get("storageKey") or question_image.get("storage_key")
        if not storage_key:
            return {}
        snapshot = {
            "image_question_mode": IMAGE_TO_TEXT,
            "imageQuestionMode": IMAGE_TO_TEXT,
            "question_image": {
                "storage_key": storage_key,
                "storageKey": storage_key,
                "mime_type": question_image.get("mimeType") or question_image.get("mime_type"),
                "mimeType": question_image.get("mimeType") or question_image.get("mime_type"),
                "page_number": question_image.get("pageNumber") or question_image.get("page_number"),
                "pageNumber": question_image.get("pageNumber") or question_image.get("page_number"),
                "bbox_norm": question_image.get("bboxNorm") or question_image.get("bbox_norm") or [],
                "bboxNorm": question_image.get("bboxNorm") or question_image.get("bbox_norm") or [],
                "source_image_reference_id": question_image.get("sourceImageReferenceId"),
                "sourceImageReferenceId": question_image.get("sourceImageReferenceId"),
                "source_image_asset_id": question_image.get("sourceImageAssetId"),
                "sourceImageAssetId": question_image.get("sourceImageAssetId"),
                "source_image_occurrence_id": question_image.get("sourceImageOccurrenceId"),
                "sourceImageOccurrenceId": question_image.get("sourceImageOccurrenceId"),
                "source_knowledge_block_id": question_image.get("sourceKnowledgeBlockId"),
                "sourceKnowledgeBlockId": question_image.get("sourceKnowledgeBlockId"),
            },
        }
        if _contains_url(snapshot):
            raise HTTPException(status_code=500, detail="试卷快照不能保存临时图片 URL")
        return snapshot


question_image_evidence_service = QuestionImageEvidenceService()
