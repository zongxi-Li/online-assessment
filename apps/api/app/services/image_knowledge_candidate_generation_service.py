"""Generate IMAGE_TO_TEXT candidates from confirmed V2 image bindings."""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)

PROMPT_VERSION = "image-knowledge-candidate-v1"
VALIDATOR_VERSION = "image-knowledge-validator-v1"
IMAGE_QUESTION_MODE = "IMAGE_TO_TEXT"
MIN_OPTION_CHARS = 4
MAX_OPTION_CHARS = 40
WEAK_DISTRACTOR_TERMS = (
    "允许散口",
    "允许松线",
    "允许断线",
    "允许破损",
    "不需要检查",
    "无需检查",
    "可以忽略",
    "都可以",
    "以上都对",
    "以上都不对",
)


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def normalize_text(value: str | None) -> str:
    return re.sub(r"[\s\t\r\n,，。；;:：\-—_()（）\[\]【】]+", "", str(value or "").lower())


def candidate_hash(payload: dict[str, Any]) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def issue(code: str, field: str, reason: str) -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": False}


@dataclass(frozen=True)
class ImageReferenceBundle:
    reference: SourceDocumentImageReference
    asset: SourceDocumentImageAsset
    occurrence: SourceDocumentImageOccurrence
    block: DocumentKnowledgeBlock


class ImageKnowledgeCandidateValidationService:
    """Strict validation for generated image evidence candidates."""

    def validate(self, payload: dict[str, Any], bundle: ImageReferenceBundle) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        metadata = payload.get("modelMetadata") or {}
        evidence = payload.get("sourceEvidence") or []
        evidence_item = evidence[0] if evidence else {}

        if payload.get("optionCount") != 4:
            issues.append(issue("OPTION_COUNT_INVALID", "optionCount", "图片单选候选题必须是 4 个选项"))
        if payload.get("questionType") != "single_choice":
            issues.append(issue("QUESTION_TYPE_INVALID", "questionType", "图片候选题第一版必须沿用 single_choice"))
        if metadata.get("imageQuestionMode") != IMAGE_QUESTION_MODE:
            issues.append(issue("IMAGE_MODE_INVALID", "modelMetadata.imageQuestionMode", "缺少 IMAGE_TO_TEXT 标记"))
        if bundle.reference.review_status != "CONFIRMED":
            issues.append(issue("IMAGE_REFERENCE_NOT_CONFIRMED", "sourceImageReferenceId", "图片绑定必须已确认"))
        if bundle.block.status != "CONFIRMED":
            issues.append(issue("KNOWLEDGE_BLOCK_NOT_CONFIRMED", "sourceKnowledgeBlockId", "知识块必须已确认"))
        if not bundle.asset.storage_key:
            issues.append(issue("IMAGE_STORAGE_MISSING", "imageStorageKey", "图片对象存储 key 缺失"))
        if not evidence_item.get("imageStorageKey"):
            issues.append(issue("SOURCE_EVIDENCE_IMAGE_STORAGE_MISSING", "sourceEvidence.imageStorageKey", "来源证据缺少图片 key"))
        if not evidence_item.get("sourceImageReferenceId"):
            issues.append(issue("SOURCE_IMAGE_REFERENCE_MISSING", "sourceEvidence.sourceImageReferenceId", "来源证据缺少图片绑定 ID"))
        if not evidence_item.get("sourceKnowledgeBlockId"):
            issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_MISSING", "sourceEvidence.sourceKnowledgeBlockId", "来源证据缺少知识块 ID"))

        options = payload.get("options") or []
        correct_answers = [str(item).upper() for item in payload.get("correctAnswers") or []]
        keys = [str(option.get("key") or "").upper() for option in options]
        option_texts = [str(option.get("content") or "").strip() for option in options]
        if keys != ["A", "B", "C", "D"] or len(options) != 4:
            issues.append(issue("OPTIONS_INVALID", "options", "选项必须是 A/B/C/D 四项"))
        normalized_options = [normalize_text(text) for text in option_texts]
        if len(set(normalized_options)) != 4:
            issues.append(issue("OPTION_DUPLICATE", "options", "选项文本不得重复"))
        for index, text in enumerate(option_texts):
            field = f"options.{keys[index] or index}"
            norm = normalized_options[index]
            if len(norm) < MIN_OPTION_CHARS:
                issues.append(issue("OPTION_TOO_SHORT", field, "选项过短"))
            if len(norm) > MAX_OPTION_CHARS:
                issues.append(issue("OPTION_TOO_LONG", field, "选项长度不得超过 40 个字符"))
            if self._is_weak_distractor(text):
                issues.append(issue("WEAK_DISTRACTOR", field, "选项包含粗暴反向或无效干扰表达"))
        if len(correct_answers) != 1:
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", "正确答案必须唯一"))
        elif correct_answers[0] not in keys:
            issues.append(issue("ANSWER_KEY_INVALID", "correctAnswers", "正确答案 key 必须存在于选项中"))

        return {"passed": not issues, "issues": issues, "validatorVersion": VALIDATOR_VERSION}

    def _is_weak_distractor(self, text: str) -> bool:
        return any(term in text for term in WEAK_DISTRACTOR_TERMS)


