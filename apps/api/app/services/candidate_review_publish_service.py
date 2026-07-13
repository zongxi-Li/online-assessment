"""Phase 4 coverage, review, duplicate detection and publish services."""

from __future__ import annotations

import hashlib
import json
import logging
import string
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.image_generation_modes import get_image_generation_mode_spec, normalize_image_generation_mode
from app.core.text_generation_modes import get_text_generation_mode_spec, normalize_text_generation_mode
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentKnowledgePoint, SourceDocument
from app.models.identity import User
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionDocumentAiSource,
    QuestionGenerationTask,
    QuestionSourceTrace,
    QuestionVersion,
)
from app.models.question_detail import QuestionOption
from app.services.audit_service import add_audit_log
from app.services.candidate_generation_service import (
    QuestionCandidateGenerationService,
    QuestionCandidateValidationOrchestrator,
    candidate_to_payload,
    knowledge_point_snapshot,
    recalculate_generation_task_counts,
)
from app.services.question_image_evidence_service import question_image_evidence_service
from app.services.question_text_normalization import normalize_public_question_stem
from app.services.storage_service import presigned_get_object, remove_object

BLOCKING_DUPLICATE_LEVELS = {"EXACT_DUPLICATE", "NEAR_DUPLICATE"}
PUNCT_TABLE = str.maketrans("", "", string.punctuation + "，。！？、；：“”‘’（）【】《》—－-~～ \t\r\n")
logger = logging.getLogger(__name__)


