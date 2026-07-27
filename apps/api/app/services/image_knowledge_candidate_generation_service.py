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

from app.core.image_generation_modes import (
    LEGACY_IMAGE_SINGLE_FOUR,
    ImageGenerationModeSpec,
    get_image_generation_mode_spec,
    get_legacy_image_single_four_spec,
    normalize_image_generation_mode,
)
from app.core.text_generation_modes import QuestionGenerationDifficulty, normalize_question_generation_difficulty
from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)

PROMPT_VERSION = "image-knowledge-candidate-v2"
VALIDATOR_VERSION = "image-knowledge-validator-v2"
IMAGE_QUESTION_MODE = "IMAGE_TO_TEXT"
MIN_OPTION_CHARS = 2
MAX_OPTION_CHARS = 48
EASY_MAX_STEM_CJK_CHARS = 20
EASY_MAX_OPTION_CJK_CHARS = 12
EASY_FORBIDDEN_BINARY_OPTIONS = {"正确", "错误", "合格", "不合格", "是", "否"}
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
EASY_NON_VISUAL_KNOWLEDGE_TYPES = {"PERSONNEL_ENVIRONMENT_REQUIREMENT", "INSPECTION_WORKFLOW", "INSPECTION_PROCEDURE"}
EASY_NON_VISUAL_TERMS = ("人员资质", "检验人员", "检验环境", "场地", "视力", "培训", "荧灯", "光照", "动作顺序", "检验顺序", "检验流程")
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


def issue(code: str, field: str, reason: str, *, severity: str = "error") -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": False, "severity": severity}


def has_blocking_issues(issues: list[dict[str, Any]]) -> bool:
    return any(item.get("severity") != "warning" for item in issues)


def easy_focus_text(value: str | None) -> str:
    focus = re.sub(r"[（(].*?[）)]", "", str(value or "")).strip(" \t\r\n，,。.;；")
    result: list[str] = []
    cjk_count = 0
    for char in focus:
        if CJK_RE.fullmatch(char):
            if cjk_count >= 8:
                break
            cjk_count += 1
        result.append(char)
    return "".join(result).strip()


def supports_easy_visual_source(
    *,
    knowledge_type: str | None,
    inspection_object: str | None,
    inspection_action: str | None,
    standard: str | None,
) -> bool:
    if str(knowledge_type or "").strip().upper() in EASY_NON_VISUAL_KNOWLEDGE_TYPES:
        return False
    source = f"{inspection_object or ''} {inspection_action or ''} {standard or ''}"
    if any(term.lower() in source.lower() for term in EASY_NON_VISUAL_TERMS):
        return False
    return not bool(re.search(r"(?:≥|≤|\d+(?:\.\d+)?\s*(?:lux|mm|cm|次|度|%))", source, re.IGNORECASE))


@dataclass(frozen=True)
class ImageReferenceBundle:
    reference: SourceDocumentImageReference
    asset: SourceDocumentImageAsset
    occurrence: SourceDocumentImageOccurrence
    block: DocumentKnowledgeBlock


@dataclass(frozen=True)
class ImageQuestionScope:
    """One displayed image and only the confirmed knowledge bound to it."""

    bundles: tuple[ImageReferenceBundle, ...]

    @property
    def primary(self) -> ImageReferenceBundle:
        return self.bundles[0]

    @property
    def block_ids(self) -> set[str]:
        return {bundle.block.id for bundle in self.bundles}

    @property
    def reference_ids(self) -> set[str]:
        return {bundle.reference.id for bundle in self.bundles}


