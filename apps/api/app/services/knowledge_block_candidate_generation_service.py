"""Generate isolated four-option candidates from confirmed V2 knowledge blocks."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text_generation_modes import (
    QuestionGenerationDifficulty,
    TextGenerationModeSpec,
    get_legacy_text_single_four_spec,
    get_text_generation_mode_spec,
    normalize_question_generation_difficulty,
)
from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.services.model_providers.base import GeneratedQuestionDraft, ProviderResponseError
from app.services.model_providers.provider_factory import create_question_generation_provider
from app.services.question_text_normalization import normalize_public_question_stem
from app.services.text_question_candidate_validator import TextCandidateHardValidator, validate_text_candidate

PROMPT_VERSION = "knowledge-block-candidate-v2"
VALIDATOR_VERSION = "knowledge-block-validator-v3"
MAX_PROVIDER_COMPLETION_ATTEMPTS = 2
PROVIDER_BATCH_SIZE = 6
PROVIDER_BATCH_CONCURRENCY = 3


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


def issue(code: str, field: str, reason: str, *, severity: str = "error") -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": False, "severity": severity}


def has_blocking_issues(issues: list[dict[str, Any]]) -> bool:
    return any(item.get("severity") != "warning" for item in issues)


def candidate_hash(payload: dict[str, Any]) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_label(value: str | None, *, fallback: str, max_len: int = 40) -> str:
    text = re.sub(r"\s+", "", str(value or "").strip(" ，,。；;"))
    if not text:
        return fallback
    for sep in ("；", ";", "，", ","):
        if sep in text and len(text) > 16:
            text = text.split(sep, 1)[0]
    return text[:max_len]


def question_count_for_block(block: DocumentKnowledgeBlock) -> int:
    """Choose one to three questions from independent requirements in a block."""
    source = str(block.standard or block.acceptance_criteria or block.source_text or "")
    clauses = {
        normalize_text(item)
        for item in re.split(r"[；;。，,\n]+", source)
        if len(normalize_text(item)) >= 2
    }
    return max(1, min(3, len(clauses)))


def build_generation_plan(
    blocks: list[DocumentKnowledgeBlock],
    usable_counts: dict[str, int],
    max_candidates: int,
) -> list[tuple[DocumentKnowledgeBlock, int]]:
    """Allocate a user-selected question count.

    Uncovered blocks still get priority, but extra requested questions are allowed
    after the coverage target is met so admins can intentionally generate variants.
    """
    capacities = {
        block.id: max(0, question_count_for_block(block) - usable_counts.get(block.id, 0))
        for block in blocks
    }
    targets = {block.id: 0 for block in blocks}
    mandatory_blocks = [
        block for block in blocks
        if usable_counts.get(block.id, 0) < 1 and capacities.get(block.id, 0) > 0
    ]
    minimum_count = len(mandatory_blocks)
    if max_candidates < minimum_count:
        raise HTTPException(
            status_code=422,
            detail=f"当前选择包含 {minimum_count} 个未覆盖知识块，生成题数至少应为 {minimum_count}",
        )
    for block in mandatory_blocks:
        targets[block.id] = 1
    remaining = max_candidates - sum(targets.values())

    # First fill the content-derived coverage target for each block.
    while remaining > 0:
        progressed = False
        for block in blocks:
            if remaining <= 0:
                break
            if targets[block.id] >= capacities[block.id]:
                continue
            targets[block.id] += 1
            remaining -= 1
            progressed = True
        if not progressed:
            break
    # Then allow intentional over-generation, spread evenly across the selected
    # confirmed blocks. Duplicate checks and human review still guard quality.
    while remaining > 0 and blocks:
        for block in blocks:
            if remaining <= 0:
                break
            targets[block.id] += 1
            remaining -= 1
    return [(block, targets[block.id]) for block in blocks if targets[block.id] > 0]


class WeakQuestionValidator:
    blocked_terms = (
        "允许断线",
        "允许松线",
        "允许散口",
        "允许破损",
        "无需检查",
        "不用检查",
        "可以忽略",
        "无要求",
    )

    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        for option in payload.get("options", []):
            text = str(option.get("content") or "")
            if any(term in text for term in self.blocked_terms):
                issues.append(
                    issue(
                        "WEAK_DISTRACTOR",
                        f"options.{option.get('key')}",
                        "疑似粗暴反义或弱干扰项，建议人工复核",
                        severity="warning",
                    )
                )
        return issues


class SourceGroundingValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        evidence = payload.get("sourceEvidence") or []
        evidence_by_block = {item.get("knowledgeBlockId"): item for item in evidence}
        issues: list[dict[str, Any]] = []
        for block_id in payload.get("knowledgeBlockIds", []):
            block = block_by_id.get(block_id)
            if not block:
                issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_NOT_FOUND", "knowledgeBlockIds", "来源知识块不存在"))
                continue
            if block.status != "CONFIRMED":
                issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_NOT_CONFIRMED", "knowledgeBlockIds", "来源知识块必须是 CONFIRMED"))
            item = evidence_by_block.get(block_id)
            if not item or not (item.get("sourceText") or item.get("standard")):
                issues.append(issue("SOURCE_GROUNDING_MISSING", f"sourceEvidence.{block_id}", "缺少来源依据"))
        for option in payload.get("options", []):
            if option.get("correct") is not True:
                continue
            block_id = option.get("knowledgeBlockId")
            if not block_id or block_id not in block_by_id:
                issues.append(issue("CORRECT_ANSWER_SOURCE_MISSING", f"options.{option.get('key')}", "正确答案没有来源知识块"))
        return issues


class OptionQualityValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        options = payload.get("options") or []
        issues: list[dict[str, Any]] = []
        if payload.get("optionCount") != 4 or [item.get("key") for item in options] != ["A", "B", "C", "D"]:
            issues.append(issue("OPTION_COUNT_INVALID", "options", "候选题必须是 A/B/C/D 四个选项"))
        stem_norm = normalize_text(payload.get("stem"))
        if not stem_norm:
            issues.append(issue("QUESTION_TEXT_EMPTY", "stem", "题干不能为空"))
        elif len(stem_norm) > 100:
            issues.append(issue("QUESTION_TEXT_TOO_LONG", "stem", "题干长度不得超过 100 个中文字符"))

        seen: set[str] = set()
        type_markers: set[str] = set()
        for option in options:
            text = str(option.get("content") or "").strip()
            norm = normalize_text(text)
            if len(norm) < 2:
                issues.append(issue("OPTION_TOO_SHORT", f"options.{option.get('key')}", "选项过短"))
            elif len(norm) < 4:
                issues.append(
                    issue(
                        "OPTION_SHORT_REVIEW",
                        f"options.{option.get('key')}",
                        "选项较短，建议人工确认表达是否明确",
                        severity="warning",
                    )
                )
            if len(norm) > 40:
                issues.append(
                    issue(
                        "OPTION_TOO_LONG",
                        f"options.{option.get('key')}",
                        "选项长度偏长，建议人工审核时压缩",
                        severity="warning",
                    )
                )
            if norm in seen:
                issues.append(issue("OPTION_DUPLICATE", f"options.{option.get('key')}", "选项重复"))
            seen.add(norm)
            if norm and norm in stem_norm:
                issues.append(issue("OPTION_COPIES_STEM", f"options.{option.get('key')}", "选项复制题干内容"))
            for block in block_by_id.values():
                source_norm = normalize_text(block.source_text)
                if norm and source_norm and norm == source_norm and len(source_norm) > 40:
                    issues.append(
                        issue(
                            "OPTION_COPIES_SOURCE_TEXT",
                            f"options.{option.get('key')}",
                            "选项整句复制 source_text，建议人工复核",
                            severity="warning",
                        )
                    )
            type_markers.add(self._option_type(text))

        if len(type_markers - {"generic"}) > 1:
            issues.append(issue("OPTION_TYPE_MISMATCH", "options", "选项类型不完全一致，建议人工复核", severity="warning"))
        return issues

    def _option_type(self, text: str) -> str:
        if re.search(r"\d", text):
            return "numeric"
        if any(token in text for token in ("无", "不", "正确", "完整", "平整", "顺直", "洁净", "符合")):
            return "standard"
        if any(token in text for token in ("检查", "检验", "复核", "测量")):
            return "action"
        return "generic"


class KnowledgeBlockGroundingValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        stem_norm = normalize_text(payload.get("stem"))
        correct_options = [option for option in payload.get("options", []) if option.get("correct")]
        if len(correct_options) != 1:
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", "正确答案必须唯一"))
        if not payload.get("knowledgeBlockIds"):
            issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_IDS_MISSING", "knowledgeBlockIds", "必须包含来源知识块 ID"))
        for option in correct_options:
            block = block_by_id.get(option.get("knowledgeBlockId"))
            if not block or block.status != "CONFIRMED":
                issues.append(issue("KNOWLEDGE_BLOCK_NOT_CONFIRMED", f"options.{option.get('key')}", "正确选项必须来源于已确认知识块"))
                continue
            correct_norm = normalize_text(option.get("content"))
            if correct_norm and correct_norm in stem_norm:
                issues.append(issue("STEM_REVEALS_ANSWER", "stem", "题干直接暴露答案"))
        if len(payload.get("options", [])) == 4 and len({normalize_text(item.get("content")) for item in payload.get("options", [])}) <= 2:
            issues.append(issue("NO_DISCRIMINATION_VALUE", "options", "题目缺少实际辨析价值"))
        return issues


class KnowledgeBlockCandidateValidationService:
    def __init__(self) -> None:
        self.validators = [
            WeakQuestionValidator(),
            SourceGroundingValidator(),
            OptionQualityValidator(),
            KnowledgeBlockGroundingValidator(),
        ]

    def validate(
        self,
        payload: dict[str, Any],
        blocks: list[DocumentKnowledgeBlock],
        mode_spec: TextGenerationModeSpec | None = None,
        *,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> dict[str, Any]:
        spec = mode_spec or get_legacy_text_single_four_spec()
        if spec.generation_mode != get_legacy_text_single_four_spec().generation_mode:
            return validate_text_candidate(payload, spec, blocks, difficulty=difficulty)
        block_by_id = {block.id: block for block in blocks}
        issues: list[dict[str, Any]] = []
        for validator in self.validators:
            issues.extend(validator.validate(payload, block_by_id))
        return {"passed": not has_blocking_issues(issues), "issues": issues, "validatorVersion": VALIDATOR_VERSION}


class KnowledgeBlockCandidateGenerationService:
    def __init__(self) -> None:
        self.validator = KnowledgeBlockCandidateValidationService()
        self.provider = create_question_generation_provider()
        self.last_stats: dict[str, Any] = {}

    @classmethod
    def is_knowledge_block_candidate(cls, candidate: GeneratedQuestionCandidate) -> bool:
        metadata = json_loads(candidate.model_metadata, {})
        return metadata.get("source") == "document_knowledge_blocks"

    async def revalidate_candidate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> dict[str, Any]:
        if not self.is_knowledge_block_candidate(candidate):
            raise HTTPException(status_code=409, detail="候选题不是知识块出题候选题")
        block_ids = sorted(self._candidate_block_ids(candidate))
        blocks = await self._load_blocks(db, task, block_ids)
        options = json_loads(candidate.options, [])
        mode_spec = (
            get_text_generation_mode_spec(candidate.generation_mode)
            if candidate.generation_mode
            else get_legacy_text_single_four_spec()
        )
        difficulty = self._candidate_difficulty(candidate)
        payload = {
            "questionType": candidate.question_type,
            "stem": candidate.stem,
            "optionCount": len(options),
            "options": options,
            "correctAnswers": json_loads(candidate.correct_answers, []),
            "requiredSelectionCount": candidate.required_selection_count,
            "knowledgeBlockIds": block_ids,
            "sourceEvidence": json_loads(candidate.source_evidence, []),
        }
        validation = self.validator.validate(payload, blocks, mode_spec, difficulty=difficulty)
        if not validation["passed"] and (candidate.generation_attempts or 0) < MAX_PROVIDER_COMPLETION_ATTEMPTS:
            repaired_validation = await self._repair_candidate_from_provider(
                candidate,
                blocks,
                mode_spec,
                validation,
                difficulty=difficulty,
            )
            if repaired_validation is not None:
                validation = repaired_validation
        existing_result = json_loads(candidate.validation_result, {})
        result = {
            "difficulty": difficulty.value,
            "validatorVersion": validation.get("validatorVersion"),
            "errors": [item for item in validation.get("issues", []) if item.get("blocking", item.get("severity") != "warning")],
            "knowledgeBlockValidation": validation,
            "repairHistory": existing_result.get("repairHistory", []),
        }
        candidate.validation_result = json_dumps(result)
        candidate.validated_at = datetime.now(UTC)
        if validation["passed"]:
            candidate.status = "PENDING_REVIEW"
            candidate.validation_status = "PASSED"
            candidate.validated_content_hash = candidate.content_hash
        else:
            candidate.status = "FAILED"
            candidate.validation_status = "FAILED"
            candidate.validated_content_hash = None
        await self._recalculate_counts(db, task)
        return result

    async def _repair_candidate_from_provider(
        self,
        candidate: GeneratedQuestionCandidate,
        blocks: list[DocumentKnowledgeBlock],
        mode_spec: TextGenerationModeSpec,
        failed_validation: dict[str, Any],
        *,
        difficulty: QuestionGenerationDifficulty,
    ) -> dict[str, Any] | None:
        try:
            result = await self.provider.generate_questions(
                blocks,
                mode_spec=mode_spec,
                max_candidates=1,
                difficulty=difficulty,
            )
        except ProviderResponseError as exc:
            self._append_repair_history(candidate, failed_validation, {"error": str(exc), "repaired": False})
            candidate.generation_attempts = (candidate.generation_attempts or 0) + 1
            return None
        metadata = result.metadata.model_dump() if result.metadata else {}
        block_by_id = {block.id: block for block in blocks}
        existing_correct_answers = [str(key).upper() for key in json_loads(candidate.correct_answers, [])]
        existing_binary_answer_key = (
            existing_correct_answers[0]
            if mode_spec.generation_mode == "TEXT_BINARY_SINGLE"
            and len(existing_correct_answers) == 1
            and existing_correct_answers[0] in {"A", "B"}
            else None
        )
        for draft in result.questions:
            if draft.status == "SKIPPED":
                continue
            source_ids = [str(item) for item in draft.source_knowledge_block_ids]
            if len(source_ids) != 1 or source_ids[0] not in block_by_id:
                continue
            payload = self._payload_from_draft(draft, {source_ids[0]: block_by_id[source_ids[0]]}, mode_spec)
            if existing_binary_answer_key is not None:
                payload = self._place_binary_correct_answer(payload, existing_binary_answer_key)
            validation = self.validator.validate(
                payload,
                [block_by_id[source_ids[0]]],
                mode_spec,
                difficulty=difficulty,
            )
            if not validation["passed"]:
                continue
            before = {
                "stem": candidate.stem,
                "options": json_loads(candidate.options, []),
                "correctAnswers": json_loads(candidate.correct_answers, []),
            }
            candidate.question_type = payload["questionType"]
            candidate.stem = payload["stem"]
            candidate.options = json_dumps(payload["options"])
            candidate.correct_answers = json_dumps(payload["correctAnswers"])
            candidate.generation_mode = mode_spec.generation_mode if mode_spec.persist_generation_mode else None
            candidate.required_selection_count = mode_spec.required_selection_count
            candidate.source_evidence = json_dumps(payload["sourceEvidence"])
            existing_metadata = json_loads(candidate.model_metadata, {})
            existing_metadata.update(
                {
                    **metadata,
                    "source": "document_knowledge_blocks",
                    "knowledgeBlockIds": payload.get("knowledgeBlockIds", []),
                    "generationMode": mode_spec.generation_mode,
                    "difficulty": difficulty.value,
                    "optionCount": mode_spec.option_count,
                    "correctAnswerCount": mode_spec.correct_answer_count,
                    "requiredSelectionCount": mode_spec.required_selection_count,
                    "scoringMode": mode_spec.scoring_mode,
                }
            )
            candidate.model_metadata = json_dumps(existing_metadata)
            candidate.generation_attempts = (candidate.generation_attempts or 0) + 1
            self._append_repair_history(
                candidate,
                failed_validation,
                {
                    "repaired": True,
                    "before": before,
                    "after": {
                        "stem": candidate.stem,
                        "options": payload["options"],
                        "correctAnswers": payload["correctAnswers"],
                    },
                },
            )
            candidate.content_hash = candidate_hash(payload)
            return validation
        self._append_repair_history(candidate, failed_validation, {"repaired": False, "error": "provider repair did not produce a valid candidate"})
        candidate.generation_attempts = (candidate.generation_attempts or 0) + 1
        return None

    def _append_repair_history(
        self,
        candidate: GeneratedQuestionCandidate,
        failed_validation: dict[str, Any],
        entry: dict[str, Any],
    ) -> None:
        existing = json_loads(candidate.validation_result, {})
        history = existing.get("repairHistory") or []
        history.append(
            {
                "attempt": len(history) + 1,
                "repairedAt": datetime.now(UTC).isoformat(),
                "issues": failed_validation.get("issues", []),
                **entry,
            }
        )
        existing["repairHistory"] = history
        candidate.validation_result = json_dumps(existing)

    async def generate_for_task(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user_id: str,
        *,
        knowledge_block_ids: list[str],
        question_types: list[str],
        option_count: int,
        max_candidates: int,
        generation_mode: str | None = None,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> list[GeneratedQuestionCandidate]:
        mode_spec = get_text_generation_mode_spec(generation_mode) if generation_mode is not None else get_legacy_text_single_four_spec()
        difficulty = normalize_question_generation_difficulty(difficulty)
        if difficulty == QuestionGenerationDifficulty.EASY and mode_spec.generation_mode != "TEXT_BINARY_SINGLE":
            raise HTTPException(status_code=422, detail="EASY 难度当前仅支持 TEXT_BINARY_SINGLE")
        self.last_stats = {
            "generation_mode": mode_spec.generation_mode if mode_spec.persist_generation_mode else None,
            "question_type": mode_spec.question_type,
            "option_count": mode_spec.option_count,
            "required_selection_count": mode_spec.required_selection_count,
            "difficulty": difficulty.value,
            "generated_count": 0,
            "failed_count": 0,
            "skipped_count": 0,
            "skip_reasons": {},
        }
        if generation_mode is not None:
            if option_count != mode_spec.option_count:
                raise HTTPException(status_code=422, detail="option_count 与 generation_mode 不一致")
            if question_types != [mode_spec.question_type]:
                raise HTTPException(status_code=422, detail="question_types 与 generation_mode 不一致")
        if generation_mode is None and option_count != 4:
            raise HTTPException(status_code=422, detail="旧二选一生成链路已清理，option_count 仅支持 4")
        if generation_mode is None and any(item != "single_choice" for item in question_types):
            raise HTTPException(status_code=422, detail="知识块候选题当前仅支持 single_choice")
        blocks = await self._load_blocks(db, task, knowledge_block_ids)
        existing_candidates = await self._load_existing_candidates(db, task)
        usable_counts = self._usable_candidate_counts(
            existing_candidates,
            generation_mode=mode_spec.generation_mode if mode_spec.persist_generation_mode else None,
            difficulty=difficulty,
        )
        generation_plan = build_generation_plan(blocks, usable_counts, max_candidates)
        created: list[GeneratedQuestionCandidate] = []
        if not generation_plan:
            await self._recalculate_counts(db, task)
            task.status = "PENDING_REVIEW"
            task.stage = "pending_manual_review"
            task.error_message = None
            return created
        task.status = "PROCESSING"
        task.stage = "knowledge_block_candidate_generation"
        task.error_message = None
        await db.flush()

        block_by_id = {block.id: block for block, _ in generation_plan}
        targets = {block.id: count for block, count in generation_plan}
        created_by_block: dict[str, list[GeneratedQuestionCandidate]] = {block.id: [] for block, _ in generation_plan}
        failed_by_block: dict[str, int] = {block.id: 0 for block, _ in generation_plan}
        skipped_by_block: dict[str, int] = {block.id: 0 for block, _ in generation_plan}
        metadata_by_block: dict[str, dict[str, Any]] = {block.id: {} for block, _ in generation_plan}
        binary_answer_counts = {"A": 0, "B": 0}

        expanded_blocks = [block for block, count in generation_plan for _ in range(count)]
        generation_calls = [
            (expanded_blocks[index : index + PROVIDER_BATCH_SIZE], len(expanded_blocks[index : index + PROVIDER_BATCH_SIZE]))
            for index in range(0, len(expanded_blocks), PROVIDER_BATCH_SIZE)
        ]
        for attempt in range(MAX_PROVIDER_COMPLETION_ATTEMPTS):
            if attempt:
                missing_blocks = [
                    block
                    for block, _ in generation_plan
                    for _ in range(targets[block.id] - len(created_by_block[block.id]) - skipped_by_block[block.id])
                ]
                generation_calls = [
                    (missing_blocks[index : index + PROVIDER_BATCH_SIZE], len(missing_blocks[index : index + PROVIDER_BATCH_SIZE]))
                    for index in range(0, len(missing_blocks), PROVIDER_BATCH_SIZE)
                ]
            semaphore = asyncio.Semaphore(PROVIDER_BATCH_CONCURRENCY)

            async def generate_call(call_blocks: list[DocumentKnowledgeBlock], expected_count: int):
                async with semaphore:
                    try:
                        result = await self.provider.generate_questions(
                            call_blocks,
                            mode_spec=mode_spec,
                            max_candidates=expected_count,
                            difficulty=difficulty,
                        )
                        return result.questions, result.metadata.model_dump() if result.metadata else {}
                    except ProviderResponseError as exc:
                        return [], {
                            "provider": getattr(self.provider, "provider_name", "unknown"),
                            "model_name": getattr(self.provider, "model_name", "unknown"),
                            "prompt_version": getattr(self.provider, "prompt_version", PROMPT_VERSION),
                            "error": str(exc),
                        }

            call_results = await asyncio.gather(
                *(generate_call(call_blocks, expected_count) for call_blocks, expected_count in generation_calls)
            )
            for (call_blocks, expected_count), (drafts, call_metadata) in zip(generation_calls, call_results, strict=True):
                for block in {item.id: item for item in call_blocks}.values():
                    metadata_by_block[block.id] = call_metadata
                for draft in drafts[:expected_count]:
                    source_ids = [str(item) for item in draft.source_knowledge_block_ids]
                    if len(source_ids) != 1 or source_ids[0] not in block_by_id:
                        continue
                    block_id = source_ids[0]
                    if draft.status == "SKIPPED":
                        skipped_by_block[block_id] += 1
                        self._increment_skip_reason(draft.skip_reason or "skipped_other")
                        continue
                    if len(created_by_block[block_id]) >= targets[block_id]:
                        continue
                    block = block_by_id[block_id]
                    payload = self._payload_from_draft(draft, {block.id: block}, mode_spec)
                    binary_answer_key: str | None = None
                    if mode_spec.generation_mode == "TEXT_BINARY_SINGLE":
                        binary_answer_key = self._next_binary_answer_key(binary_answer_counts)
                        payload = self._place_binary_correct_answer(payload, binary_answer_key)
                    elif mode_spec.generation_mode == "TEXT_FOUR_CHOOSE_TWO":
                        payload = self._shuffle_four_choose_two_options(payload)
                    validation = self.validator.validate(payload, [block], mode_spec, difficulty=difficulty)
                    candidate = self._candidate_from_payload(
                        task,
                        user_id,
                        payload,
                        validation,
                        call_metadata,
                        mode_spec,
                        difficulty,
                    )
                    db.add(candidate)
                    created.append(candidate)
                    if validation["passed"]:
                        created_by_block[block_id].append(candidate)
                        if binary_answer_key is not None:
                            binary_answer_counts[binary_answer_key] += 1
                    else:
                        failed_by_block[block_id] += 1
                        self.last_stats["failed_count"] = int(self.last_stats.get("failed_count") or 0) + 1
                        self._increment_skip_reason("skipped_validation_failed")
                    await db.flush()

        for block, target_count in generation_plan:
            block_created = created_by_block[block.id]
            last_metadata = metadata_by_block[block.id]
            missing_count = target_count - len(block_created) - skipped_by_block[block.id] - failed_by_block[block.id]
            for _ in range(missing_count):
                reason = str(last_metadata.get("error") or f"provider returned fewer than {target_count} questions")
                failure_payload = self._failure_payload(block, reason, mode_spec)
                candidate = self._candidate_from_payload(
                    task,
                    user_id,
                    failure_payload,
                    {"passed": False, "issues": [issue("PROVIDER_INCOMPLETE", "provider", reason)]},
                    last_metadata,
                    mode_spec,
                    difficulty,
                )
                db.add(candidate)
                created.append(candidate)
                failed_by_block[block.id] += 1
                self.last_stats["failed_count"] = int(self.last_stats.get("failed_count") or 0) + 1
                self._increment_skip_reason("skipped_provider_incomplete")
                await db.flush()

            if block_created:
                await self._supersede_failed_attempts(
                    db,
                    existing_candidates,
                    knowledge_block_ids=[block.id],
                    replacement_candidate_id=block_created[0].id,
                    user_id=user_id,
                    generation_mode=mode_spec.generation_mode if mode_spec.persist_generation_mode else None,
                    difficulty=difficulty,
                )

        await self._recalculate_counts(db, task)
        passed = [candidate for candidate in created if candidate.validation_status == "PASSED"]
        self.last_stats["generated_count"] = len(passed)
        if difficulty == QuestionGenerationDifficulty.EASY and mode_spec.generation_mode == "TEXT_BINARY_SINGLE":
            self.last_stats["binary_verdict_stats"] = self._binary_verdict_stats(created)
        task.status = "PENDING_REVIEW" if passed else "FAILED"
        task.stage = "pending_manual_review" if passed else "knowledge_block_candidate_generation_failed"
        task.error_message = None if passed else "未能从已确认知识块生成可审核候选题"
        return created

    async def _load_blocks(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        knowledge_block_ids: list[str],
    ) -> list[DocumentKnowledgeBlock]:
        if not knowledge_block_ids:
            raise HTTPException(status_code=422, detail="必须指定 knowledge_block_ids")
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .join(SourceDocument, SourceDocument.id == DocumentKnowledgeBlock.document_id)
                .where(
                    DocumentKnowledgeBlock.id.in_(knowledge_block_ids),
                    DocumentKnowledgeBlock.tenant_id == task.tenant_id,
                    SourceDocument.generation_task_id == task.id,
                    SourceDocument.tenant_id == task.tenant_id,
                    SourceDocument.deleted_at.is_(None),
                )
                .order_by(DocumentKnowledgeBlock.page_number.asc(), DocumentKnowledgeBlock.created_at.asc())
            )
        ).all()
        if len(rows) != len(set(knowledge_block_ids)):
            raise HTTPException(status_code=422, detail="指定知识块必须全部属于当前任务资料")
        if any(row.status != "CONFIRMED" for row in rows):
            raise HTTPException(status_code=422, detail="只能使用已确认知识块生成候选题")
        return list(rows)

    async def _load_existing_candidates(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
    ) -> list[GeneratedQuestionCandidate]:
        return list(
            (
                await db.scalars(
                    select(GeneratedQuestionCandidate).where(
                        GeneratedQuestionCandidate.generation_task_id == task.id,
                        GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                        GeneratedQuestionCandidate.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    @classmethod
    def _candidate_block_ids(cls, candidate: GeneratedQuestionCandidate) -> set[str]:
        metadata = json_loads(candidate.model_metadata, {})
        block_ids = {str(item) for item in metadata.get("knowledgeBlockIds", []) if item}
        for item in json_loads(candidate.source_evidence, []):
            if not isinstance(item, dict):
                continue
            block_id = item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or item.get("source_knowledge_block_id")
            if block_id:
                block_ids.add(str(block_id))
        return block_ids

    @classmethod
    def _candidate_difficulty(cls, candidate: GeneratedQuestionCandidate) -> QuestionGenerationDifficulty:
        metadata = json_loads(candidate.model_metadata, {})
        return normalize_question_generation_difficulty(metadata.get("difficulty"))

    @classmethod
    def _usable_candidate_counts(
        cls,
        candidates: list[GeneratedQuestionCandidate],
        *,
        generation_mode: str | None = None,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> dict[str, int]:
        counts: dict[str, int] = {}
        for candidate in candidates:
            if not cls.is_knowledge_block_candidate(candidate):
                continue
            if getattr(candidate, "generation_mode", None) != generation_mode:
                continue
            if cls._candidate_difficulty(candidate) != difficulty:
                continue
            is_usable = candidate.status in {"APPROVED", "PUBLISHED"} or (
                candidate.status == "PENDING_REVIEW" and candidate.validation_status == "PASSED"
            )
            if is_usable:
                for block_id in cls._candidate_block_ids(candidate):
                    counts[block_id] = counts.get(block_id, 0) + 1
        return counts

    @classmethod
    async def _supersede_failed_attempts(
        cls,
        db: AsyncSession,
        candidates: list[GeneratedQuestionCandidate],
        *,
        knowledge_block_ids: list[str],
        replacement_candidate_id: str,
        user_id: str,
        generation_mode: str | None,
        difficulty: QuestionGenerationDifficulty,
    ) -> None:
        target_ids = {str(item) for item in knowledge_block_ids}
        now = datetime.now(UTC)
        for candidate in candidates:
            if candidate.id == replacement_candidate_id or candidate.status not in {"FAILED", "REJECTED"}:
                continue
            if candidate.generation_mode != generation_mode or cls._candidate_difficulty(candidate) != difficulty:
                continue
            if not (cls._candidate_block_ids(candidate) & target_ids):
                continue
            candidate.deleted_at = now
            candidate.updated_by = user_id
        await db.flush()

    def _candidate_from_payload(
        self,
        task: QuestionGenerationTask,
        user_id: str,
        payload: dict[str, Any],
        validation: dict[str, Any],
        provider_metadata: dict[str, Any],
        mode_spec: TextGenerationModeSpec,
        difficulty: QuestionGenerationDifficulty,
    ) -> GeneratedQuestionCandidate:
        metadata = {
            **provider_metadata,
            "provider": provider_metadata.get("provider") or getattr(self.provider, "provider_name", "mock"),
            "source": "document_knowledge_blocks",
            "knowledgeBlockIds": payload.get("knowledgeBlockIds", []),
            "generationMode": mode_spec.generation_mode,
            "difficulty": difficulty.value,
            "optionCount": mode_spec.option_count,
            "correctAnswerCount": mode_spec.correct_answer_count,
            "requiredSelectionCount": mode_spec.required_selection_count,
            "scoringMode": mode_spec.scoring_mode,
        }
        passed = validation["passed"]
        payload_hash = candidate_hash(payload)
        return GeneratedQuestionCandidate(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            source_document_id=None,
            question_type=payload["questionType"],
            stem=payload["stem"],
            options=json_dumps(payload["options"]),
            correct_answers=json_dumps(payload["correctAnswers"]),
            generation_mode=mode_spec.generation_mode if mode_spec.persist_generation_mode else None,
            required_selection_count=mode_spec.required_selection_count,
            status="PENDING_REVIEW" if passed else "FAILED",
            validation_status="PASSED" if passed else "FAILED",
            validation_result=json_dumps(
                {
                    "difficulty": difficulty.value,
                    "validatorVersion": validation.get("validatorVersion"),
                    "errors": [
                        item
                        for item in validation.get("issues", [])
                        if item.get("blocking", item.get("severity") != "warning")
                    ],
                    "knowledgeBlockValidation": validation,
                }
            ),
            generation_attempts=1,
            knowledge_point_ids="[]",
            source_evidence=json_dumps(payload["sourceEvidence"]),
            generation_prompt_version=metadata.get("prompt_version") or PROMPT_VERSION,
            review_prompt_version=VALIDATOR_VERSION,
            model_metadata=json_dumps(metadata),
            generated_at=datetime.now(UTC),
            validated_at=datetime.now(UTC),
            content_hash=payload_hash,
            validated_content_hash=payload_hash if passed else None,
            created_by=user_id,
        )

    def _payload_from_draft(
        self,
        draft: GeneratedQuestionDraft,
        block_by_id: dict[str, DocumentKnowledgeBlock],
        mode_spec: TextGenerationModeSpec,
    ) -> dict[str, Any]:
        source_ids = [str(item) for item in draft.source_knowledge_block_ids]
        correct_keys = [str(item).upper() for item in (draft.correct_option_keys or [draft.correct_option_key])]
        correct_key_set = set(correct_keys)
        options = [
            {
                "key": option["key"],
                "content": option.get("content") or option.get("text"),
                "correct": option["key"] in correct_key_set,
                "knowledgeBlockId": source_ids[0] if option["key"] in correct_key_set and source_ids else None,
            }
            for option in draft.options
        ]
        return {
            "questionType": "SINGLE_CHOICE" if not mode_spec.persist_generation_mode else mode_spec.question_type,
            "stem": normalize_public_question_stem(draft.question_text),
            "optionCount": mode_spec.option_count,
            "options": options,
            "correctAnswers": correct_keys,
            "requiredSelectionCount": mode_spec.required_selection_count,
            "knowledgeBlockIds": source_ids,
            "sourceEvidence": [self._evidence_for_block(block_by_id[block_id]) for block_id in source_ids if block_id in block_by_id],
            "analysis": draft.explanation,
            "qualityScore": draft.quality_score,
            "riskFlags": draft.risk_flags,
        }

    @staticmethod
    def _next_binary_answer_key(answer_counts: dict[str, int]) -> str:
        """Choose a random position on ties, then keep accepted answers balanced."""
        if answer_counts["A"] == answer_counts["B"]:
            return ("A", "B")[secrets.randbelow(2)]
        return "A" if answer_counts["A"] < answer_counts["B"] else "B"

    @staticmethod
    def _shuffle_four_choose_two_options(payload: dict[str, Any]) -> dict[str, Any]:
        """Randomise which two of the four slots carry the correct answers."""
        options = payload.get("options") or []
        correct_keys = {str(key).upper() for key in payload.get("correctAnswers") or []}
        if len(options) != 4 or len(correct_keys) != 2:
            return payload

        correct_options = [
            option
            for option in options
            if option.get("correct") is True or str(option.get("key") or "").upper() in correct_keys
        ]
        incorrect_options = [option for option in options if option not in correct_options]
        if len(correct_options) != 2 or len(incorrect_options) != 2:
            return payload

        # Pick 2 random positions for correct answers
        slots = ["A", "B", "C", "D"]
        correct_positions = sorted(secrets.SystemRandom().sample(slots, 2))
        incorrect_positions = [pos for pos in slots if pos not in correct_positions]

        new_options: list[dict[str, Any]] = []
        for pos in slots:
            if pos in correct_positions:
                opt = dict(correct_options[len([p for p in correct_positions if p < pos])])
            else:
                opt = dict(incorrect_options[len([p for p in incorrect_positions if p < pos])])
            opt["key"] = pos
            opt.pop("knowledgeBlockId", None)
            new_options.append(opt)

        # Restore knowledgeBlockId on correct options
        for idx, pos in enumerate(correct_positions):
            source_id = correct_options[0].get("knowledgeBlockId")
            if source_id:
                new_options[slots.index(pos)]["knowledgeBlockId"] = source_id
            elif idx == 0 and correct_options[0].get("knowledgeBlockId"):
                new_options[slots.index(pos)]["knowledgeBlockId"] = correct_options[0]["knowledgeBlockId"]

        # Map knowledgeBlockIds: each correct option gets one source block ID
        source_block_ids = list(dict.fromkeys(
            opt.get("knowledgeBlockId")
            for opt in correct_options
            if opt.get("knowledgeBlockId")
        ))
        for idx, pos in enumerate(correct_positions):
            if idx < len(source_block_ids) and source_block_ids[idx]:
                new_options[slots.index(pos)]["knowledgeBlockId"] = source_block_ids[idx]

        payload["options"] = new_options
        payload["correctAnswers"] = correct_positions
        return payload

    @staticmethod
    def _place_binary_correct_answer(payload: dict[str, Any], target_key: str) -> dict[str, Any]:
        """Move the semantically correct option to an A/B display position."""
        target_key = str(target_key).upper()
        options = payload.get("options") or []
        correct_keys = {str(key).upper() for key in payload.get("correctAnswers") or []}
        if target_key not in {"A", "B"} or len(options) != 2 or len(correct_keys) != 1:
            return payload

        correct_options = [
            option
            for option in options
            if option.get("correct") is True or str(option.get("key") or "").upper() in correct_keys
        ]
        incorrect_options = [option for option in options if option not in correct_options]
        if len(correct_options) != 1 or len(incorrect_options) != 1:
            return payload

        ordered = (
            [correct_options[0], incorrect_options[0]]
            if target_key == "A"
            else [incorrect_options[0], correct_options[0]]
        )
        remapped_options = []
        for key, option in zip(("A", "B"), ordered, strict=True):
            remapped_option = {**option, "key": key, "correct": key == target_key}
            remapped_options.append(remapped_option)
        return {**payload, "options": remapped_options, "correctAnswers": [target_key]}

    def _failure_payload(self, block: DocumentKnowledgeBlock, reason: str, mode_spec: TextGenerationModeSpec) -> dict[str, Any]:
        keys = ["A", "B", "C", "D"][: mode_spec.option_count]
        correct_keys = keys[: mode_spec.correct_answer_count]
        options = [
            {
                "key": key,
                "content": "provider output unavailable" if key == "A" else f"placeholder option {key}",
                "correct": key in correct_keys,
                "knowledgeBlockId": block.id if key in correct_keys else None,
            }
            for key in keys
        ]
        return {
            "questionType": "SINGLE_CHOICE" if not mode_spec.persist_generation_mode else mode_spec.question_type,
            "stem": reason,
            "optionCount": mode_spec.option_count,
            "options": options,
            "correctAnswers": correct_keys,
            "requiredSelectionCount": mode_spec.required_selection_count,
            "knowledgeBlockIds": [block.id],
            "sourceEvidence": [self._evidence_for_block(block)],
        }

    def _binary_verdict_stats(self, candidates: list[GeneratedQuestionCandidate]) -> dict[str, Any]:
        """EASY 二选一批量统计：'判定为不合格'类结论出现率（供验收与展示，不做硬校验）。"""
        verdict_tokens = TextCandidateHardValidator.EASY_VERDICT_TOKENS
        total = 0
        with_verdict = 0
        verdict_as_correct = 0
        for candidate in candidates:
            if candidate.validation_status != "PASSED":
                continue
            total += 1
            options = json_loads(candidate.options, [])
            correct_keys = {str(key).upper() for key in json_loads(candidate.correct_answers, [])}
            for option in options:
                text = str(option.get("content") or option.get("text") or "")
                if not any(token in text for token in verdict_tokens):
                    continue
                with_verdict += 1
                if str(option.get("key") or "").upper() in correct_keys:
                    verdict_as_correct += 1
                break
        return {
            "total": total,
            "with_verdict": with_verdict,
            "verdict_as_correct": verdict_as_correct,
            "verdict_ratio": round(with_verdict / total, 4) if total else 0.0,
            "verdict_correct_ratio": round(verdict_as_correct / total, 4) if total else 0.0,
        }

    def _increment_skip_reason(self, reason: str) -> None:
        key = str(reason or "skipped_other").strip() or "skipped_other"
        if not key.startswith("skipped_"):
            key = "skipped_other"
        skip_reasons = self.last_stats.setdefault("skip_reasons", {})
        skip_reasons[key] = int(skip_reasons.get(key) or 0) + 1
        self.last_stats["skipped_count"] = int(self.last_stats.get("skipped_count") or 0) + 1

    def _evidence_for_block(self, block: DocumentKnowledgeBlock) -> dict[str, Any]:
        return {
            "knowledgeBlockId": block.id,
            "sourceText": block.source_text,
            "standard": block.standard,
            "documentId": block.document_id,
            "pageId": block.page_id,
            "sourcePage": block.page_number,
            "sourceBlockIds": json_loads(block.source_block_ids_json, []),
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
