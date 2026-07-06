"""Generate isolated four-option candidates from confirmed V2 knowledge blocks."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask

PROMPT_VERSION = "knowledge-block-candidate-v1"
VALIDATOR_VERSION = "knowledge-block-validator-v1"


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
    return re.sub(r"[\s\t\r\n,，。；;：:\-—_()（）\[\]【】]+", "", str(value or "").lower())


def issue(code: str, field: str, reason: str) -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": False}


def candidate_hash(payload: dict[str, Any]) -> str:
    import hashlib

    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_label(value: str | None, *, fallback: str) -> str:
    text = re.sub(r"\s+", "", str(value or "").strip(" ；;。"))
    if not text:
        return fallback
    if "；" in text:
        text = text.split("；", 1)[0]
    if ";" in text:
        text = text.split(";", 1)[0]
    if "，" in text and len(text) > 16:
        text = text.split("，", 1)[0]
    if "," in text and len(text) > 16:
        text = text.split(",", 1)[0]
    return text[:24]


class WeakQuestionValidator:
    blocked_terms = ("允许断线", "允许松线", "允许散口", "允许破损", "无需检查", "不用检查", "可以忽略", "无要求")

    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        for option in payload.get("options", []):
            text = str(option.get("content") or "")
            if any(term in text for term in self.blocked_terms):
                issues.append(issue("WEAK_DISTRACTOR", f"options.{option.get('key')}", "包含粗暴反义或弱干扰项"))
        return issues


class SourceGroundingValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        evidence = payload.get("sourceEvidence") or []
        evidence_by_block = {item.get("knowledgeBlockId"): item for item in evidence}
        issues: list[dict[str, Any]] = []
        for option in payload.get("options", []):
            if option.get("correct") is not True:
                continue
            block_id = option.get("knowledgeBlockId")
            block = block_by_id.get(block_id)
            item = evidence_by_block.get(block_id)
            if not block or not item:
                issues.append(issue("SOURCE_GROUNDING_MISSING", f"options.{option.get('key')}", "正确答案缺少来源依据"))
            elif not (item.get("sourceText") or item.get("standard")):
                issues.append(issue("SOURCE_GROUNDING_MISSING", f"sourceEvidence.{block_id}", "来源依据缺少标准文本"))
        return issues


class OptionQualityValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        options = payload.get("options") or []
        issues: list[dict[str, Any]] = []
        if [item.get("key") for item in options] != ["A", "B", "C", "D"]:
            issues.append(issue("OPTION_COUNT_INVALID", "options", "候选题必须是 A/B/C/D 四个选项"))
        stem_norm = normalize_text(payload.get("stem"))
        type_markers: set[str] = set()
        seen: set[str] = set()
        for option in options:
            text = str(option.get("content") or "").strip()
            norm = normalize_text(text)
            if len(norm) < 2:
                issues.append(issue("OPTION_TOO_SHORT", f"options.{option.get('key')}", "选项过短"))
            if norm in seen:
                issues.append(issue("OPTION_DUPLICATE", f"options.{option.get('key')}", "选项重复"))
            seen.add(norm)
            if norm and norm in stem_norm:
                issues.append(issue("OPTION_COPIES_STEM", f"options.{option.get('key')}", "选项复制题干内容"))
            type_markers.add(self._option_type(text))
        if len(type_markers - {"generic"}) > 1:
            issues.append(issue("OPTION_TYPE_MISMATCH", "options", "选项类型不一致"))
        return issues

    def _option_type(self, text: str) -> str:
        if re.search(r"\d", text):
            return "numeric"
        if any(token in text for token in ("无", "不", "平", "顺", "正确", "良好", "完整")):
            return "standard"
        if any(token in text for token in ("检查", "检验", "复核", "测量")):
            return "action"
        return "generic"


class KnowledgeBlockGroundingValidator:
    def validate(self, payload: dict[str, Any], block_by_id: dict[str, DocumentKnowledgeBlock]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        stem_norm = normalize_text(payload.get("stem"))
        correct_options = [option for option in payload.get("options", []) if option.get("correct")]
        if not correct_options:
            issues.append(issue("ANSWER_MISSING", "correctAnswers", "缺少正确答案"))
        for option in correct_options:
            block = block_by_id.get(option.get("knowledgeBlockId"))
            if not block or block.status != "CONFIRMED":
                issues.append(issue("KNOWLEDGE_BLOCK_NOT_CONFIRMED", f"options.{option.get('key')}", "正确选项必须来源于已确认知识块"))
                continue
            correct_norm = normalize_text(option.get("content"))
            standard_norm = normalize_text(block.standard or block.source_text)
            if correct_norm and correct_norm not in standard_norm:
                ratio = SequenceMatcher(None, correct_norm, standard_norm).ratio()
                if ratio < 0.55:
                    issues.append(issue("ANSWER_NOT_GROUNDED", f"options.{option.get('key')}", "正确答案与知识块标准依据不匹配"))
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

    def validate(self, payload: dict[str, Any], blocks: list[DocumentKnowledgeBlock]) -> dict[str, Any]:
        block_by_id = {block.id: block for block in blocks}
        issues: list[dict[str, Any]] = []
        for validator in self.validators:
            issues.extend(validator.validate(payload, block_by_id))
        return {"passed": not issues, "issues": issues, "validatorVersion": VALIDATOR_VERSION}


class KnowledgeBlockCandidateGenerationService:
    def __init__(self) -> None:
        self.validator = KnowledgeBlockCandidateValidationService()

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
    ) -> list[GeneratedQuestionCandidate]:
        if option_count != 4:
            raise HTTPException(status_code=422, detail="旧二选一生成链路已清理，option_count 仅支持 4")
        if any(item != "single_choice" for item in question_types):
            raise HTTPException(status_code=422, detail="知识块候选题当前仅支持 single_choice")
        blocks = await self._load_blocks(db, task, knowledge_block_ids)
        created: list[GeneratedQuestionCandidate] = []
        task.status = "PROCESSING"
        task.stage = "knowledge_block_candidate_generation"
        task.error_message = None
        await db.flush()
        for block in blocks[:max_candidates]:
            payload = self._payload_from_block(block, blocks)
            validation = self.validator.validate(payload, [block])
            candidate = GeneratedQuestionCandidate(
                tenant_id=task.tenant_id,
                generation_task_id=task.id,
                source_document_id=None,
                question_type=payload["questionType"],
                stem=payload["stem"],
                options=json_dumps(payload["options"]),
                correct_answers=json_dumps(payload["correctAnswers"]),
                status="PENDING_REVIEW" if validation["passed"] else "FAILED",
                validation_status="PASSED" if validation["passed"] else "FAILED",
                validation_result=json_dumps({"knowledgeBlockValidation": validation}),
                generation_attempts=1,
                knowledge_point_ids="[]",
                source_evidence=json_dumps(payload["sourceEvidence"]),
                generation_prompt_version=PROMPT_VERSION,
                review_prompt_version=VALIDATOR_VERSION,
                model_metadata=json_dumps(
                    {
                        "provider": "mock",
                        "source": "document_knowledge_blocks",
                        "knowledgeBlockIds": [block.id],
                        "optionCount": 4,
                    }
                ),
                generated_at=datetime.now(UTC),
                validated_at=datetime.now(UTC),
                content_hash=candidate_hash(payload),
                validated_content_hash=candidate_hash(payload) if validation["passed"] else None,
                created_by=user_id,
            )
            db.add(candidate)
            created.append(candidate)
            await db.flush()
        await self._recalculate_counts(db, task)
        task.status = "PENDING_REVIEW" if created else "FAILED"
        task.stage = "pending_manual_review" if created else "knowledge_block_candidate_generation_failed"
        task.error_message = None if created else "未能从已确认知识块生成候选题"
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
        invalid = [row.id for row in rows if row.status != "CONFIRMED"]
        if invalid:
            raise HTTPException(status_code=422, detail="只能使用已确认知识块生成候选题")
        return list(rows)

    def _payload_from_block(self, block: DocumentKnowledgeBlock, peers: list[DocumentKnowledgeBlock]) -> dict[str, Any]:
        correct = compact_label(block.standard or block.source_text, fallback="标准要求")
        distractors = self._distractors(correct, block, peers)
        options = [
            {"key": "A", "content": correct, "correct": True, "knowledgeBlockId": block.id},
            {"key": "B", "content": distractors[0], "correct": False, "knowledgeBlockId": None},
            {"key": "C", "content": distractors[1], "correct": False, "knowledgeBlockId": None},
            {"key": "D", "content": distractors[2], "correct": False, "knowledgeBlockId": None},
        ]
        stem = self._stem(block)
        return {
            "questionType": "SINGLE_CHOICE",
            "stem": stem,
            "options": options,
            "correctAnswers": ["A"],
            "knowledgeBlockIds": [block.id],
            "sourceEvidence": [
                {
                    "knowledgeBlockId": block.id,
                    "sourceText": block.source_text,
                    "standard": block.standard,
                    "documentId": block.document_id,
                    "pageId": block.page_id,
                    "sourcePage": block.page_number,
                    "sourceBlockIds": json_loads(block.source_block_ids_json, []),
                }
            ],
        }

    def _stem(self, block: DocumentKnowledgeBlock) -> str:
        obj = compact_label(block.inspection_object or "该检验对象", fallback="该检验对象")
        action = compact_label(block.inspection_action or "检验", fallback="检验")
        return f"{obj}在{action}时应符合哪项要求？"

    def _distractors(self, correct: str, block: DocumentKnowledgeBlock, peers: list[DocumentKnowledgeBlock]) -> list[str]:
        used = {normalize_text(correct)}
        distractors: list[str] = []
        for peer in peers:
            if peer.id == block.id:
                continue
            text = compact_label(peer.standard or peer.source_text, fallback="相邻标准")
            if normalize_text(text) not in used:
                distractors.append(text)
                used.add(normalize_text(text))
            if len(distractors) >= 3:
                return distractors
        templates = ["边位平整", "线路顺直", "表面洁净", "位置正确", "尺寸符合", "无明显变形"]
        for text in templates:
            if normalize_text(text) not in used:
                distractors.append(text)
                used.add(normalize_text(text))
            if len(distractors) >= 3:
                return distractors
        return distractors[:3]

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