class ImageKnowledgeCandidateValidationService:
    """Strict validation for generated image evidence candidates."""

    def validate(
        self,
        payload: dict[str, Any],
        scope: ImageQuestionScope,
        spec: ImageGenerationModeSpec | None = None,
        *,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        spec = spec or self._spec_from_payload(payload)
        difficulty = normalize_question_generation_difficulty(difficulty)
        metadata = payload.get("modelMetadata") or {}
        evidence = payload.get("sourceEvidence") or []
        evidence_item = evidence[0] if evidence else {}
        focus_block_id = str(metadata.get("sourceKnowledgeBlockId") or "")
        focus_reference_id = str(metadata.get("sourceImageReferenceId") or "")
        focus_bundle = next(
            (
                bundle
                for bundle in scope.bundles
                if bundle.block.id == focus_block_id and bundle.reference.id == focus_reference_id
            ),
            None,
        )

        if payload.get("optionCount") != spec.option_count:
            issues.append(issue("OPTION_COUNT_INVALID", "optionCount", f"图片候选题必须是 {spec.option_count} 个选项"))
        if payload.get("questionType") != spec.question_type:
            issues.append(issue("QUESTION_TYPE_INVALID", "questionType", "图片候选题题型与生成模式不一致"))
        if payload.get("requiredSelectionCount") not in {None, spec.required_selection_count}:
            issues.append(issue("REQUIRED_SELECTION_COUNT_INVALID", "requiredSelectionCount", "必选数量与生成模式不一致"))
        if metadata.get("imageQuestionMode") != IMAGE_QUESTION_MODE:
            issues.append(issue("IMAGE_MODE_INVALID", "modelMetadata.imageQuestionMode", "缺少 IMAGE_TO_TEXT 标记"))
        payload_generation_mode = payload.get("generationMode") or payload.get("generation_mode") or metadata.get("generationMode") or metadata.get("generation_mode")
        if spec.persist_generation_mode and payload_generation_mode != spec.generation_mode:
            issues.append(issue("GENERATION_MODE_INVALID", "modelMetadata.generationMode", "图片生成模式缺失或不一致"))
        if focus_bundle is None:
            issues.append(issue("IMAGE_SCOPE_MISMATCH", "modelMetadata", "题目来源必须属于当前图片及其绑定知识块"))
            focus_bundle = scope.primary
        if focus_bundle.reference.review_status != "CONFIRMED":
            issues.append(issue("IMAGE_REFERENCE_NOT_CONFIRMED", "sourceImageReferenceId", "图片绑定必须已确认"))
        if focus_bundle.block.status != "CONFIRMED":
            issues.append(issue("KNOWLEDGE_BLOCK_NOT_CONFIRMED", "sourceKnowledgeBlockId", "知识块必须已确认"))
        if not focus_bundle.asset.storage_key:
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
        expected_keys = [chr(65 + index) for index in range(spec.option_count)]
        if keys != expected_keys or len(options) != spec.option_count:
            issues.append(issue("OPTIONS_INVALID", "options", f"选项必须是 {'/'.join(expected_keys)} 共 {spec.option_count} 项"))
        if self._looks_non_chinese(str(payload.get("stem") or "")):
            issues.append(issue("LANGUAGE_MISMATCH", "stem", "题干必须使用中文"))
        normalized_options = [normalize_text(text) for text in option_texts]
        if len(set(normalized_options)) != spec.option_count:
            issues.append(issue("OPTION_DUPLICATE", "options", "选项文本不得重复"))
        for index, text in enumerate(option_texts):
            field = f"options.{keys[index] or index}"
            norm = normalized_options[index]
            if self._looks_non_chinese(text):
                issues.append(issue("LANGUAGE_MISMATCH", field, "选项必须使用中文"))
            if len(norm) < MIN_OPTION_CHARS:
                issues.append(issue("OPTION_TOO_SHORT", field, "选项过短"))
            if len(norm) > MAX_OPTION_CHARS:
                issues.append(issue("OPTION_TOO_LONG", field, "选项长度偏长，建议人工审核时压缩", severity="warning"))
            if self._is_weak_distractor(text):
                issues.append(issue("WEAK_DISTRACTOR", field, "选项疑似粗暴反向或无效干扰表达，建议人工复核", severity="warning"))
            option_block_id = str(options[index].get("knowledgeBlockId") or "")
            if option_block_id and option_block_id not in scope.block_ids:
                issues.append(
                    issue(
                        "OPTION_OUTSIDE_IMAGE_KNOWLEDGE",
                        field,
                        "选项引用了当前图片题知识块之外的内容",
                    )
                )
        if len(correct_answers) != spec.correct_answer_count or len(set(correct_answers)) != len(correct_answers):
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", f"正确答案必须为 {spec.correct_answer_count} 个"))
        elif any(key not in keys for key in correct_answers):
            issues.append(issue("ANSWER_KEY_INVALID", "correctAnswers", "正确答案 key 必须存在于选项中"))
        else:
            correct_indexes = {keys.index(key) for key in correct_answers}
            correct_texts = [option_texts[index] for index in correct_indexes]
            for index, text in enumerate(option_texts):
                if index in correct_indexes or any(self._is_same_topic(correct_text, text) for correct_text in correct_texts):
                    continue
                issues.append(
                    issue(
                        "OPTION_TOPIC_MISMATCH",
                        f"options.{keys[index] or index}",
                        "选项与当前检验对象或检验要求不属于同一语义范围",
                    )
                )

        if spec.generation_mode == "IMAGE_BINARY_SINGLE" and difficulty == QuestionGenerationDifficulty.EASY:
            issues.extend(self._validate_easy(payload, options, keys))

        return {"passed": not has_blocking_issues(issues), "issues": issues, "validatorVersion": VALIDATOR_VERSION}

    def _validate_easy(
        self,
        payload: dict[str, Any],
        options: list[dict[str, Any]],
        keys: list[str],
    ) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        if len(CJK_RE.findall(str(payload.get("stem") or ""))) > EASY_MAX_STEM_CJK_CHARS:
            issues.append(issue("EASY_IMAGE_STEM_TOO_LONG", "stem", "图片简单题题干最多包含 20 个汉字"))
        for index, option in enumerate(options):
            text = str(option.get("content") or "")
            if len(CJK_RE.findall(text)) > EASY_MAX_OPTION_CJK_CHARS:
                key = keys[index] if index < len(keys) and keys[index] else str(index)
                issues.append(
                    issue(
                        "EASY_IMAGE_OPTION_TOO_LONG",
                        f"options.{key}",
                        "图片简单题每个选项最多包含 12 个汉字",
                    )
                )

        metadata = payload.get("modelMetadata") or {}
        evidence = payload.get("sourceEvidence") or []
        occurrence_ids = self._source_ids(
            metadata,
            evidence,
            singular=("sourceImageOccurrenceId", "source_image_occurrence_id"),
            plural=("imageOccurrenceIds", "image_occurrence_ids"),
        )
        asset_ids = self._source_ids(
            metadata,
            evidence,
            singular=("sourceImageAssetId", "source_image_asset_id"),
            plural=("imageAssetIds", "image_asset_ids"),
        )
        block_ids = self._source_ids(
            metadata,
            evidence,
            singular=("sourceKnowledgeBlockId", "source_knowledge_block_id", "knowledgeBlockId", "knowledge_block_id"),
            plural=("sourceKnowledgeBlockIds", "source_knowledge_block_ids", "knowledgeBlockIds", "knowledge_block_ids"),
        )
        block_ids.update(
            str(option.get("knowledgeBlockId") or option.get("knowledge_block_id"))
            for option in options
            if option.get("knowledgeBlockId") or option.get("knowledge_block_id")
        )
        valid_evidence = [
            item
            for item in evidence
            if isinstance(item, dict)
            and (item.get("sourceImageOccurrenceId") or item.get("source_image_occurrence_id"))
            and (item.get("sourceImageAssetId") or item.get("source_image_asset_id"))
            and (
                item.get("sourceKnowledgeBlockId")
                or item.get("source_knowledge_block_id")
                or item.get("knowledgeBlockId")
                or item.get("knowledge_block_id")
            )
        ]
        if len(evidence) != 1 or len(valid_evidence) != 1 or len(occurrence_ids) != 1 or len(asset_ids) != 1 or len(block_ids) != 1:
            issues.append(
                issue(
                    "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS",
                    "sourceEvidence",
                    "图片简单题必须且只能引用一个图片位置、图片资产和来源知识块",
                )
            )
        evidence_item = valid_evidence[0] if valid_evidence else {}
        inspection_object = evidence_item.get("inspectionObject") or evidence_item.get("inspection_object")
        if not supports_easy_visual_source(
            knowledge_type=evidence_item.get("knowledgeType") or evidence_item.get("knowledge_type"),
            inspection_object=inspection_object,
            inspection_action=evidence_item.get("inspectionAction") or evidence_item.get("inspection_action"),
            standard=evidence_item.get("standard") or evidence_item.get("sourceText") or evidence_item.get("source_text"),
        ):
            issues.append(
                issue(
                    "EASY_IMAGE_SOURCE_NOT_VISUAL",
                    "sourceEvidence",
                    "图片简单题来源必须能够通过当前图片直接观察判断",
                )
            )
        focus = easy_focus_text(inspection_object)
        if not focus or normalize_text(focus) not in normalize_text(payload.get("stem")):
            issues.append(
                issue(
                    "EASY_IMAGE_STEM_AMBIGUOUS",
                    "stem",
                    "图片简单题题干必须明确写出当前检验对象",
                )
            )
        return issues

    @staticmethod
    def _source_ids(
        metadata: dict[str, Any],
        evidence: list[Any],
        *,
        singular: tuple[str, ...],
        plural: tuple[str, ...],
    ) -> set[str]:
        values: set[str] = set()
        for source in [metadata, *(item for item in evidence if isinstance(item, dict))]:
            for field in singular:
                if source.get(field):
                    values.add(str(source[field]))
            for field in plural:
                raw = source.get(field) or []
                raw_values = raw if isinstance(raw, list) else [raw]
                values.update(str(item) for item in raw_values if item)
        return values

    def _spec_from_payload(self, payload: dict[str, Any]) -> ImageGenerationModeSpec:
        metadata = payload.get("modelMetadata") or {}
        generation_mode = payload.get("generationMode") or payload.get("generation_mode") or metadata.get("generationMode") or metadata.get("generation_mode")
        normalized = normalize_image_generation_mode(generation_mode)
        if normalized:
            return get_image_generation_mode_spec(normalized)
        return get_legacy_image_single_four_spec()

    def _is_weak_distractor(self, text: str) -> bool:
        return any(term in text for term in WEAK_DISTRACTOR_TERMS)

    def _is_same_topic(self, correct_text: str, option_text: str) -> bool:
        correct = normalize_text(correct_text)
        option = normalize_text(option_text)
        if not correct or not option:
            return False
        shared_chars = set(correct) & set(option)
        return len(shared_chars) >= 2 or SequenceMatcher(None, correct, option).ratio() >= 0.22

    def _looks_non_chinese(self, text: str) -> bool:
        if re.search(r"[\u4e00-\u9fff]", text):
            return False
        return bool(re.search(r"[A-Za-z]{8,}", text))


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
        generation_mode: str | None = None,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
        max_candidates: int = 20,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        spec = self._resolve_generation_mode_spec(generation_mode, option_count)
        difficulty = normalize_question_generation_difficulty(difficulty)
        if difficulty == QuestionGenerationDifficulty.EASY and spec.generation_mode != "IMAGE_BINARY_SINGLE":
            raise HTTPException(status_code=422, detail="EASY 难度当前仅支持 IMAGE_BINARY_SINGLE")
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
        existing_variant_keys = await self._existing_variant_keys(db, task)
        scopes = self._group_image_scopes(bundles)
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
            "imageScopeCount": len(scopes),
            "generationMode": spec.generation_mode if spec.persist_generation_mode else None,
            "difficulty": difficulty.value,
            "optionCount": spec.option_count,
            "requiredSelectionCount": spec.required_selection_count if spec.persist_generation_mode else None,
        }

        for scope in scopes:
            if len(created) >= max_candidates:
                break
            variants = self._scope_payloads(scope, spec, difficulty=difficulty)
            if not variants:
                stats["skippedInsufficientDistractors"] += 1
                continue
            for payload in variants:
                if len(created) >= max_candidates:
                    break
                variant_key = self._variant_key(payload)
                if variant_key in existing_variant_keys:
                    stats["skippedDuplicate"] += 1
                    continue
                validation = self.validator.validate(payload, scope, spec, difficulty=difficulty)
                if not validation["passed"]:
                    stats["skippedValidationFailed"] += 1
                    continue
                payload_hash = candidate_hash(payload)
                candidate = GeneratedQuestionCandidate(
                    tenant_id=task.tenant_id,
                    generation_task_id=task.id,
                    source_document_id=None,
                    question_type=spec.question_type,
                    stem=payload["stem"],
                    options=json_dumps(payload["options"]),
                    correct_answers=json_dumps(payload["correctAnswers"]),
                    generation_mode=spec.generation_mode if spec.persist_generation_mode else None,
                    required_selection_count=spec.required_selection_count if spec.persist_generation_mode else None,
                    status="PENDING_REVIEW",
                    validation_status="PASSED",
                    validation_result=json_dumps(
                        {
                            "difficulty": difficulty.value,
                            "imageKnowledgeCandidateValidation": validation,
                        }
                    ),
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
                existing_variant_keys.add(variant_key)
                await db.flush()

        if created:
            await self._supersede_legacy_candidates(
                db,
                task,
                created_by=created_by,
                reference_ids={
                    str(reference_id)
                    for candidate in created
                    for reference_id in json_loads(candidate.model_metadata, {}).get("imageReferenceIds", [])
                },
            )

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

    def _resolve_generation_mode_spec(self, generation_mode: str | None, option_count: int) -> ImageGenerationModeSpec:
        normalized = normalize_image_generation_mode(generation_mode)
        if normalized:
            try:
                spec = get_image_generation_mode_spec(normalized)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"非法 generation_mode: {generation_mode}") from exc
            if option_count != spec.option_count:
                raise HTTPException(status_code=422, detail="option_count 与 generation_mode 不一致")
            return spec
        if option_count != 4:
            raise HTTPException(status_code=422, detail="旧二选一生成链路已清理，option_count=2 必须显式使用 IMAGE_BINARY_SINGLE")
        return get_legacy_image_single_four_spec()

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

    async def _existing_variant_keys(self, db: AsyncSession, task: QuestionGenerationTask) -> set[str]:
        rows = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        variant_keys: set[str] = set()
        for row in rows:
            metadata = json_loads(row.model_metadata, {})
            if metadata.get("imageQuestionMode") != IMAGE_QUESTION_MODE:
                continue
            reference_id = metadata.get("sourceImageReferenceId") or metadata.get("source_image_reference_id")
            variant = metadata.get("imageQuestionVariant") or metadata.get("image_question_variant") or "standard_requirement"
            mode = row.generation_mode or metadata.get("generationMode") or metadata.get("generation_mode") or LEGACY_IMAGE_SINGLE_FOUR
            difficulty = normalize_question_generation_difficulty(metadata.get("difficulty")).value
            unit_key = metadata.get("imageQuestionUnitKey") or metadata.get("image_question_unit_key")
            if not unit_key:
                source_block_ids = metadata.get("sourceKnowledgeBlockIds") or metadata.get("knowledgeBlockIds") or []
                if not source_block_ids and metadata.get("sourceKnowledgeBlockId"):
                    source_block_ids = [metadata["sourceKnowledgeBlockId"]]
                unit_key = ":".join(sorted(str(item) for item in source_block_ids if item)) or reference_id
            if reference_id and unit_key:
                variant_keys.add(f"{mode}:{difficulty}:{reference_id}:{variant}:{unit_key}")
        return variant_keys

    def _group_image_scopes(self, bundles: list[ImageReferenceBundle]) -> list[ImageQuestionScope]:
        grouped: dict[str, list[ImageReferenceBundle]] = {}
        for bundle in bundles:
            grouped.setdefault(bundle.occurrence.id, []).append(bundle)
        return [ImageQuestionScope(tuple(group)) for group in grouped.values()]

    def _scope_payloads(
        self,
        scope: ImageQuestionScope,
        spec: ImageGenerationModeSpec,
        *,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> list[dict[str, Any]]:
        eligible: list[ImageReferenceBundle] = []
        seen_focuses: set[str] = set()
        for bundle in scope.bundles:
            if difficulty == QuestionGenerationDifficulty.EASY and not supports_easy_visual_source(
                knowledge_type=bundle.block.knowledge_type,
                inspection_object=bundle.block.inspection_object,
                inspection_action=bundle.block.inspection_action,
                standard=bundle.block.standard or bundle.block.acceptance_criteria or bundle.block.source_text,
            ):
                continue
            correct_text = self._answer_text(bundle.block)
            focus = self._question_focus(bundle.block)
            focus_key = normalize_text(f"{focus}:{correct_text}")
            if not focus or not self._is_option_text_valid(correct_text) or focus_key in seen_focuses:
                continue
            seen_focuses.add(focus_key)
            eligible.append(bundle)

        if spec.correct_answer_count == 2:
            return self._four_choose_two_scope_payloads(scope, eligible, spec, difficulty=difficulty)

        payloads: list[dict[str, Any]] = []
        for bundle in eligible[:3]:
            correct_text = self._answer_text(bundle.block)
            if difficulty == QuestionGenerationDifficulty.EASY:
                correct_text = self._easy_answer_text(bundle.block)
                if not correct_text:
                    continue
            distractors = self._focused_distractors(bundle.block, correct_text)
            if difficulty == QuestionGenerationDifficulty.EASY:
                distractors = [
                    item
                    for item in distractors
                    if len(CJK_RE.findall(str(item["content"]))) <= EASY_MAX_OPTION_CJK_CHARS
                    and normalize_text(str(item["content"])) not in EASY_FORBIDDEN_BINARY_OPTIONS
                ]
            required_distractors = spec.option_count - spec.correct_answer_count
            if len(distractors) < required_distractors:
                continue
            focus = self._question_focus(bundle.block)
            action = self._field_text(bundle.block.inspection_action)
            action_text = f"{action}时" if action else ""
            stem = (
                self._easy_stem(bundle.block, correct_text)
                if difficulty == QuestionGenerationDifficulty.EASY
                else f"观察图片中的“{focus}”，{action_text}下列哪项符合检验要求？"
            )
            payloads.append(
                self._payload(
                    scope,
                    bundle,
                    spec,
                    correct_text,
                    distractors[:required_distractors],
                    variant="knowledge_focus",
                    stem=stem,
                    difficulty=difficulty,
                )
            )
        return payloads

    def _four_choose_two_scope_payloads(
        self,
        scope: ImageQuestionScope,
        eligible: list[ImageReferenceBundle],
        spec: ImageGenerationModeSpec,
        *,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> list[dict[str, Any]]:
        if len(eligible) < spec.correct_answer_count:
            return []
        payloads: list[dict[str, Any]] = []
        used_pairs: set[str] = set()
        for first_index, first in enumerate(eligible):
            for second in eligible[first_index + 1 :]:
                first_text = self._answer_text(first.block)
                second_text = self._answer_text(second.block)
                pair_key = "|".join(sorted([normalize_text(first_text), normalize_text(second_text)]))
                if not pair_key or pair_key in used_pairs or normalize_text(first_text) == normalize_text(second_text):
                    continue
                distractors = self._paired_distractors(first, first_text, second, second_text)
                if len(distractors) < spec.option_count - spec.correct_answer_count:
                    continue
                focuses = list(dict.fromkeys([self._question_focus(first.block), self._question_focus(second.block)]))
                focus_text = "、".join(item for item in focuses if item) or "图片所示部位"
                stem = f"观察图片中的“{focus_text}”，下列哪两项符合检验要求？"
                payloads.append(
                    self._multi_answer_payload(
                        scope,
                        [first, second],
                        spec,
                        [first_text, second_text],
                        distractors[: spec.option_count - spec.correct_answer_count],
                        variant="knowledge_focus",
                        stem=stem,
                        difficulty=difficulty,
                    )
                )
                used_pairs.add(pair_key)
                if len(payloads) >= 3:
                    return payloads
        return payloads

    def _paired_distractors(
        self,
        first: ImageReferenceBundle,
        first_text: str,
        second: ImageReferenceBundle,
        second_text: str,
    ) -> list[dict[str, str | None]]:
        used = {normalize_text(first_text), normalize_text(second_text)}
        distractors: list[dict[str, str | None]] = []
        for bundle, correct_text in ((first, first_text), (second, second_text)):
            for item in self._focused_distractors(bundle.block, correct_text):
                norm = normalize_text(str(item["content"]))
                if not norm or norm in used:
                    continue
                used.add(norm)
                distractors.append(item)
                if len(distractors) >= 2:
                    return distractors
        return distractors

    def _focused_distractors(
        self,
        block: DocumentKnowledgeBlock,
        correct_text: str,
    ) -> list[dict[str, str | None]]:
        replacements = (
            ("无波浪", "允许轻微波浪"),
            ("无跳针", "允许个别跳针"),
            ("无断线", "允许局部断线"),
            ("无散口", "允许轻微散口"),
            ("无爆口", "允许轻微爆口"),
            ("无爆边", "允许轻微爆边"),
            ("无歪斜", "允许轻微歪斜"),
            ("不歪斜", "允许轻微歪斜"),
            ("不跳针", "允许个别跳针"),
            ("不错位", "允许轻微错位"),
            ("顺畅", "偶有卡顿即可"),
            ("平整", "允许轻微起皱"),
            ("牢固", "轻拉不脱即可"),
            ("正确", "允许轻微偏位"),
            ("完整", "允许局部缺损"),
            ("洁净", "允许轻微污渍"),
        )
        candidates: list[str] = []
        cumulative = correct_text
        for source, target in replacements:
            if source in correct_text:
                candidates.append(correct_text.replace(source, target, 1))
                cumulative = cumulative.replace(source, target, 1)
        if cumulative != correct_text:
            candidates.append(cumulative)
        compact = self._shorten_option(correct_text)
        base = compact[:32].rstrip("，,。.;；")
        candidates.extend(
            [
                f"{base}，未达到其中一项仍可放行",
                f"{base}，出现轻微缺陷仍判合格",
                f"{base}，不要求逐项满足",
            ]
        )
        used = {normalize_text(correct_text)}
        distractors: list[dict[str, str | None]] = []
        for text in candidates:
            text = text[:MAX_OPTION_CHARS].strip(" \t\r\n。.;；")
            norm = normalize_text(text)
            if not self._is_option_text_valid(text) or norm in used:
                continue
            used.add(norm)
            distractors.append({"content": text, "knowledgeBlockId": None})
            if len(distractors) >= 3:
                break
        return distractors

    def _payload(
        self,
        scope: ImageQuestionScope,
        bundle: ImageReferenceBundle,
        spec: ImageGenerationModeSpec,
        correct_text: str,
        distractors: list[dict[str, str | None]],
        *,
        variant: str,
        stem: str,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> dict[str, Any]:
        options = [{"content": correct_text, "correct": True, "knowledgeBlockId": bundle.block.id}, *[
            {"content": item["content"], "correct": False, "knowledgeBlockId": item["knowledgeBlockId"]} for item in distractors
        ]]
        rng = random.Random(f"{bundle.reference.id}:{bundle.block.id}")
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
            "knowledgeType": bundle.block.knowledge_type,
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
        payload = {
            "questionType": "single_choice",
            "stem": stem,
            "optionCount": spec.option_count,
            "requiredSelectionCount": spec.required_selection_count,
            "options": keyed_options,
            "correctAnswers": [correct_key],
            "sourceEvidence": [evidence],
            "modelMetadata": {
                "source": "source_document_image_references",
                "imageQuestionMode": IMAGE_QUESTION_MODE,
                "optionCount": spec.option_count,
                "requiredSelectionCount": spec.required_selection_count,
                "sourceDocumentId": bundle.reference.source_document_id,
                "sourceImageReferenceId": bundle.reference.id,
                "sourceImageAssetId": bundle.asset.id,
                "sourceImageOccurrenceId": bundle.occurrence.id,
                "sourceKnowledgeBlockId": bundle.block.id,
                "imageQuestionVariant": variant,
                "imageQuestionUnitKey": f"{bundle.occurrence.id}:{bundle.block.id}",
                "knowledgeBlockIds": [bundle.block.id],
                "imageReferenceIds": [bundle.reference.id],
                "imageScopeKnowledgeBlockIds": sorted(scope.block_ids),
                "imageScopeReferenceIds": sorted(scope.reference_ids),
                "imageAssetIds": [bundle.asset.id],
                "imageOccurrenceIds": [bundle.occurrence.id],
                "optionSourceKnowledgeBlockIds": option_source_ids,
                "provider": "rule_based",
                "prompt_version": PROMPT_VERSION,
                "difficulty": difficulty.value,
            },
        }
        if spec.persist_generation_mode:
            payload["generationMode"] = spec.generation_mode
            payload["modelMetadata"]["generationMode"] = spec.generation_mode
            evidence["generationMode"] = spec.generation_mode
            evidence["requiredSelectionCount"] = spec.required_selection_count
        return payload

    def _multi_answer_payload(
        self,
        scope: ImageQuestionScope,
        correct_bundles: list[ImageReferenceBundle],
        spec: ImageGenerationModeSpec,
        correct_texts: list[str],
        distractors: list[dict[str, str | None]],
        *,
        variant: str,
        stem: str,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> dict[str, Any]:
        options = [
            {"content": text, "correct": True, "knowledgeBlockId": bundle.block.id}
            for bundle, text in zip(correct_bundles, correct_texts, strict=True)
        ]
        options.extend(
            {"content": item["content"], "correct": False, "knowledgeBlockId": item["knowledgeBlockId"]}
            for item in distractors
        )
        primary = correct_bundles[0]
        rng = random.Random(f"{spec.generation_mode}:{':'.join(bundle.reference.id for bundle in correct_bundles)}")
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
        correct_keys = [option["key"] for option in keyed_options if option["correct"]]
        evidence_items = [self._source_evidence(bundle) for bundle in correct_bundles]
        option_source_ids = [option["knowledgeBlockId"] for option in keyed_options if option.get("knowledgeBlockId")]
        metadata = {
            "source": "source_document_image_references",
            "imageQuestionMode": IMAGE_QUESTION_MODE,
            "optionCount": spec.option_count,
            "requiredSelectionCount": spec.required_selection_count,
            "sourceDocumentId": primary.reference.source_document_id,
            "sourceImageReferenceId": primary.reference.id,
            "sourceImageAssetId": primary.asset.id,
            "sourceImageOccurrenceId": primary.occurrence.id,
            "sourceKnowledgeBlockId": primary.block.id,
            "sourceKnowledgeBlockIds": [bundle.block.id for bundle in correct_bundles],
            "imageQuestionVariant": variant,
            "imageQuestionUnitKey": f"{primary.occurrence.id}:{':'.join(bundle.block.id for bundle in correct_bundles)}",
            "knowledgeBlockIds": [bundle.block.id for bundle in correct_bundles],
            "imageReferenceIds": [bundle.reference.id for bundle in correct_bundles],
            "imageScopeKnowledgeBlockIds": sorted(scope.block_ids),
            "imageScopeReferenceIds": sorted(scope.reference_ids),
            "imageAssetIds": list(dict.fromkeys(bundle.asset.id for bundle in correct_bundles)),
            "imageOccurrenceIds": list(dict.fromkeys(bundle.occurrence.id for bundle in correct_bundles)),
            "optionSourceKnowledgeBlockIds": option_source_ids,
            "provider": "rule_based",
            "prompt_version": PROMPT_VERSION,
            "difficulty": difficulty.value,
        }
        payload = {
            "questionType": spec.question_type,
            "stem": stem,
            "optionCount": spec.option_count,
            "requiredSelectionCount": spec.required_selection_count,
            "options": keyed_options,
            "correctAnswers": correct_keys,
            "sourceEvidence": evidence_items,
            "modelMetadata": metadata,
        }
        if spec.persist_generation_mode:
            payload["generationMode"] = spec.generation_mode
            metadata["generationMode"] = spec.generation_mode
            for evidence in evidence_items:
                evidence["generationMode"] = spec.generation_mode
                evidence["requiredSelectionCount"] = spec.required_selection_count
        return payload

    def _source_evidence(self, bundle: ImageReferenceBundle) -> dict[str, Any]:
        bbox_norm = json_loads(bundle.occurrence.bbox_norm_json, [])
        return {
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
            "knowledgeType": bundle.block.knowledge_type,
            "inspectionObject": bundle.block.inspection_object,
            "inspectionAction": bundle.block.inspection_action,
            "standard": bundle.block.standard,
            "acceptanceCriteria": bundle.block.acceptance_criteria,
            "bindingConfidence": bundle.reference.confidence,
            "bindingReason": bundle.reference.reason,
            "relationType": bundle.reference.relation_type,
            "sourceBlockIds": json_loads(bundle.block.source_block_ids_json, []),
        }

    def _variant_key(self, payload: dict[str, Any]) -> str:
        metadata = payload.get("modelMetadata") or {}
        mode = payload.get("generationMode") or metadata.get("generationMode") or metadata.get("generation_mode") or LEGACY_IMAGE_SINGLE_FOUR
        difficulty = normalize_question_generation_difficulty(metadata.get("difficulty")).value
        unit_key = metadata.get("imageQuestionUnitKey") or metadata.get("image_question_unit_key")
        if not unit_key:
            source_block_ids = metadata.get("sourceKnowledgeBlockIds") or metadata.get("knowledgeBlockIds") or []
            if not source_block_ids and metadata.get("sourceKnowledgeBlockId"):
                source_block_ids = [metadata["sourceKnowledgeBlockId"]]
            unit_key = ":".join(sorted(str(item) for item in source_block_ids if item))
        return (
            f"{mode}:{difficulty}:{metadata.get('sourceImageReferenceId')}:"
            f"{metadata.get('imageQuestionVariant') or 'standard_requirement'}:{unit_key}"
        )

    def _answer_text(self, block: DocumentKnowledgeBlock) -> str:
        raw = block.standard or block.acceptance_criteria or block.source_text or ""
        text = re.sub(r"\s+", " ", str(raw)).strip(" \t\r\n。.;；")
        text = re.sub(r"^(inspection requirement|standard|requirement|检验要求|标准要求)[:：]\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^(第?\d+[.、]\s*)", "", text)
        if len(normalize_text(text)) > MAX_OPTION_CHARS:
            text = self._shorten_option(text)
        return text.strip(" \t\r\n。.;；")

    def _easy_answer_text(self, block: DocumentKnowledgeBlock) -> str:
        raw = block.standard or block.acceptance_criteria or block.source_text or ""
        text = re.sub(r"\s+", " ", str(raw)).strip(" \t\r\n。.;；")
        text = re.sub(r"^(inspection requirement|standard|requirement|检验要求|标准要求)[:：]\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^(第?\d+[.、]\s*)", "", text)
        candidates = [text, *[part.strip() for part in re.split(r"[，,。；;\n]", text) if part.strip()]]
        for candidate in candidates:
            cjk_count = len(CJK_RE.findall(candidate))
            if MIN_OPTION_CHARS <= cjk_count <= EASY_MAX_OPTION_CJK_CHARS:
                return candidate
        return ""

    def _easy_stem(self, block: DocumentKnowledgeBlock, correct_text: str) -> str:
        focus = easy_focus_text(self._question_focus(block)) or "这个部位"
        action_markers = ("停止", "报告", "返工", "返修", "隔离", "更换", "修复", "处理", "整改")
        if any(marker in correct_text for marker in action_markers):
            return f"图中“{focus}”怎么处理？"
        return f"图中“{focus}”有什么要求？"

    def _question_focus(self, block: DocumentKnowledgeBlock) -> str:
        focus = self._field_text(block.inspection_object)
        if not focus:
            focus = self._field_text(block.defect_type)
        return focus[:30]

    def _shorten_option(self, text: str) -> str:
        parts = [part.strip() for part in re.split(r"[。.;；\n]", text) if part.strip()]
        for part in parts:
            if MIN_OPTION_CHARS <= len(normalize_text(part)) <= MAX_OPTION_CHARS:
                return part
        compact = re.sub(r"\s+", "", text)
        return compact[:MAX_OPTION_CHARS]

    def _field_text(self, value: str | None) -> str:
        return re.sub(r"\s+", "", str(value or "").strip(" \t\r\n，,。.;；"))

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

    async def _supersede_legacy_candidates(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        *,
        created_by: str | None,
        reference_ids: set[str],
    ) -> None:
        if not reference_ids:
            return
        rows = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                    GeneratedQuestionCandidate.status.in_({"DRAFT", "PENDING_REVIEW", "FAILED", "REJECTED"}),
                )
            )
        ).all()
        now = datetime.now(UTC)
        for candidate in rows:
            metadata = json_loads(candidate.model_metadata, {})
            if metadata.get("imageQuestionMode") != IMAGE_QUESTION_MODE:
                continue
            reference_id = str(metadata.get("sourceImageReferenceId") or "")
            if reference_id in reference_ids and metadata.get("prompt_version") != PROMPT_VERSION:
                candidate.deleted_at = now
                candidate.updated_by = created_by

    @classmethod
    def is_image_candidate(cls, candidate: GeneratedQuestionCandidate) -> bool:
        metadata = json_loads(candidate.model_metadata, {})
        return metadata.get("imageQuestionMode") == IMAGE_QUESTION_MODE

    @classmethod
    def _candidate_difficulty(cls, candidate: GeneratedQuestionCandidate) -> QuestionGenerationDifficulty:
        metadata = json_loads(candidate.model_metadata, {})
        return normalize_question_generation_difficulty(metadata.get("difficulty"))

    async def revalidate_candidate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> dict[str, Any]:
        if not self.is_image_candidate(candidate):
            raise HTTPException(status_code=409, detail="候选题不是图片知识块候选题")
        metadata = json_loads(candidate.model_metadata, {})
        difficulty = self._candidate_difficulty(candidate)
        reference_ids = [str(item) for item in metadata.get("imageScopeReferenceIds", []) if item]
        if not reference_ids and metadata.get("sourceImageReferenceId"):
            reference_ids = [str(metadata["sourceImageReferenceId"])]
        bundles = await self._load_confirmed_bundles(
            db,
            task,
            document_id=None,
            knowledge_block_ids=None,
            image_reference_ids=reference_ids,
        )
        scopes = self._group_image_scopes(bundles)
        if not scopes:
            raise HTTPException(status_code=409, detail="图片题来源绑定已失效或未确认")
        options = json_loads(candidate.options, [])
        payload = {
            "questionType": candidate.question_type,
            "stem": candidate.stem,
            "optionCount": len(options),
            "generationMode": candidate.generation_mode,
            "requiredSelectionCount": candidate.required_selection_count,
            "options": options,
            "correctAnswers": json_loads(candidate.correct_answers, []),
            "sourceEvidence": json_loads(candidate.source_evidence, []),
            "modelMetadata": metadata,
        }
        validation = self.validator.validate(payload, scopes[0], difficulty=difficulty)
        candidate.validation_result = json_dumps(
            {
                "difficulty": difficulty.value,
                "imageKnowledgeCandidateValidation": validation,
            }
        )
        candidate.validated_at = datetime.now(UTC)
        candidate.validation_status = "PASSED" if validation["passed"] else "FAILED"
        candidate.status = "PENDING_REVIEW" if validation["passed"] else "FAILED"
        candidate.validated_content_hash = candidate.content_hash if validation["passed"] else None
        await self._recalculate_counts(db, task)
        return {
            "difficulty": difficulty.value,
            "imageKnowledgeCandidateValidation": validation,
        }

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
