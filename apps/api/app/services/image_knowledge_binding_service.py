"""Orchestrate V2 source image to knowledge block references."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, SourceDocument
from app.models.question import QuestionGenerationTask
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.services.annotated_page_image_service import AnnotatedPageImageService
from app.services.image_binding_candidate_service import ImageBindingCandidate, ImageBindingCandidateService, json_loads
from app.services.storage_service import presigned_get_object
from app.services.visual_image_binding_provider import (
    ALLOWED_RELATION_TYPES,
    ImageKnowledgeBindingDraft,
    VisualImageBindingProvider,
)


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


AUTO_BINDING_METHODS = {"AUTO_BBOX", "VISUAL_MODEL_ANNOTATED_PAGE"}


class ImageKnowledgeBindingService:
    """Create reviewable bindings between V2 images and knowledge blocks."""

    def __init__(self) -> None:
        self.candidate_service = ImageBindingCandidateService()
        self.annotated_image_service = AnnotatedPageImageService()
        self.provider = VisualImageBindingProvider()

    async def bind_for_document(
        self,
        db: AsyncSession,
        document: SourceDocument,
        task: QuestionGenerationTask,
        *,
        force: bool = False,
        mode: str | None = None,
    ) -> dict[str, Any]:
        if document.tenant_id != task.tenant_id or document.generation_task_id != task.id:
            raise ValueError("source document does not belong to generation task")
        binding_mode = (mode or settings.IMAGE_BINDING_MODE or "VISUAL_MODEL_ANNOTATED_PAGE").upper()
        if binding_mode not in {"VISUAL_MODEL_ANNOTATED_PAGE", "AUTO_BBOX"}:
            raise ValueError("unsupported image binding mode")

        existing_count = await self._reference_count(db, document)
        if existing_count and not force:
            return await self._existing_summary(db, document, status="SKIPPED_EXISTING", mode=binding_mode)
        if force:
            await self._clear_auto_references(db, document)

        candidate_result = await self.candidate_service.build_candidates(
            db,
            tenant_id=document.tenant_id,
            document_id=document.id,
        )
        stats: dict[str, Any] = {
            "documentId": document.id,
            "document_id": document.id,
            "knowledge_block_count": candidate_result.knowledge_block_count,
            "knowledgeBlockCount": candidate_result.knowledge_block_count,
            "image_occurrence_count": candidate_result.image_occurrence_count,
            "imageOccurrenceCount": candidate_result.image_occurrence_count,
            "candidate_pair_count": candidate_result.candidate_pair_count,
            "candidatePairCount": candidate_result.candidate_pair_count,
            "page_binding_request_count": 0,
            "pageBindingRequestCount": 0,
            "reference_count": 0,
            "referenceCount": 0,
            "model_rejected_count": 0,
            "modelRejectedCount": 0,
            "invalid_model_binding_count": 0,
            "invalidModelBindingCount": 0,
            "high_confidence_count": 0,
            "highConfidenceCount": 0,
            "skipped_without_bbox_count": candidate_result.skipped_without_bbox_count,
            "skippedWithoutBboxCount": candidate_result.skipped_without_bbox_count,
            "skipped_without_image_count": candidate_result.skipped_without_image_count,
            "skippedWithoutImageCount": candidate_result.skipped_without_image_count,
            "image_binding_mode": binding_mode,
            "imageBindingMode": binding_mode,
            "image_binding_status": "SUCCEEDED",
            "imageBindingStatus": "SUCCEEDED",
        }
        if candidate_result.image_occurrence_count == 0:
            stats["image_binding_status"] = "SKIPPED_NO_IMAGES"
            stats["imageBindingStatus"] = "SKIPPED_NO_IMAGES"
            return stats
        if candidate_result.knowledge_block_count == 0:
            stats["image_binding_status"] = "SKIPPED_NO_KNOWLEDGE_BLOCKS"
            stats["imageBindingStatus"] = "SKIPPED_NO_KNOWLEDGE_BLOCKS"
            return stats

        if binding_mode == "AUTO_BBOX":
            await self._bind_auto_bbox(db, document, task, candidate_result.candidates_by_page, stats)
        else:
            await self._bind_visual_model(db, document, task, candidate_result.candidates_by_page, stats)
        await db.flush()
        return stats

    async def list_references(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        page_number: int | None = None,
        review_status: str | None = None,
        knowledge_block_id: str | None = None,
        image_asset_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = (
            select(SourceDocumentImageReference, SourceDocumentImageAsset, SourceDocumentImageOccurrence, DocumentKnowledgeBlock)
            .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageReference.image_asset_id)
            .join(SourceDocumentImageOccurrence, SourceDocumentImageOccurrence.id == SourceDocumentImageReference.image_occurrence_id)
            .join(DocumentKnowledgeBlock, DocumentKnowledgeBlock.id == SourceDocumentImageReference.knowledge_block_id)
            .where(
                SourceDocumentImageReference.tenant_id == tenant_id,
                SourceDocumentImageReference.source_document_id == document_id,
            )
        )
        if page_number is not None:
            query = query.where(SourceDocumentImageOccurrence.page_number == page_number)
        if review_status:
            query = query.where(SourceDocumentImageReference.review_status == review_status.upper())
        if knowledge_block_id:
            query = query.where(SourceDocumentImageReference.knowledge_block_id == knowledge_block_id)
        if image_asset_id:
            query = query.where(SourceDocumentImageReference.image_asset_id == image_asset_id)
        rows = (
            await db.execute(
                query.order_by(
                    SourceDocumentImageOccurrence.page_number.asc(),
                    SourceDocumentImageOccurrence.display_order.asc(),
                    SourceDocumentImageReference.created_at.asc(),
                )
            )
        ).all()
        return [await self.reference_out(reference, asset, occurrence, block) for reference, asset, occurrence, block in rows]

    async def related_images_by_knowledge_block(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        knowledge_block_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        if not knowledge_block_ids:
            return {}
        rows = (
            await db.execute(
                select(SourceDocumentImageReference, SourceDocumentImageAsset, SourceDocumentImageOccurrence)
                .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageReference.image_asset_id)
                .join(SourceDocumentImageOccurrence, SourceDocumentImageOccurrence.id == SourceDocumentImageReference.image_occurrence_id)
                .where(
                    SourceDocumentImageReference.tenant_id == tenant_id,
                    SourceDocumentImageReference.source_document_id == document_id,
                    SourceDocumentImageReference.knowledge_block_id.in_(knowledge_block_ids),
                    SourceDocumentImageReference.review_status != "REJECTED",
                )
                .order_by(SourceDocumentImageReference.created_at.asc())
            )
        ).all()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for reference, asset, occurrence in rows:
            grouped.setdefault(reference.knowledge_block_id, []).append(
                {
                    "reference_id": reference.id,
                    "referenceId": reference.id,
                    "image_asset_id": asset.id,
                    "imageAssetId": asset.id,
                    "image_occurrence_id": occurrence.id,
                    "imageOccurrenceId": occurrence.id,
                    "image_url": await presigned_get_object(asset.storage_key),
                    "imageUrl": await presigned_get_object(asset.storage_key),
                    "page_number": occurrence.page_number,
                    "pageNumber": occurrence.page_number,
                    "bbox_norm": json_loads(occurrence.bbox_norm_json, []),
                    "bboxNorm": json_loads(occurrence.bbox_norm_json, []),
                    "relation_type": reference.relation_type,
                    "relationType": reference.relation_type,
                    "confidence": reference.confidence,
                    "binding_method": reference.binding_method,
                    "bindingMethod": reference.binding_method,
                    "review_status": reference.review_status,
                    "reviewStatus": reference.review_status,
                }
            )
        return grouped

    async def reference_out(
        self,
        reference: SourceDocumentImageReference,
        asset: SourceDocumentImageAsset,
        occurrence: SourceDocumentImageOccurrence,
        block: DocumentKnowledgeBlock,
    ) -> dict[str, Any]:
        image_url = await presigned_get_object(asset.storage_key)
        knowledge_bbox = json_loads(block.bbox_json, [])
        image_bbox = json_loads(occurrence.bbox_norm_json, [])
        return {
            "reference_id": reference.id,
            "referenceId": reference.id,
            "source_document_id": reference.source_document_id,
            "sourceDocumentId": reference.source_document_id,
            "generation_task_id": reference.generation_task_id,
            "generationTaskId": reference.generation_task_id,
            "page_number": occurrence.page_number,
            "pageNumber": occurrence.page_number,
            "image_asset_id": asset.id,
            "imageAssetId": asset.id,
            "image_occurrence_id": occurrence.id,
            "imageOccurrenceId": occurrence.id,
            "image_url": image_url,
            "imageUrl": image_url,
            "image_bbox_norm": image_bbox,
            "imageBboxNorm": image_bbox,
            "knowledge_block_id": block.id,
            "knowledgeBlockId": block.id,
            "knowledge_text": block.source_text,
            "knowledgeText": block.source_text,
            "inspection_object": block.inspection_object,
            "inspectionObject": block.inspection_object,
            "inspection_action": block.inspection_action,
            "inspectionAction": block.inspection_action,
            "standard": block.standard,
            "knowledge_bbox": knowledge_bbox,
            "knowledgeBbox": knowledge_bbox,
            "relation_type": reference.relation_type,
            "relationType": reference.relation_type,
            "confidence": reference.confidence,
            "binding_method": reference.binding_method,
            "bindingMethod": reference.binding_method,
            "review_status": reference.review_status,
            "reviewStatus": reference.review_status,
            "reason": reference.reason,
            "metadata": json_loads(reference.metadata_json, {}),
            "created_at": reference.created_at,
            "createdAt": reference.created_at,
            "updated_at": reference.updated_at,
            "updatedAt": reference.updated_at,
        }

    async def _bind_auto_bbox(
        self,
        db: AsyncSession,
        document: SourceDocument,
        task: QuestionGenerationTask,
        candidates_by_page: dict[int, list[ImageBindingCandidate]],
        stats: dict[str, Any],
    ) -> None:
        for page_candidates in candidates_by_page.values():
            for candidate in page_candidates:
                if candidate.bbox_score < settings.IMAGE_BINDING_MIN_CONFIDENCE:
                    stats["model_rejected_count"] += 1
                    stats["modelRejectedCount"] += 1
                    continue
                await self._insert_reference(
                    db,
                    document=document,
                    task=task,
                    candidate=candidate,
                    relation_type="INSPECTION_OBJECT_IMAGE",
                    confidence=candidate.bbox_score,
                    reason=candidate.reason,
                    binding_method="AUTO_BBOX",
                    metadata={"provider": "auto_bbox", "bbox_score": candidate.bbox_score},
                    stats=stats,
                )

    async def _bind_visual_model(
        self,
        db: AsyncSession,
        document: SourceDocument,
        task: QuestionGenerationTask,
        candidates_by_page: dict[int, list[ImageBindingCandidate]],
        stats: dict[str, Any],
    ) -> None:
        if not candidates_by_page:
            return
        pages = await self._pages_by_number(db, document)
        occurrences = await self._occurrences_by_id(db, document)
        blocks = await self._knowledge_blocks_by_id(db, document)
        for page_number, page_candidates in candidates_by_page.items():
            page = pages.get(page_number)
            if page is None:
                stats["invalid_model_binding_count"] += len(page_candidates)
                stats["invalidModelBindingCount"] += len(page_candidates)
                continue
            annotated = await self.annotated_image_service.build_for_page(
                db,
                tenant_id=document.tenant_id,
                task=task,
                page=page,
                occurrences=occurrences,
                knowledge_blocks=blocks,
                candidates=page_candidates,
            )
            stats["page_binding_request_count"] += 1
            stats["pageBindingRequestCount"] += 1
            result = await self.provider.bind_page(
                annotated_image=annotated,
                page_number=page_number,
                candidate_pairs=page_candidates,
            )
            candidate_by_label_pair = self._candidate_by_label_pair(annotated, page_candidates)
            for binding in result.bindings:
                candidate = self._validate_binding(
                    binding,
                    annotated=annotated,
                    candidate_by_label_pair=candidate_by_label_pair,
                    page_number=page_number,
                )
                if candidate is None:
                    stats["invalid_model_binding_count"] += 1
                    stats["invalidModelBindingCount"] += 1
                    continue
                if binding.confidence < settings.IMAGE_BINDING_MIN_CONFIDENCE:
                    stats["model_rejected_count"] += 1
                    stats["modelRejectedCount"] += 1
                    continue
                await self._insert_reference(
                    db,
                    document=document,
                    task=task,
                    candidate=candidate,
                    relation_type=binding.relation_type,
                    confidence=binding.confidence,
                    reason=binding.reason,
                    binding_method="VISUAL_MODEL_ANNOTATED_PAGE",
                    metadata={
                        "provider": result.metadata.get("provider", getattr(self.provider, "provider_name", "mock")),
                        "model_name": result.metadata.get("model_name", getattr(self.provider, "model_name", "unknown")),
                        "prompt_version": result.metadata.get("prompt_version", getattr(self.provider, "prompt_version", None)),
                        "candidate": candidate.to_dict(),
                        "debug_storage_key": annotated.debug_storage_key,
                    },
                    stats=stats,
                )

    def _candidate_by_label_pair(
        self,
        annotated: Any,
        candidates: list[ImageBindingCandidate],
    ) -> dict[tuple[str, str], ImageBindingCandidate]:
        image_label_by_occurrence = {
            item["image_occurrence_id"]: label for label, item in annotated.image_label_map.items()
        }
        kb_label_by_block = {
            item["knowledge_block_id"]: label for label, item in annotated.knowledge_block_label_map.items()
        }
        result: dict[tuple[str, str], ImageBindingCandidate] = {}
        for candidate in candidates:
            kb_label = kb_label_by_block.get(candidate.knowledge_block_id)
            image_label = image_label_by_occurrence.get(candidate.image_occurrence_id)
            if kb_label and image_label:
                result[(kb_label, image_label)] = candidate
        return result

    def _validate_binding(
        self,
        binding: ImageKnowledgeBindingDraft,
        *,
        annotated: Any,
        candidate_by_label_pair: dict[tuple[str, str], ImageBindingCandidate],
        page_number: int,
    ) -> ImageBindingCandidate | None:
        kb_label = binding.knowledge_block_label
        image_label = binding.image_label
        kb = annotated.knowledge_block_label_map.get(kb_label)
        image = annotated.image_label_map.get(image_label)
        if not kb or not image:
            return None
        if kb.get("page_number") != page_number or image.get("page_number") != page_number:
            return None
        if binding.relation_type not in ALLOWED_RELATION_TYPES:
            return None
        return candidate_by_label_pair.get((kb_label, image_label))

    async def _insert_reference(
        self,
        db: AsyncSession,
        *,
        document: SourceDocument,
        task: QuestionGenerationTask,
        candidate: ImageBindingCandidate,
        relation_type: str,
        confidence: float,
        reason: str,
        binding_method: str,
        metadata: dict[str, Any],
        stats: dict[str, Any],
    ) -> None:
        exists = await db.scalar(
            select(SourceDocumentImageReference).where(
                SourceDocumentImageReference.tenant_id == document.tenant_id,
                SourceDocumentImageReference.knowledge_block_id == candidate.knowledge_block_id,
                SourceDocumentImageReference.image_asset_id == candidate.image_asset_id,
                SourceDocumentImageReference.image_occurrence_id == candidate.image_occurrence_id,
            )
        )
        if exists is not None:
            return
        db.add(
            SourceDocumentImageReference(
                tenant_id=document.tenant_id,
                source_document_id=document.id,
                generation_task_id=task.id,
                image_asset_id=candidate.image_asset_id,
                image_occurrence_id=candidate.image_occurrence_id,
                knowledge_block_id=candidate.knowledge_block_id,
                relation_type=relation_type,
                confidence=float(confidence),
                binding_method=binding_method,
                review_status="PENDING_REVIEW",
                reason=reason,
                metadata_json=json_dumps(metadata),
            )
        )
        stats["reference_count"] += 1
        stats["referenceCount"] += 1
        if confidence >= settings.IMAGE_BINDING_HIGH_CONFIDENCE:
            stats["high_confidence_count"] += 1
            stats["highConfidenceCount"] += 1

    async def _reference_count(self, db: AsyncSession, document: SourceDocument) -> int:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(SourceDocumentImageReference)
                .where(
                    SourceDocumentImageReference.tenant_id == document.tenant_id,
                    SourceDocumentImageReference.source_document_id == document.id,
                )
            )
            or 0
        )

    async def _existing_summary(
        self,
        db: AsyncSession,
        document: SourceDocument,
        *,
        status: str,
        mode: str,
    ) -> dict[str, Any]:
        count = await self._reference_count(db, document)
        return {
            "documentId": document.id,
            "document_id": document.id,
            "knowledge_block_count": 0,
            "knowledgeBlockCount": 0,
            "image_occurrence_count": 0,
            "imageOccurrenceCount": 0,
            "candidate_pair_count": 0,
            "candidatePairCount": 0,
            "page_binding_request_count": 0,
            "pageBindingRequestCount": 0,
            "reference_count": count,
            "referenceCount": count,
            "model_rejected_count": 0,
            "modelRejectedCount": 0,
            "invalid_model_binding_count": 0,
            "invalidModelBindingCount": 0,
            "high_confidence_count": 0,
            "highConfidenceCount": 0,
            "skipped_without_bbox_count": 0,
            "skippedWithoutBboxCount": 0,
            "skipped_without_image_count": 0,
            "skippedWithoutImageCount": 0,
            "image_binding_mode": mode,
            "imageBindingMode": mode,
            "image_binding_status": status,
            "imageBindingStatus": status,
        }

    async def _clear_auto_references(self, db: AsyncSession, document: SourceDocument) -> None:
        await db.execute(
            delete(SourceDocumentImageReference).where(
                SourceDocumentImageReference.tenant_id == document.tenant_id,
                SourceDocumentImageReference.source_document_id == document.id,
                SourceDocumentImageReference.binding_method.in_(AUTO_BINDING_METHODS),
            )
        )
        await db.flush()

    async def _pages_by_number(self, db: AsyncSession, document: SourceDocument) -> dict[int, DocumentPage]:
        rows = (
            await db.scalars(
                select(DocumentPage).where(
                    DocumentPage.tenant_id == document.tenant_id,
                    DocumentPage.document_id == document.id,
                )
            )
        ).all()
        return {row.page_number: row for row in rows}

    async def _occurrences_by_id(self, db: AsyncSession, document: SourceDocument) -> dict[str, SourceDocumentImageOccurrence]:
        rows = (
            await db.scalars(
                select(SourceDocumentImageOccurrence).where(
                    SourceDocumentImageOccurrence.tenant_id == document.tenant_id,
                    SourceDocumentImageOccurrence.source_document_id == document.id,
                )
            )
        ).all()
        return {row.id: row for row in rows}

    async def _knowledge_blocks_by_id(self, db: AsyncSession, document: SourceDocument) -> dict[str, DocumentKnowledgeBlock]:
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock).where(
                    DocumentKnowledgeBlock.tenant_id == document.tenant_id,
                    DocumentKnowledgeBlock.document_id == document.id,
                )
            )
        ).all()
        return {row.id: row for row in rows}