class ImageKnowledgeCandidateGenerationService:
    """Build single-choice candidates from confirmed image/knowledge bindings."""

    def __init__(self) -> None:
        self.validator = ImageKnowledgeCandidateValidationService()

    async def generate_for_task(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        *,
        document_id: str | None = None,
        knowledge_block_ids: list[str] | None = None,
        image_reference_ids: list[str] | None = None,
        option_count: int = 4,
        max_candidates: int = 20,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        if option_count != 4:
            raise HTTPException(status_code=422, detail="旧二选一生成链路已清理，option_count 仅支持 4")
        max_candidates = max(1, min(int(max_candidates), 100))
        if document_id:
            await self._ensure_document_in_task(db, task, document_id)

        requested_reference_ids = list(dict.fromkeys(image_reference_ids or []))
        unconfirmed_count = await self._count_requested_unconfirmed_references(db, task, requested_reference_ids)
        bundles = await self._load_confirmed_bundles(
            db,
            task,
            document_id=document_id,
            knowledge_block_ids=knowledge_block_ids,
            image_reference_ids=requested_reference_ids,
        )
        existing_reference_ids = await self._existing_reference_ids(db, task)
        created: list[GeneratedQuestionCandidate] = []
        stats: dict[str, Any] = {
            "taskId": task.id,
            "generatedCount": 0,
            "skippedCount": 0,
            "skippedInsufficientDistractors": 0,
            "skippedUnconfirmedReference": unconfirmed_count,
            "skippedDuplicate": 0,
            "skippedValidationFailed": 0,
            "skippedInvalidReference": max(0, len(requested_reference_ids) - len({bundle.reference.id for bundle in bundles}) - unconfirmed_count)
            if requested_reference_ids
            else 0,
            "candidateIds": [],
        }

        for bundle in bundles:
            if len(created) >= max_candidates:
                break
            if bundle.reference.id in existing_reference_ids:
                stats["skippedDuplicate"] += 1
                continue
            correct_text = self._answer_text(bundle.block)
            if not self._is_option_text_valid(correct_text):
                stats["skippedValidationFailed"] += 1
                continue
            distractors = await self._distractors(db, task, bundle.block, correct_text)
            if len(distractors) < 3:
                stats["skippedInsufficientDistractors"] += 1
                continue
            payload = self._payload(bundle, correct_text, distractors[:3])
            validation = self.validator.validate(payload, bundle)
            if not validation["passed"]:
                stats["skippedValidationFailed"] += 1
                continue
            payload_hash = candidate_hash(payload)
            candidate = GeneratedQuestionCandidate(
                tenant_id=task.tenant_id,
                generation_task_id=task.id,
                source_document_id=None,
                question_type="single_choice",
                stem=payload["stem"],
                options=json_dumps(payload["options"]),
                correct_answers=json_dumps(payload["correctAnswers"]),
                status="PENDING_REVIEW",
                validation_status="PASSED",
                validation_result=json_dumps({"imageKnowledgeCandidateValidation": validation}),
                generation_attempts=1,
                knowledge_point_ids="[]",
                source_evidence=json_dumps(payload["sourceEvidence"]),
                generation_prompt_version=PROMPT_VERSION,
                review_prompt_version=VALIDATOR_VERSION,
                model_metadata=json_dumps(payload["modelMetadata"]),
                generated_at=datetime.now(UTC),
                validated_at=datetime.now(UTC),
                content_hash=payload_hash,
                validated_content_hash=payload_hash,
                created_by=created_by,
            )
            db.add(candidate)
            created.append(candidate)
            existing_reference_ids.add(bundle.reference.id)
            await db.flush()

        await self._recalculate_counts(db, task)
        if created:
            task.status = "PENDING_REVIEW"
            task.stage = "image_candidate_review"
            task.error_message = None
        stats["generatedCount"] = len(created)
        stats["candidateIds"] = [candidate.id for candidate in created]
        stats["skippedCount"] = (
            stats["skippedInsufficientDistractors"]
            + stats["skippedUnconfirmedReference"]
            + stats["skippedDuplicate"]
            + stats["skippedValidationFailed"]
            + stats["skippedInvalidReference"]
        )
        return stats

    async def _ensure_document_in_task(self, db: AsyncSession, task: QuestionGenerationTask, document_id: str) -> None:
        document = await db.scalar(
            select(SourceDocument).where(
                SourceDocument.id == document_id,
                SourceDocument.tenant_id == task.tenant_id,
                SourceDocument.generation_task_id == task.id,
                SourceDocument.deleted_at.is_(None),
            )
        )
        if document is None:
            raise HTTPException(status_code=422, detail="指定资料不属于当前出题任务")

    async def _count_requested_unconfirmed_references(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        image_reference_ids: list[str],
    ) -> int:
        if not image_reference_ids:
            return 0
        return int(
            await db.scalar(
                select(func.count())
                .select_from(SourceDocumentImageReference)
                .where(
                    SourceDocumentImageReference.id.in_(image_reference_ids),
                    SourceDocumentImageReference.tenant_id == task.tenant_id,
                    SourceDocumentImageReference.generation_task_id == task.id,
                    SourceDocumentImageReference.review_status != "CONFIRMED",
                )
            )
            or 0
        )

    async def _load_confirmed_bundles(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        *,
        document_id: str | None,
        knowledge_block_ids: list[str] | None,
        image_reference_ids: list[str] | None,
    ) -> list[ImageReferenceBundle]:
        query = (
            select(SourceDocumentImageReference, SourceDocumentImageAsset, SourceDocumentImageOccurrence, DocumentKnowledgeBlock)
            .join(SourceDocument, SourceDocument.id == SourceDocumentImageReference.source_document_id)
            .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageReference.image_asset_id)
            .join(SourceDocumentImageOccurrence, SourceDocumentImageOccurrence.id == SourceDocumentImageReference.image_occurrence_id)
            .join(DocumentKnowledgeBlock, DocumentKnowledgeBlock.id == SourceDocumentImageReference.knowledge_block_id)
            .where(
                SourceDocumentImageReference.tenant_id == task.tenant_id,
                SourceDocumentImageReference.generation_task_id == task.id,
                SourceDocumentImageReference.review_status == "CONFIRMED",
                SourceDocument.deleted_at.is_(None),
                SourceDocument.tenant_id == task.tenant_id,
                SourceDocument.generation_task_id == task.id,
                SourceDocumentImageAsset.tenant_id == task.tenant_id,
                SourceDocumentImageAsset.generation_task_id == task.id,
                SourceDocumentImageAsset.source_document_id == SourceDocumentImageReference.source_document_id,
                SourceDocumentImageOccurrence.tenant_id == task.tenant_id,
                SourceDocumentImageOccurrence.generation_task_id == task.id,
                SourceDocumentImageOccurrence.source_document_id == SourceDocumentImageReference.source_document_id,
                SourceDocumentImageOccurrence.image_asset_id == SourceDocumentImageAsset.id,
                DocumentKnowledgeBlock.tenant_id == task.tenant_id,
                DocumentKnowledgeBlock.document_id == SourceDocumentImageReference.source_document_id,
                DocumentKnowledgeBlock.status == "CONFIRMED",
            )
            .order_by(
                SourceDocumentImageOccurrence.page_number.asc(),
                SourceDocumentImageOccurrence.display_order.asc(),
                SourceDocumentImageReference.created_at.asc(),
            )
        )
        if document_id:
            query = query.where(SourceDocumentImageReference.source_document_id == document_id)
        if knowledge_block_ids:
            query = query.where(SourceDocumentImageReference.knowledge_block_id.in_(list(dict.fromkeys(knowledge_block_ids))))
        if image_reference_ids:
            query = query.where(SourceDocumentImageReference.id.in_(image_reference_ids))

        rows = (await db.execute(query)).all()
        return [ImageReferenceBundle(reference=reference, asset=asset, occurrence=occurrence, block=block) for reference, asset, occurrence, block in rows]

    async def _existing_reference_ids(self, db: AsyncSession, task: QuestionGenerationTask) -> set[str]:
        rows = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        reference_ids: set[str] = set()
        for row in rows:
            metadata = json_loads(row.model_metadata, {})
            if metadata.get("imageQuestionMode") != IMAGE_QUESTION_MODE:
                continue
            reference_id = metadata.get("sourceImageReferenceId") or metadata.get("source_image_reference_id")
            if reference_id:
                reference_ids.add(str(reference_id))
        return reference_ids

    async def _distractors(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        target_block: DocumentKnowledgeBlock,
        correct_text: str,
    ) -> list[dict[str, str]]:
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .join(SourceDocument, SourceDocument.id == DocumentKnowledgeBlock.document_id)
                .where(
                    DocumentKnowledgeBlock.tenant_id == task.tenant_id,
                    DocumentKnowledgeBlock.document_id == target_block.document_id,
                    DocumentKnowledgeBlock.status == "CONFIRMED",
                    DocumentKnowledgeBlock.id != target_block.id,
                    SourceDocument.tenant_id == task.tenant_id,
                    SourceDocument.generation_task_id == task.id,
                    SourceDocument.deleted_at.is_(None),
                )
                .order_by(DocumentKnowledgeBlock.page_number.asc(), DocumentKnowledgeBlock.created_at.asc())
            )
        ).all()
        used = {normalize_text(correct_text)}
        distractors: list[dict[str, str]] = []
        for block in rows:
            text = self._answer_text(block)
            norm = normalize_text(text)
            if not self._is_option_text_valid(text):
                continue
            if norm in used or self._is_too_similar(correct_text, text):
                continue
            used.add(norm)
            distractors.append({"content": text, "knowledgeBlockId": block.id})
            if len(distractors) >= 3:
                break
        return distractors

    def _payload(self, bundle: ImageReferenceBundle, correct_text: str, distractors: list[dict[str, str]]) -> dict[str, Any]:
        options = [{"content": correct_text, "correct": True, "knowledgeBlockId": bundle.block.id}, *[
            {"content": item["content"], "correct": False, "knowledgeBlockId": item["knowledgeBlockId"]} for item in distractors
        ]]
        rng = random.Random(bundle.reference.id)
        rng.shuffle(options)
        keyed_options = [
            {
                "key": chr(65 + index),
                "content": option["content"],
                "correct": option["correct"],
                "knowledgeBlockId": option["knowledgeBlockId"],
            }
            for index, option in enumerate(options)
        ]
        correct_key = next(option["key"] for option in keyed_options if option["correct"])
        bbox_norm = json_loads(bundle.occurrence.bbox_norm_json, [])
        evidence = {
            "imageQuestionMode": IMAGE_QUESTION_MODE,
            "knowledgeBlockId": bundle.block.id,
            "sourceKnowledgeBlockId": bundle.block.id,
            "sourceDocumentId": bundle.reference.source_document_id,
            "sourceImageReferenceId": bundle.reference.id,
            "sourceImageAssetId": bundle.asset.id,
            "sourceImageOccurrenceId": bundle.occurrence.id,
            "imageStorageKey": bundle.asset.storage_key,
            "imageMimeType": bundle.asset.mime_type,
            "pageNumber": bundle.occurrence.page_number,
            "sourcePage": bundle.occurrence.page_number,
            "bboxNorm": bbox_norm,
            "sourceText": bundle.block.source_text,
            "inspectionObject": bundle.block.inspection_object,
            "inspectionAction": bundle.block.inspection_action,
            "standard": bundle.block.standard,
            "acceptanceCriteria": bundle.block.acceptance_criteria,
            "bindingConfidence": bundle.reference.confidence,
            "bindingReason": bundle.reference.reason,
            "relationType": bundle.reference.relation_type,
            "sourceBlockIds": json_loads(bundle.block.source_block_ids_json, []),
        }
        option_source_ids = [option["knowledgeBlockId"] for option in keyed_options if option.get("knowledgeBlockId")]
        return {
            "questionType": "single_choice",
            "stem": "根据图片所示检验部位，下列哪项符合对应检验要求？",
            "optionCount": 4,
            "options": keyed_options,
            "correctAnswers": [correct_key],
            "sourceEvidence": [evidence],
            "modelMetadata": {
                "source": "source_document_image_references",
                "imageQuestionMode": IMAGE_QUESTION_MODE,
                "optionCount": 4,
                "sourceDocumentId": bundle.reference.source_document_id,
                "sourceImageReferenceId": bundle.reference.id,
                "sourceImageAssetId": bundle.asset.id,
                "sourceImageOccurrenceId": bundle.occurrence.id,
                "sourceKnowledgeBlockId": bundle.block.id,
                "knowledgeBlockIds": [bundle.block.id],
                "imageReferenceIds": [bundle.reference.id],
                "imageAssetIds": [bundle.asset.id],
                "imageOccurrenceIds": [bundle.occurrence.id],
                "optionSourceKnowledgeBlockIds": option_source_ids,
                "provider": "rule_based",
                "prompt_version": PROMPT_VERSION,
            },
        }

    def _answer_text(self, block: DocumentKnowledgeBlock) -> str:
        raw = block.standard or block.acceptance_criteria or block.source_text or ""
        text = re.sub(r"\s+", " ", str(raw)).strip(" \t\r\n。.;；")
        text = re.sub(r"^(inspection requirement|standard|requirement|检验要求|标准要求)[:：]\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^(第?\d+[.、]\s*)", "", text)
        if len(normalize_text(text)) > MAX_OPTION_CHARS:
            text = self._shorten_option(text)
        return text.strip(" \t\r\n。.;；")

    def _shorten_option(self, text: str) -> str:
        parts = [part.strip() for part in re.split(r"[。.;；\n]", text) if part.strip()]
        for part in parts:
            if MIN_OPTION_CHARS <= len(normalize_text(part)) <= MAX_OPTION_CHARS:
                return part
        compact = re.sub(r"\s+", "", text)
        return compact[:MAX_OPTION_CHARS]

    def _is_option_text_valid(self, text: str) -> bool:
        norm = normalize_text(text)
        if len(norm) < MIN_OPTION_CHARS or len(norm) > MAX_OPTION_CHARS:
            return False
        if any(term in text for term in WEAK_DISTRACTOR_TERMS):
            return False
        if re.fullmatch(r"[\d.、页码编号标题\s]+", text):
            return False
        if re.search(r"^(页码|标题|编号|目录)[:：]?", text):
            return False
        return True

    def _is_too_similar(self, left: str, right: str) -> bool:
        left_norm = normalize_text(left)
        right_norm = normalize_text(right)
        if not left_norm or not right_norm:
            return True
        if left_norm in right_norm or right_norm in left_norm:
            return True
        return SequenceMatcher(None, left_norm, right_norm).ratio() >= 0.82

    async def _recalculate_counts(self, db: AsyncSession, task: QuestionGenerationTask) -> None:
        total = await db.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task.id,
                GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
            )
        ) or 0
        passed = await db.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task.id,
                GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
                GeneratedQuestionCandidate.validation_status == "PASSED",
            )
        ) or 0
        failed = await db.scalar(
            select(func.count()).select_from(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task.id,
                GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
                GeneratedQuestionCandidate.validation_status == "FAILED",
            )
        ) or 0
        task.total_candidate_count = int(total)
        task.passed_candidate_count = int(passed)
        task.failed_candidate_count = int(failed)
        task.generated_count = int(total)
        task.accepted_count = int(passed)