def json_loads(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_text(value: str) -> str:
    return (value or "").lower().translate(PUNCT_TABLE)


def normalize_options(options: list[dict[str, Any]]) -> list[str]:
    return sorted(normalize_text(str(item.get("content") or item.get("text") or "")) for item in options)


def canonical_candidate_payload(candidate_or_payload: GeneratedQuestionCandidate | dict[str, Any]) -> dict[str, Any]:
    if isinstance(candidate_or_payload, GeneratedQuestionCandidate):
        payload = candidate_to_payload(candidate_or_payload)
    else:
        payload = dict(candidate_or_payload)
    canonical = {
        "question_type": payload.get("question_type") or payload.get("questionType"),
        "stem": str(payload.get("stem") or "").strip(),
        "options": [
            {
                "key": str(option.get("key", "")).upper(),
                "content": str(option.get("content") or option.get("text") or "").strip(),
                "correct": bool(option.get("correct")),
                "knowledgePointId": option.get("knowledgePointId") or option.get("knowledge_point_id"),
            }
            for option in payload.get("options", [])
        ],
        "correct_answers": [str(item).upper() for item in payload.get("correct_answers") or payload.get("correctAnswers") or []],
        "knowledge_point_ids": [str(item) for item in payload.get("knowledge_point_ids") or payload.get("knowledgePointIds") or []],
        "source_evidence": payload.get("source_evidence") or payload.get("sourceEvidence") or [],
    }
    generation_mode = payload.get("generation_mode") or payload.get("generationMode")
    required_selection_count = payload.get("required_selection_count") or payload.get("requiredSelectionCount")
    if generation_mode is not None:
        canonical["generation_mode"] = generation_mode
    if required_selection_count is not None:
        canonical["required_selection_count"] = required_selection_count
    return canonical


def compute_candidate_content_hash(candidate_or_payload: GeneratedQuestionCandidate | dict[str, Any]) -> str:
    canonical = canonical_candidate_payload(candidate_or_payload)
    text = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_candidate_hash(candidate: GeneratedQuestionCandidate) -> str:
    digest = compute_candidate_content_hash(candidate)
    if not candidate.content_hash:
        candidate.content_hash = digest
    return candidate.content_hash


def candidate_out(candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
    data = candidate.__dict__
    options = json_loads(candidate.options, [])
    return {
        "id": candidate.id,
        "generation_task_id": candidate.generation_task_id,
        "source_document_id": candidate.source_document_id,
        "question_type": candidate.question_type,
        "stem": candidate.stem,
        "options": options,
        "correct_answers": json_loads(candidate.correct_answers, []),
        "generation_mode": candidate.generation_mode,
        "option_count": len(options),
        "required_selection_count": candidate.required_selection_count,
        "status": candidate.status,
        "validation_status": candidate.validation_status,
        "validation_result": json_loads(candidate.validation_result, {}),
        "generation_attempts": candidate.generation_attempts,
        "knowledge_point_ids": json_loads(candidate.knowledge_point_ids, []),
        "source_evidence": json_loads(candidate.source_evidence, []),
        "generation_prompt_version": candidate.generation_prompt_version,
        "review_prompt_version": candidate.review_prompt_version,
        "model_metadata": json_loads(candidate.model_metadata, {}),
        "generated_at": data.get("generated_at"),
        "validated_at": data.get("validated_at"),
        "content_version": candidate.content_version,
        "content_hash": candidate.content_hash,
        "validated_content_hash": candidate.validated_content_hash,
        "reviewed_content_hash": candidate.reviewed_content_hash,
        "reviewed_by": candidate.reviewed_by,
        "reviewed_at": data.get("reviewed_at"),
        "review_comment": candidate.review_comment,
        "rejected_by": candidate.rejected_by,
        "rejected_at": data.get("rejected_at"),
        "rejection_code": candidate.rejection_code,
        "rejection_reason": candidate.rejection_reason,
        "parent_candidate_id": candidate.parent_candidate_id,
        "regeneration_reason": candidate.regeneration_reason,
        "published_question_id": candidate.published_question_id,
        "published_question_version_id": candidate.published_question_version_id,
        "published_by": candidate.published_by,
        "published_at": data.get("published_at"),
        "duplicate_check_result": json_loads(candidate.duplicate_check_result, {}),
        "created_at": data.get("created_at"),
        "updated_at": data.get("updated_at"),
    }


async def candidate_out_with_media(db: AsyncSession, candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
    data = candidate_out(candidate)
    evidence_items = data.get("source_evidence") or []
    image_item = next(
        (
            item
            for item in evidence_items
            if item.get("imageQuestionMode") == "IMAGE_TO_TEXT" and item.get("imageStorageKey")
        ),
        None,
    )
    if image_item:
        image_url = await presigned_get_object(str(image_item["imageStorageKey"]))
        preview = {
            "image_url": image_url,
            "imageUrl": image_url,
            "storage_key": image_item.get("imageStorageKey"),
            "storageKey": image_item.get("imageStorageKey"),
            "source_image_asset_id": image_item.get("sourceImageAssetId"),
            "sourceImageAssetId": image_item.get("sourceImageAssetId"),
            "source_image_reference_id": image_item.get("sourceImageReferenceId"),
            "sourceImageReferenceId": image_item.get("sourceImageReferenceId"),
            "source_image_occurrence_id": image_item.get("sourceImageOccurrenceId"),
            "sourceImageOccurrenceId": image_item.get("sourceImageOccurrenceId"),
            "page_number": image_item.get("pageNumber"),
            "pageNumber": image_item.get("pageNumber"),
            "bbox_norm": image_item.get("bboxNorm") or [],
            "bboxNorm": image_item.get("bboxNorm") or [],
        }
        data["image_preview"] = preview
        data["imagePreview"] = preview
        data["media"] = {"type": "IMAGE_TO_TEXT", "imagePreview": preview}
    return data


def candidate_answer_json(candidate: GeneratedQuestionCandidate) -> str:
    return json_dumps({"selected_keys": [str(item).upper() for item in json_loads(candidate.correct_answers, [])]})


def normalize_candidate_question_type(question_type: str | None) -> str:
    value = str(question_type or "").strip()
    mapping = {
        "SINGLE_CHOICE": "single_choice",
        "single_choice": "single_choice",
        "MULTIPLE_CHOICE": "multiple_choice",
        "multiple_choice": "multiple_choice",
    }
    return mapping.get(value, value.lower())


def option_text(option: dict[str, Any]) -> str:
    return str(option.get("content") or option.get("text") or "").strip()


def option_key(option: dict[str, Any], index: int) -> str:
    return str(option.get("key") or chr(65 + index)).upper()


def get_candidate_generation_mode_spec(generation_mode: str):
    normalized_text = normalize_text_generation_mode(generation_mode)
    if normalized_text is not None:
        try:
            return get_text_generation_mode_spec(normalized_text)
        except ValueError:
            pass
    normalized_image = normalize_image_generation_mode(generation_mode)
    if normalized_image is not None:
        return get_image_generation_mode_spec(normalized_image)
    raise ValueError(f"invalid generation_mode: {generation_mode}")


def validate_text_generation_mode_candidate_shape(candidate_or_payload: GeneratedQuestionCandidate | dict[str, Any]) -> None:
    payload = candidate_to_payload(candidate_or_payload) if isinstance(candidate_or_payload, GeneratedQuestionCandidate) else dict(candidate_or_payload)
    generation_mode = payload.get("generation_mode") or payload.get("generationMode")
    if not generation_mode:
        return
    try:
        spec = get_candidate_generation_mode_spec(generation_mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"非法 generation_mode: {generation_mode}") from exc

    question_type = normalize_candidate_question_type(payload.get("question_type") or payload.get("questionType"))
    options = payload.get("options") or []
    correct_answers = [str(item).upper() for item in (payload.get("correct_answers") or payload.get("correctAnswers") or [])]
    required_selection_count = payload.get("required_selection_count")
    if required_selection_count is None:
        required_selection_count = payload.get("requiredSelectionCount")
    if required_selection_count is not None:
        try:
            required_selection_count = int(required_selection_count)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="required_selection_count 必须是整数") from exc

    if question_type != spec.question_type:
        raise HTTPException(status_code=422, detail="question_type 与 generation_mode 不一致")
    if len(options) != spec.option_count:
        raise HTTPException(status_code=422, detail="options 数量与 generation_mode 不一致")
    if len(set(correct_answers)) != len(correct_answers) or len(correct_answers) != spec.correct_answer_count:
        raise HTTPException(status_code=422, detail="correct_answers 数量与 generation_mode 不一致")
    if required_selection_count != spec.required_selection_count:
        raise HTTPException(status_code=422, detail="required_selection_count 与 generation_mode 不一致")

    option_keys = [option_key(option, index) for index, option in enumerate(options)]
    if len(set(option_keys)) != len(option_keys):
        raise HTTPException(status_code=422, detail="候选题选项 key 不能重复")
    if any(key not in option_keys for key in correct_answers):
        raise HTTPException(status_code=422, detail="correct_answers 包含不存在的选项 key")
    flagged_correct = {option_key(option, index) for index, option in enumerate(options) if bool(option.get("correct"))}
    if flagged_correct != set(correct_answers):
        raise HTTPException(status_code=422, detail="options[].correct 必须与 correct_answers 一致")


class CandidateStatisticsService:
    async def recalculate(self, db: AsyncSession, task: QuestionGenerationTask) -> QuestionGenerationTask:
        await recalculate_generation_task_counts(db, task.id)
        rows = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        approved = sum(1 for row in rows if row.status == "APPROVED")
        rejected = sum(1 for row in rows if row.status == "REJECTED")
        published = sum(1 for row in rows if row.status == "PUBLISHED")
        pending = sum(1 for row in rows if row.status == "PENDING_REVIEW")
        task.generated_count = len(rows)
        task.accepted_count = published
        if published and not pending and not approved and not any(row.status == "FAILED" for row in rows):
            coverage = await KnowledgePointCoverageService().summary(db, task)
            if coverage["confirmedKnowledgePointCount"] and coverage["publishedCoveredCount"] == coverage["confirmedKnowledgePointCount"]:
                task.status = "COMPLETED"
                task.stage = "completed"
                task.progress = 100
            else:
                task.status = "PARTIALLY_COMPLETED"
                task.stage = "partially_completed"
        elif approved:
            task.status = "READY_TO_PUBLISH"
            task.stage = "ready_to_publish"
        elif pending:
            task.status = "REVIEWING"
            task.stage = "candidate_review"
        elif rejected:
            task.status = "PARTIALLY_COMPLETED"
            task.stage = "rejected_or_uncovered"
        return task


class QuestionDuplicateDetectionService:
    @staticmethod
    def _candidate_image_identity(candidate: GeneratedQuestionCandidate) -> str | None:
        evidence = question_image_evidence_service.extract_candidate_image_evidence(candidate)
        if not evidence:
            return None
        metadata = json_loads(candidate.model_metadata, {})
        unit_key = metadata.get("imageQuestionUnitKey") or metadata.get("image_question_unit_key")
        reference_id = evidence.get("sourceImageReferenceId")
        knowledge_block_id = evidence.get("sourceKnowledgeBlockId")
        occurrence_id = evidence.get("sourceImageOccurrenceId")
        asset_id = evidence.get("sourceImageAssetId")
        if unit_key and reference_id:
            return f"reference-unit:{reference_id}:{unit_key}"
        if unit_key and occurrence_id:
            return f"occurrence-unit:{occurrence_id}:{unit_key}"
        if unit_key and asset_id:
            return f"asset-unit:{asset_id}:{unit_key}"
        if reference_id:
            return f"reference:{reference_id}"
        if asset_id and knowledge_block_id:
            return f"asset-block:{asset_id}:{knowledge_block_id}"
        if occurrence_id and knowledge_block_id:
            return f"occurrence-block:{occurrence_id}:{knowledge_block_id}"
        if asset_id:
            return f"asset:{asset_id}"
        return "image:unknown"

    @staticmethod
    def _trace_image_identity(trace: QuestionSourceTrace) -> str | None:
        snapshot = json_loads(trace.evidence_snapshot_json, {})
        image = question_image_evidence_service.extract_question_image(snapshot)
        if not image:
            return None
        reference_id = image.get("sourceImageReferenceId") or image.get("source_image_reference_id")
        knowledge_block_id = image.get("sourceKnowledgeBlockId") or image.get("source_knowledge_block_id")
        occurrence_id = image.get("sourceImageOccurrenceId") or image.get("source_image_occurrence_id")
        asset_id = image.get("sourceImageAssetId") or image.get("source_image_asset_id")
        if reference_id:
            return f"reference:{reference_id}"
        if asset_id and knowledge_block_id:
            return f"asset-block:{asset_id}:{knowledge_block_id}"
        if occurrence_id and knowledge_block_id:
            return f"occurrence-block:{occurrence_id}:{knowledge_block_id}"
        if asset_id:
            return f"asset:{asset_id}"
        return "image:unknown"

    async def check(
        self,
        db: AsyncSession,
        candidate: GeneratedQuestionCandidate,
        *,
        include_self: bool = False,
    ) -> dict[str, Any]:
        payload = candidate_to_payload(candidate)
        stem = str(payload.get("stem") or "")
        normalized_stem = normalize_text(stem)
        option_set = normalize_options(payload.get("options", []))
        kp_ids = set(payload.get("knowledge_point_ids", []))
        candidate_image_identity = self._candidate_image_identity(candidate)
        matches: list[dict[str, Any]] = []

        peers = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.tenant_id == candidate.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == candidate.generation_task_id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        for peer in peers:
            if peer.id == candidate.id and not include_self:
                continue
            if peer.status in {"REJECTED", "FAILED"}:
                continue
            peer_image_identity = self._candidate_image_identity(peer)
            if bool(candidate_image_identity) != bool(peer_image_identity):
                continue
            if candidate_image_identity and peer_image_identity and candidate_image_identity != peer_image_identity:
                continue
            peer_payload = candidate_to_payload(peer)
            level, score, reason = self._compare(
                stem,
                normalized_stem,
                option_set,
                kp_ids,
                str(peer_payload.get("stem") or ""),
                normalize_options(peer_payload.get("options", [])),
                set(peer_payload.get("knowledge_point_ids", [])),
            )
            if level:
                matches.append(
                    {
                        "level": level,
                        "score": score,
                        "reason": reason,
                        "targetType": "candidate",
                        "targetId": peer.id,
                        "status": peer.status,
                    }
                )

        questions = (
            await db.scalars(
                select(Question).where(
                    Question.tenant_id == candidate.tenant_id,
                    Question.deleted_at.is_(None),
                )
            )
        ).all()
        question_ids = [question.id for question in questions]
        image_identity_by_question: dict[str, str] = {}
        if question_ids:
            traces = (
                await db.scalars(
                    select(QuestionSourceTrace).where(
                        QuestionSourceTrace.tenant_id == candidate.tenant_id,
                        QuestionSourceTrace.question_id.in_(question_ids),
                    )
                )
            ).all()
            for trace in traces:
                identity = self._trace_image_identity(trace)
                if identity:
                    image_identity_by_question.setdefault(trace.question_id, identity)
        for question in questions:
            question_image_identity = image_identity_by_question.get(question.id)
            if bool(candidate_image_identity) != bool(question_image_identity):
                continue
            if candidate_image_identity and question_image_identity and candidate_image_identity != question_image_identity:
                continue
            level, score, reason = self._compare(
                stem,
                normalized_stem,
                option_set,
                kp_ids,
                question.stem,
                [],
                set(json_loads(question.knowledge_point_ids, [])),
            )
            if level:
                matches.append(
                    {
                        "level": level,
                        "score": score,
                        "reason": reason,
                        "targetType": "question",
                        "targetId": question.id,
                        "status": question.status,
                    }
                )
        level_order = {"EXACT_DUPLICATE": 3, "NEAR_DUPLICATE": 2, "POSSIBLE_DUPLICATE": 1}
        max_level = max((item["level"] for item in matches), key=lambda item: level_order[item], default=None)
        result = {
            "checkedAt": utcnow().isoformat(),
            "passed": max_level not in BLOCKING_DUPLICATE_LEVELS,
            "maxLevel": max_level,
            "matches": matches,
        }
        candidate.duplicate_check_result = json_dumps(result)
        return result

    def _compare(
        self,
        stem: str,
        normalized_stem: str,
        option_set: list[str],
        kp_ids: set[str],
        other_stem: str,
        other_option_set: list[str],
        other_kp_ids: set[str],
    ) -> tuple[str | None, float, str | None]:
        other_norm = normalize_text(other_stem)
        if normalized_stem and normalized_stem == other_norm:
            return "EXACT_DUPLICATE", 1.0, "题干规范化后完全相同"
        kp_overlap = bool(kp_ids and other_kp_ids and kp_ids & other_kp_ids)
        if option_set and option_set == other_option_set and normalized_stem and (kp_overlap or not other_kp_ids):
            ratio = SequenceMatcher(None, normalized_stem, other_norm).ratio()
            if ratio >= 0.72:
                return "NEAR_DUPLICATE", ratio, "题干相似且选项集合相同"
        ratio = SequenceMatcher(None, normalized_stem, other_norm).ratio() if normalized_stem or other_norm else 0.0
        if ratio >= 0.94 and (kp_overlap or not other_kp_ids):
            return "NEAR_DUPLICATE", ratio, "题干高度相似"
        if kp_overlap and ratio >= 0.72:
            return "POSSIBLE_DUPLICATE", ratio, "同一考点下题干相似"
        return None, ratio, None


class KnowledgePointCoverageService:
    async def summary(self, db: AsyncSession, task: QuestionGenerationTask) -> dict[str, Any]:
        rows = await self.matrix(db, task)
        total = len(rows)
        generated = sum(1 for row in rows if row["hasCandidate"])
        validated = sum(1 for row in rows if row["hasValidatedCandidate"])
        approved = sum(1 for row in rows if row["hasApprovedCandidate"])
        published = sum(1 for row in rows if row["hasPublishedQuestion"])
        return {
            "confirmedKnowledgePointCount": total,
            "generatedCoveredCount": generated,
            "validatedCoveredCount": validated,
            "approvedCoveredCount": approved,
            "publishedCoveredCount": published,
            "generatedCoverageRate": round(generated / total, 4) if total else 0,
            "validatedCoverageRate": round(validated / total, 4) if total else 0,
            "approvedCoverageRate": round(approved / total, 4) if total else 0,
            "publishedCoverageRate": round(published / total, 4) if total else 0,
        }

    async def matrix(self, db: AsyncSession, task: QuestionGenerationTask) -> list[dict[str, Any]]:
        points = (
            await db.scalars(
                select(DocumentKnowledgePoint)
                .where(
                    DocumentKnowledgePoint.generation_task_id == task.id,
                    DocumentKnowledgePoint.tenant_id == task.tenant_id,
                    DocumentKnowledgePoint.status == "CONFIRMED",
                    DocumentKnowledgePoint.deleted_at.is_(None),
                )
                .order_by(DocumentKnowledgePoint.sort_order.asc(), DocumentKnowledgePoint.created_at.asc())
            )
        ).all()
        candidates = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        sources = (
            await db.scalars(
                select(QuestionDocumentAiSource).where(
                    QuestionDocumentAiSource.generation_task_id == task.id,
                    QuestionDocumentAiSource.tenant_id == task.tenant_id,
                )
            )
        ).all()
        sources_by_point: dict[str, list[QuestionDocumentAiSource]] = defaultdict(list)
        for source in sources:
            sources_by_point[source.knowledge_point_id].append(source)
        candidates_by_point: dict[str, list[GeneratedQuestionCandidate]] = defaultdict(list)
        for candidate in candidates:
            payload = candidate_to_payload(candidate)
            correct_kp_ids = {
                option.get("knowledgePointId") or option.get("knowledge_point_id")
                for option in payload.get("options", [])
                if option.get("correct") is True
            }
            for point_id in correct_kp_ids:
                if point_id:
                    candidates_by_point[point_id].append(candidate)
        return [self._point_row(point, candidates_by_point.get(point.id, []), sources_by_point.get(point.id, [])) for point in points]

    def _point_row(
        self,
        point: DocumentKnowledgePoint,
        candidates: list[GeneratedQuestionCandidate],
        sources: list[QuestionDocumentAiSource],
    ) -> dict[str, Any]:
        has_candidate = bool(candidates)
        has_validated = any(self._is_validated(row) for row in candidates)
        has_approved = any(self._is_approved(row) for row in candidates)
        has_published = bool(sources) or any(row.status == "PUBLISHED" for row in candidates)
        if has_published:
            status = "PUBLISHED"
        elif has_approved:
            status = "APPROVED"
        elif has_validated:
            status = "PENDING_REVIEW"
        elif candidates and all(row.validation_status == "FAILED" or row.status == "FAILED" for row in candidates):
            status = "VALIDATION_FAILED"
        elif candidates:
            status = "CANDIDATE_GENERATED"
        else:
            status = "UNCOVERED"
        return {
            "knowledgePoint": {
                "id": point.id,
                "document_id": point.document_id,
                "page_id": point.page_id,
                "region_id": point.region_id,
                "category": point.category,
                "inspection_object": point.inspection_object,
                "inspection_action": point.inspection_action,
                "standard": point.standard,
                "knowledge_text": point.knowledge_text,
                "source_text": point.source_text,
                "source_locator": json_loads(point.source_locator, {}),
                "sort_order": point.sort_order,
            },
            "coverageStatus": status,
            "hasCandidate": has_candidate,
            "hasValidatedCandidate": has_validated,
            "hasApprovedCandidate": has_approved,
            "hasPublishedQuestion": has_published,
            "candidateIds": [row.id for row in candidates],
            "publishedQuestionIds": list({source.question_id for source in sources}),
        }

    def _is_validated(self, candidate: GeneratedQuestionCandidate) -> bool:
        return (
            candidate.status not in {"FAILED", "REJECTED"}
            and candidate.validation_status == "PASSED"
            and candidate.content_hash
            and candidate.content_hash == candidate.validated_content_hash
            and json_loads(candidate.duplicate_check_result, {}).get("maxLevel") not in BLOCKING_DUPLICATE_LEVELS
        )

    def _is_approved(self, candidate: GeneratedQuestionCandidate) -> bool:
        return self._is_validated(candidate) and candidate.status in {"APPROVED", "PUBLISHED"} and candidate.reviewed_content_hash == candidate.content_hash

    async def generate_missing(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user_id: str,
        *,
        knowledge_point_ids: list[str] | None = None,
        option_count: int = 4,
        force: bool = False,
    ) -> dict[str, Any]:
        rows = await self.matrix(db, task)
        selected = set(knowledge_point_ids or [])
        point_ids = [
            row["knowledgePoint"]["id"]
            for row in rows
            if (not selected or row["knowledgePoint"]["id"] in selected)
            and (force or row["coverageStatus"] in {"UNCOVERED", "VALIDATION_FAILED", "CANDIDATE_GENERATED"})
        ]
        if not point_ids:
            return {"created": [], "failed": [], "skipped": list(selected)}
        created = await QuestionCandidateGenerationService().generate_for_task(
            db,
            task,
            user_id,
            knowledge_point_ids=point_ids,
            option_count=option_count,
        )
        duplicate_service = QuestionDuplicateDetectionService()
        for candidate in created:
            ensure_candidate_hash(candidate)
            if candidate.validation_status == "PASSED":
                candidate.validated_content_hash = candidate.content_hash
            await duplicate_service.check(db, candidate)
        return {"created": [candidate_out(row) for row in created], "failed": [], "skipped": []}


class CandidateReviewService:
    async def edit(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
        data: dict[str, Any],
    ) -> GeneratedQuestionCandidate:
        if candidate.status == "PUBLISHED":
            raise HTTPException(status_code=409, detail="已发布候选题不能编辑")
        before = candidate_out(candidate)
        proposed = candidate_to_payload(candidate)
        if "stem" in data:
            proposed["stem"] = str(data["stem"]).strip()
        if "question_type" in data:
            proposed["question_type"] = str(data["question_type"])
        if "options" in data:
            proposed["options"] = data["options"]
        if "correct_answers" in data:
            proposed["correct_answers"] = data["correct_answers"]
        if "generation_mode" in data:
            proposed["generation_mode"] = data["generation_mode"]
        if "required_selection_count" in data:
            proposed["required_selection_count"] = data["required_selection_count"]
        validate_text_generation_mode_candidate_shape(proposed)
        if "stem" in data:
            candidate.stem = str(data["stem"]).strip()
        if "question_type" in data:
            candidate.question_type = str(data["question_type"])
        if "options" in data:
            candidate.options = json_dumps(data["options"])
        if "correct_answers" in data:
            candidate.correct_answers = json_dumps(data["correct_answers"])
        if "generation_mode" in data:
            candidate.generation_mode = data["generation_mode"]
        if "required_selection_count" in data:
            candidate.required_selection_count = data["required_selection_count"]
        if "knowledge_point_ids" in data:
            await self._ensure_points(db, task, data["knowledge_point_ids"])
            candidate.knowledge_point_ids = json_dumps(data["knowledge_point_ids"])
        if "source_evidence" in data:
            candidate.source_evidence = json_dumps(data["source_evidence"])
        candidate.content_version = (candidate.content_version or 1) + 1
        candidate.content_hash = compute_candidate_content_hash(candidate)
        candidate.validated_content_hash = None
        candidate.reviewed_content_hash = None
        candidate.validation_status = "PENDING"
        candidate.status = "DRAFT"
        candidate.reviewed_by = None
        candidate.reviewed_at = None
        candidate.review_comment = None
        candidate.updated_by = user.id
        existing = json_loads(candidate.validation_result, {})
        existing.setdefault("editHistory", []).append(
            {"editedAt": utcnow().isoformat(), "editedBy": user.id, "before": before, "after": data}
        )
        candidate.validation_result = json_dumps(existing)
        add_audit_log(db, user, "edit", "generated_question_candidate", candidate.id, before=before, after=data)
        return candidate

    async def validate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
    ) -> GeneratedQuestionCandidate:
        before = candidate_out(candidate)
        from app.services.image_knowledge_candidate_generation_service import ImageKnowledgeCandidateGenerationService
        from app.services.knowledge_block_candidate_generation_service import KnowledgeBlockCandidateGenerationService

        image_service = ImageKnowledgeCandidateGenerationService()
        knowledge_block_service = KnowledgeBlockCandidateGenerationService()
        if image_service.is_image_candidate(candidate):
            await image_service.revalidate_candidate(db, task, candidate)
        elif knowledge_block_service.is_knowledge_block_candidate(candidate):
            await knowledge_block_service.revalidate_candidate(db, task, candidate)
        else:
            await QuestionCandidateValidationOrchestrator().validate_candidate(db, task, candidate)
        candidate.content_hash = compute_candidate_content_hash(candidate)
        if candidate.validation_status == "PASSED":
            candidate.validated_content_hash = candidate.content_hash
        else:
            candidate.validated_content_hash = None
        await QuestionDuplicateDetectionService().check(db, candidate)
        add_audit_log(
            db,
            user,
            "validate",
            "generated_question_candidate",
            candidate.id,
            before={"status": before["status"], "validation_status": before["validation_status"]},
            after={"status": candidate.status, "validation_status": candidate.validation_status},
        )
        return candidate

    async def approve(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
        comment: str | None = None,
        *,
        allow_possible_duplicate: bool = True,
    ) -> GeneratedQuestionCandidate:
        self._ensure_approvable(candidate)
        normalized_stem = normalize_public_question_stem(candidate.stem)
        if normalized_stem != candidate.stem:
            candidate.stem = normalized_stem
            candidate.content_hash = compute_candidate_content_hash(candidate)
            candidate.validated_content_hash = candidate.content_hash
            candidate.duplicate_check_result = "{}"
        duplicate = await QuestionDuplicateDetectionService().check(db, candidate)
        if duplicate["maxLevel"] in BLOCKING_DUPLICATE_LEVELS:
            raise HTTPException(status_code=409, detail="存在阻塞级重复题")
        if duplicate["maxLevel"] == "POSSIBLE_DUPLICATE" and not allow_possible_duplicate:
            raise HTTPException(status_code=409, detail="存在疑似重复题")
        point_ids = json_loads(candidate.knowledge_point_ids, [])
        if point_ids:
            await self._ensure_points(db, task, point_ids)
        elif self._is_knowledge_block_candidate(candidate):
            await self._ensure_knowledge_blocks(db, task, candidate)
        else:
            raise HTTPException(status_code=422, detail="候选题必须关联至少一个考点或知识块")
        candidate.status = "APPROVED"
        candidate.reviewed_by = user.id
        candidate.reviewed_at = utcnow()
        candidate.review_comment = comment
        candidate.reviewed_content_hash = candidate.content_hash
        candidate.updated_by = user.id
        await CandidateStatisticsService().recalculate(db, task)
        add_audit_log(db, user, "approve", "generated_question_candidate", candidate.id, after=candidate_out(candidate))
        return candidate

    async def reject(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
        *,
        rejection_code: str,
        rejection_reason: str,
    ) -> GeneratedQuestionCandidate:
        if not rejection_reason.strip():
            raise HTTPException(status_code=422, detail="驳回原因不能为空")
        if candidate.status == "PUBLISHED":
            raise HTTPException(status_code=409, detail="已发布候选题不能驳回")
        before = candidate_out(candidate)
        candidate.status = "REJECTED"
        candidate.rejected_by = user.id
        candidate.rejected_at = utcnow()
        candidate.rejection_code = rejection_code
        candidate.rejection_reason = rejection_reason
        candidate.updated_by = user.id
        await CandidateStatisticsService().recalculate(db, task)
        add_audit_log(db, user, "reject", "generated_question_candidate", candidate.id, before=before, after=candidate_out(candidate), reason=rejection_reason)
        return candidate

    async def regenerate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
        *,
        reason: str | None = None,
    ) -> list[GeneratedQuestionCandidate]:
        point_ids = json_loads(candidate.knowledge_point_ids, [])
        if not point_ids:
            raise HTTPException(status_code=409, detail="原候选题没有可重新生成的考点")
        created = await QuestionCandidateGenerationService().generate_for_task(
            db,
            task,
            user.id,
            knowledge_point_ids=point_ids,
            option_count=4,
        )
        for row in created:
            row.parent_candidate_id = candidate.id
            row.regeneration_reason = reason
            ensure_candidate_hash(row)
            if row.validation_status == "PASSED":
                row.validated_content_hash = row.content_hash
            await QuestionDuplicateDetectionService().check(db, row)
        add_audit_log(
            db,
            user,
            "regenerate",
            "generated_question_candidate",
            candidate.id,
            after={"created": [row.id for row in created]},
            reason=reason,
        )
        return created

    def _ensure_approvable(self, candidate: GeneratedQuestionCandidate) -> None:
        ensure_candidate_hash(candidate)
        validate_text_generation_mode_candidate_shape(candidate)
        if candidate.status != "PENDING_REVIEW":
            raise HTTPException(status_code=409, detail="只有待审核候选题可以批准")
        if candidate.validation_status != "PASSED":
            raise HTTPException(status_code=409, detail="候选题未通过自动校验")
        if candidate.content_hash != candidate.validated_content_hash:
            raise HTTPException(status_code=409, detail="候选题内容已变化，必须重新校验")

    def _is_knowledge_block_candidate(self, candidate: GeneratedQuestionCandidate) -> bool:
        metadata = json_loads(candidate.model_metadata, {})
        evidence = json_loads(candidate.source_evidence, [])
        return (
            metadata.get("source") == "document_knowledge_blocks"
            or any(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id") for item in evidence)
            or bool(metadata.get("knowledgeBlockIds") or metadata.get("sourceKnowledgeBlockId") or metadata.get("source_knowledge_block_id"))
        )

    async def _ensure_knowledge_blocks(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> None:
        evidence = json_loads(candidate.source_evidence, [])
        block_ids = [
            str(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id"))
            for item in evidence
            if item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id")
        ]
        metadata = json_loads(candidate.model_metadata, {})
        metadata_ids = [str(item) for item in metadata.get("knowledgeBlockIds", [])]
        direct_metadata_ids = [
            str(item)
            for item in [metadata.get("sourceKnowledgeBlockId"), metadata.get("source_knowledge_block_id")]
            if item
        ]
        block_ids = list(dict.fromkeys([*block_ids, *metadata_ids, *direct_metadata_ids]))
        if not block_ids:
            raise HTTPException(status_code=422, detail="知识块候选题缺少 knowledgeBlockId 来源")
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .join(SourceDocument, SourceDocument.id == DocumentKnowledgeBlock.document_id)
                .where(
                    DocumentKnowledgeBlock.id.in_(block_ids),
                    DocumentKnowledgeBlock.tenant_id == task.tenant_id,
                    DocumentKnowledgeBlock.status == "CONFIRMED",
                    SourceDocument.generation_task_id == task.id,
                    SourceDocument.tenant_id == task.tenant_id,
                    SourceDocument.deleted_at.is_(None),
                )
            )
        ).all()
        if len(rows) != len(set(block_ids)):
            raise HTTPException(status_code=422, detail="候选题只能关联当前任务的已确认知识块")

    async def _ensure_points(self, db: AsyncSession, task: QuestionGenerationTask, point_ids: list[str]) -> None:
        if not point_ids:
            raise HTTPException(status_code=422, detail="候选题必须关联至少一个考点")
        rows = (
            await db.scalars(
                select(DocumentKnowledgePoint).where(
                    DocumentKnowledgePoint.id.in_(point_ids),
                    DocumentKnowledgePoint.generation_task_id == task.id,
                    DocumentKnowledgePoint.tenant_id == task.tenant_id,
                    DocumentKnowledgePoint.deleted_at.is_(None),
                )
            )
        ).all()
        if len(rows) != len(set(point_ids)) or any(row.status != "CONFIRMED" for row in rows):
            raise HTTPException(status_code=422, detail="候选题只能关联当前任务的已确认考点")


class CandidatePublishService:
    async def publish(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        user: User,
    ) -> dict[str, Any]:
        locked = await db.scalar(
            select(GeneratedQuestionCandidate)
            .where(
                GeneratedQuestionCandidate.id == candidate.id,
                GeneratedQuestionCandidate.tenant_id == candidate.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if locked is None:
            raise HTTPException(status_code=404, detail="候选题不存在")
        candidate = locked
        if candidate.status == "PUBLISHED" and candidate.published_question_id:
            return {
                "candidate": candidate_out(candidate),
                "questionId": candidate.published_question_id,
                "questionVersionId": candidate.published_question_version_id,
                "idempotent": True,
            }
        self._ensure_publishable(candidate)
        duplicate = await QuestionDuplicateDetectionService().check(db, candidate)
        if duplicate["maxLevel"] in BLOCKING_DUPLICATE_LEVELS:
            raise HTTPException(status_code=409, detail="存在阻塞级重复题，不能入库")
        payload = candidate_to_payload(candidate)
        options = payload.get("options", [])
        answer = candidate_answer_json(candidate)
        evidence = json_loads(candidate.source_evidence, [])
        first_evidence = evidence[0] if evidence else {}
        uses_knowledge_block_trace = self._is_knowledge_block_candidate(candidate)
        publish_question_type = normalize_candidate_question_type(candidate.question_type)
        copied_image_key: str | None = None
        try:
            question = Question(
                tenant_id=task.tenant_id,
                workshop_id=task.workshop_id,
                course_id=task.course_id,
                question_type=publish_question_type,
                stem=candidate.stem,
                answer=answer,
                accepted_answers="[]",
                analysis=None,
                difficulty=(task.difficulty_min + task.difficulty_max) / 2 if task else 0.5,
                score=1.0,
                required_selection_count=candidate.required_selection_count,
                status="published",
                source="DOCUMENT_AI",
                source_task_id=task.id,
                source_quote=first_evidence.get("sourceText"),
                source_document_id=None if uses_knowledge_block_trace else first_evidence.get("documentId") or candidate.source_document_id,
                source_page=first_evidence.get("sourcePage") or first_evidence.get("sourcePageIndex"),
                source_section_title=first_evidence.get("sectionTitle"),
                is_ai_generated=True,
                knowledge_point_ids=json_dumps(payload.get("knowledge_point_ids", [])),
                generation_prompt_version=candidate.generation_prompt_version,
                generation_time=candidate.generated_at,
                created_by=user.id,
            )
            db.add(question)
            await db.flush()
            version = QuestionVersion(
                tenant_id=task.tenant_id,
                question_id=question.id,
                version_number=1,
                question_type=publish_question_type,
                stem=candidate.stem,
                options=json_dumps([{"key": option_key(option, index), "text": option_text(option)} for index, option in enumerate(options)]),
                answer=answer,
                accepted_answers="[]",
                analysis=None,
                difficulty=question.difficulty,
                score=question.score,
                required_selection_count=candidate.required_selection_count,
                created_by_model="document-ai",
                prompt_version=candidate.generation_prompt_version,
                source_quote=question.source_quote,
                source_document_id=question.source_document_id,
                source_page=question.source_page,
                source_section_title=question.source_section_title,
                created_by=user.id,
            )
            db.add(version)
            await db.flush()
            question_image = await question_image_evidence_service.copy_image_for_question_version(
                db,
                candidate=candidate,
                question=question,
                question_version=version,
                task_id=task.id,
                tenant_id=task.tenant_id,
            )
            copied_image_key = question_image["storageKey"] if question_image else None
            correct_keys = {str(item).upper() for item in json_loads(candidate.correct_answers, [])}
            for index, option in enumerate(options):
                key = option_key(option, index)
                db.add(
                    QuestionOption(
                        tenant_id=task.tenant_id,
                        question_id=question.id,
                        question_version_id=version.id,
                        option_key=key,
                        content=option_text(option),
                        sort_order=index,
                        is_correct=key in correct_keys,
                        created_by=user.id,
                    )
                )
            points = await self._load_points(db, task, payload.get("knowledge_point_ids", []))
            evidence_by_point = {
                item.get("knowledgePointId") or item.get("knowledge_point_id"): item for item in evidence
            }
            for point in points:
                item = evidence_by_point.get(point.id, {})
                db.add(
                    QuestionDocumentAiSource(
                        tenant_id=task.tenant_id,
                        question_id=question.id,
                        question_version_id=version.id,
                        candidate_id=candidate.id,
                        generation_task_id=task.id,
                        knowledge_point_id=point.id,
                        document_id=item.get("documentId") or point.document_id,
                        page_id=item.get("pageId") or point.page_id,
                        region_id=item.get("regionId") or point.region_id,
                        source_text_snapshot=item.get("sourceText") or point.source_text,
                        source_locator_snapshot=json_dumps(json_loads(point.source_locator, {})),
                        knowledge_point_snapshot=json_dumps(knowledge_point_snapshot(point)),
                        candidate_snapshot=json_dumps(candidate_out(candidate)),
                        published_by=user.id,
                    )
                )
            await self._create_source_traces(db, task, candidate, question, version, user, question_image=question_image)
            candidate.status = "PUBLISHED"
            candidate.published_question_id = question.id
            candidate.published_question_version_id = version.id
            candidate.published_by = user.id
            candidate.published_at = utcnow()
            candidate.updated_by = user.id
            await CandidateStatisticsService().recalculate(db, task)
            add_audit_log(
                db,
                user,
                "publish",
                "generated_question_candidate",
                candidate.id,
                after={"question_id": question.id, "question_version_id": version.id},
            )
            return {
                "candidate": candidate_out(candidate),
                "questionId": question.id,
                "questionVersionId": version.id,
                "idempotent": False,
            }
        except Exception:
            if copied_image_key:
                try:
                    await remove_object(copied_image_key)
                except Exception as cleanup_exc:  # noqa: BLE001
                    logger.warning("failed to clean copied question image %s: %s", copied_image_key, cleanup_exc)
            raise

    def _ensure_publishable(self, candidate: GeneratedQuestionCandidate) -> None:
        ensure_candidate_hash(candidate)
        validate_text_generation_mode_candidate_shape(candidate)
        if candidate.status != "APPROVED":
            raise HTTPException(status_code=409, detail="只有已批准候选题可以入库")
        if candidate.validation_status != "PASSED":
            raise HTTPException(status_code=409, detail="候选题未通过自动校验")
        if candidate.content_hash != candidate.validated_content_hash or candidate.content_hash != candidate.reviewed_content_hash:
            raise HTTPException(status_code=409, detail="候选题内容与校验或审核版本不一致")

    def _is_knowledge_block_candidate(self, candidate: GeneratedQuestionCandidate) -> bool:
        metadata = json_loads(candidate.model_metadata, {})
        evidence = json_loads(candidate.source_evidence, [])
        return (
            metadata.get("source") == "document_knowledge_blocks"
            or any(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id") for item in evidence)
            or bool(metadata.get("knowledgeBlockIds") or metadata.get("sourceKnowledgeBlockId") or metadata.get("source_knowledge_block_id"))
        )

    async def _load_knowledge_blocks_for_candidate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> dict[str, DocumentKnowledgeBlock]:
        evidence = json_loads(candidate.source_evidence, [])
        block_ids = [
            str(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id"))
            for item in evidence
            if item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id")
        ]
        metadata_ids = [str(item) for item in json_loads(candidate.model_metadata, {}).get("knowledgeBlockIds", [])]
        metadata = json_loads(candidate.model_metadata, {})
        direct_metadata_ids = [
            str(item)
            for item in [metadata.get("sourceKnowledgeBlockId"), metadata.get("source_knowledge_block_id")]
            if item
        ]
        block_ids = list(dict.fromkeys([*block_ids, *metadata_ids, *direct_metadata_ids]))
        if not block_ids:
            raise HTTPException(status_code=409, detail="知识块候选题缺少 knowledgeBlockId 来源")
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .join(SourceDocument, SourceDocument.id == DocumentKnowledgeBlock.document_id)
                .where(
                    DocumentKnowledgeBlock.id.in_(block_ids),
                    DocumentKnowledgeBlock.tenant_id == task.tenant_id,
                    DocumentKnowledgeBlock.status == "CONFIRMED",
                    SourceDocument.generation_task_id == task.id,
                    SourceDocument.tenant_id == task.tenant_id,
                    SourceDocument.deleted_at.is_(None),
                )
            )
        ).all()
        if len(rows) != len(set(block_ids)):
            raise HTTPException(status_code=409, detail="知识块候选题包含无效、跨租户或未确认知识块")
        return {row.id: row for row in rows}

    async def _create_source_traces(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
        question: Question,
        version: QuestionVersion,
        user: User,
        *,
        question_image: dict[str, Any] | None = None,
    ) -> None:
        if not self._is_knowledge_block_candidate(candidate):
            return
        block_by_id = await self._load_knowledge_blocks_for_candidate(db, task, candidate)
        evidence = json_loads(candidate.source_evidence, [])
        evidence_by_block = {
            str(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id")): item
            for item in evidence
            if item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id")
        }
        for block_id, block in block_by_id.items():
            item = evidence_by_block.get(block_id, {})
            visual_block_ids = item.get("sourceBlockIds") or json_loads(block.source_block_ids_json, [])
            source_kind = "knowledge_block"
            source_locator = {
                "document_id": block.document_id,
                "page_id": block.page_id,
                "page_number": block.page_number,
                "bbox": json_loads(block.bbox_json, []),
                "source_block_ids": visual_block_ids,
            }
            snapshot = {
                "knowledge_block_id": block.id,
                "inspection_object": block.inspection_object,
                "inspection_action": block.inspection_action,
                "standard": block.standard,
                "acceptance_criteria": block.acceptance_criteria,
                "defect_type": block.defect_type,
                "quality_status": block.quality_status,
                "quality_issues": json_loads(block.quality_issues_json, []),
                "source_text": block.source_text,
                "candidate": candidate_out(candidate),
                "evidence": item,
            }
            if question_image and block_id == question_image.get("sourceKnowledgeBlockId"):
                image_snapshot, image_locator = question_image_evidence_service.build_image_trace_payload(question_image)
                source_kind = "document_ai_image"
                source_locator.update(image_locator)
                safe_item = dict(item)
                safe_item.pop("imageStorageKey", None)
                safe_item.pop("image_storage_key", None)
                safe_candidate = candidate_out(candidate)
                for evidence_item in safe_candidate.get("source_evidence", []) or []:
                    if isinstance(evidence_item, dict):
                        evidence_item.pop("imageStorageKey", None)
                        evidence_item.pop("image_storage_key", None)
                snapshot["evidence"] = safe_item
                snapshot["candidate"] = safe_candidate
                snapshot.update(image_snapshot)
            db.add(
                QuestionSourceTrace(
                    tenant_id=task.tenant_id,
                    question_id=question.id,
                    question_version_id=version.id,
                    candidate_id=candidate.id,
                    source_kind=source_kind,
                    source_document_id=block.document_id,
                    source_page=block.page_number,
                    knowledge_block_id=block.id,
                    visual_block_ids_json=json_dumps(visual_block_ids),
                    source_text=block.source_text or block.standard or block.acceptance_criteria,
                    source_locator_json=json_dumps(source_locator),
                    evidence_snapshot_json=json_dumps(snapshot),
                )
            )

    async def _load_points(
        self, db: AsyncSession, task: QuestionGenerationTask, point_ids: list[str]
    ) -> list[DocumentKnowledgePoint]:
        rows = (
            await db.scalars(
                select(DocumentKnowledgePoint).where(
                    DocumentKnowledgePoint.id.in_(point_ids or [""]),
                    DocumentKnowledgePoint.generation_task_id == task.id,
                    DocumentKnowledgePoint.tenant_id == task.tenant_id,
                    DocumentKnowledgePoint.status == "CONFIRMED",
                    DocumentKnowledgePoint.deleted_at.is_(None),
                )
            )
        ).all()
        if len(rows) != len(set(point_ids)):
            raise HTTPException(status_code=409, detail="发布候选题包含无效或未确认考点")
        return list(rows)


async def batch_result(candidate_ids: list[str], handler) -> dict[str, Any]:
    items = []
    success_count = 0
    for candidate_id in candidate_ids:
        try:
            result = await handler(candidate_id)
            items.append({"candidateId": candidate_id, "success": True, "data": result})
            success_count += 1
        except HTTPException as exc:
            items.append({"candidateId": candidate_id, "success": False, "reason": exc.detail})
    return {"successCount": success_count, "failedCount": len(candidate_ids) - success_count, "items": items}
