"""Phase 3 document-AI candidate generation, validation, and repair services."""

from __future__ import annotations

import hashlib
import json
import re
import string
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import AIResponse, gateway
from app.models.document_knowledge import DocumentKnowledgePoint
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.services.standard_option_service import (
    OptionCompressor,
    OptionHardValidator,
)

GENERATOR_PROMPT_VERSION = "question-generator-v2"
REVIEW_PROMPT_VERSION = "question-reviewer-v2"
VALIDATOR_VERSION = "phase3-v1"
MAX_GENERATION_ATTEMPTS = 3
NORMAL_OPTION_MAX_LENGTH = 30

ALLOWED_QUESTION_TYPES = {"single_choice", "multiple_choice"}
TYPE_ALIASES = {
    "SINGLE_CHOICE": "single_choice",
    "MULTIPLE_CHOICE": "multiple_choice",
    "single_choice": "single_choice",
    "multiple_choice": "multiple_choice",
}
REPAIRABLE_CODES = {
    "DISTRACTOR_DIRECT_OPPOSITE",
    "DISTRACTOR_TOO_SIMILAR",
    "DISTRACTOR_AMBIGUOUS",
    "DISTRACTOR_TOO_CHILDISH",
    "OPTION_CONTEXT_LEAKED",
    "OPTION_NOT_ATOMIC",
    "STEM_NOT_CONCISE",
    "STEM_FORMAT_INVALID",
    "OPTION_RATIO_INVALID",
    "OPTION_COUNT_INVALID",
    "OPTION_CONTENT_INVALID",
    "ANSWER_CONSISTENCY_INVALID",
}


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _json_loads(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _candidate_content_hash(payload: dict[str, Any]) -> str:
    canonical = {
        "question_type": payload.get("questionType") or payload.get("question_type"),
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
        "correct_answers": [str(item).upper() for item in payload.get("correctAnswers") or payload.get("correct_answers") or []],
        "knowledge_point_ids": [str(item) for item in payload.get("knowledgePointIds") or payload.get("knowledge_point_ids") or []],
        "source_evidence": payload.get("sourceEvidence") or payload.get("source_evidence") or [],
    }
    text = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_question_type(value: str) -> str:
    if value == "IMAGE_SINGLE_CHOICE":
        return value
    return TYPE_ALIASES.get(value, value.lower())


def _normalize_text(value: str) -> str:
    table = str.maketrans("", "", string.punctuation + "，。！？、；：“”‘’（）【】《》—－-~～ ")
    return (value or "").lower().translate(table)


def _issue(code: str, field: str, reason: str, *, repairable: bool | None = None) -> dict[str, Any]:
    if repairable is None:
        repairable = code in REPAIRABLE_CODES
    return {"code": code, "field": field, "reason": reason, "repairable": repairable}


class CandidateOptionPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    key: str
    content: str
    correct: bool
    knowledge_point_id: str | None = Field(default=None, alias="knowledgePointId")


class SourceEvidencePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    knowledge_point_id: str = Field(alias="knowledgePointId")
    source_text: str = Field(alias="sourceText")
    document_id: str = Field(alias="documentId")
    page_id: str | None = Field(default=None, alias="pageId")
    region_id: str | None = Field(default=None, alias="regionId")
    snapshot: dict[str, Any] = Field(default_factory=dict)


class GeneratedCandidatePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    question_type: str = Field(alias="questionType")
    stem: str
    options: list[CandidateOptionPayload] = Field(min_length=2)
    correct_answers: list[str] = Field(alias="correctAnswers", min_length=1)
    knowledge_point_ids: list[str] = Field(alias="knowledgePointIds", min_length=1)
    source_evidence: list[SourceEvidencePayload] = Field(alias="sourceEvidence", min_length=1)

    def normalized(self) -> dict[str, Any]:
        data = self.model_dump(by_alias=True)
        data["questionType"] = _normalize_question_type(data["questionType"])
        return data


class SemanticReviewResult(BaseModel):
    passed: bool
    issues: list[dict[str, Any]] = Field(default_factory=list)


def knowledge_point_snapshot(point: DocumentKnowledgePoint) -> dict[str, Any]:
    return {
        "knowledge_point_id": point.id,
        "category": point.category,
        "inspection_object": point.inspection_object,
        "inspection_action": point.inspection_action,
        "standard": point.standard,
        "knowledge_text": point.knowledge_text,
        "source_text": point.source_text,
        "source_locator": _json_loads(point.source_locator, {}),
        "document_id": point.document_id,
        "page_id": point.page_id,
        "region_id": point.region_id,
    }


def recalculate_generation_task_counts_sync(task: QuestionGenerationTask, rows: list[GeneratedQuestionCandidate]) -> None:
    active = [row for row in rows if row.deleted_at is None]
    task.total_candidate_count = len(active)
    task.passed_candidate_count = sum(1 for row in active if row.validation_status == "PASSED")
    task.failed_candidate_count = sum(1 for row in active if row.validation_status == "FAILED")
    task.generated_count = task.total_candidate_count
    task.accepted_count = task.passed_candidate_count


async def recalculate_generation_task_counts(db: AsyncSession, task_id: str) -> QuestionGenerationTask:
    task = await db.get(QuestionGenerationTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="出题任务不存在")
    total = await db.scalar(
        select(func.count()).select_from(GeneratedQuestionCandidate).where(
            GeneratedQuestionCandidate.generation_task_id == task_id,
            GeneratedQuestionCandidate.deleted_at.is_(None),
        )
    ) or 0
    passed = await db.scalar(
        select(func.count()).select_from(GeneratedQuestionCandidate).where(
            GeneratedQuestionCandidate.generation_task_id == task_id,
            GeneratedQuestionCandidate.deleted_at.is_(None),
            GeneratedQuestionCandidate.validation_status == "PASSED",
        )
    ) or 0
    failed = await db.scalar(
        select(func.count()).select_from(GeneratedQuestionCandidate).where(
            GeneratedQuestionCandidate.generation_task_id == task_id,
            GeneratedQuestionCandidate.deleted_at.is_(None),
            GeneratedQuestionCandidate.validation_status == "FAILED",
        )
    ) or 0
    task.total_candidate_count = total
    task.passed_candidate_count = passed
    task.failed_candidate_count = failed
    task.generated_count = total
    task.accepted_count = passed
    return task


def shuffle_candidate_options(payload: dict[str, Any]) -> dict[str, Any]:
    """Deterministically spread correct answers across option keys."""
    options = [dict(option) for option in payload.get("options", [])]
    if len(options) < 2:
        return payload
    seed = _candidate_content_hash({**payload, "correctAnswers": [option.get("key") for option in options if option.get("correct")]})

    def sort_key(item: dict[str, Any]) -> str:
        raw = "|".join(
            [
                seed,
                str(item.get("key") or ""),
                str(item.get("content") or ""),
                "1" if item.get("correct") else "0",
                str(item.get("knowledgePointId") or item.get("knowledge_point_id") or ""),
            ]
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    shuffled = sorted(options, key=sort_key)
    relabeled: list[dict[str, Any]] = []
    for index, option in enumerate(shuffled):
        option["key"] = chr(65 + index)
        relabeled.append(option)
    payload = dict(payload)
    payload["options"] = relabeled
    payload["correctAnswers"] = [option["key"] for option in relabeled if option.get("correct")]
    return payload


class QuestionCandidateModelGenerator:
    """Generate strict candidate JSON through the shared model gateway."""

    async def generate(self, points: list[DocumentKnowledgePoint], option_count: int) -> tuple[GeneratedCandidatePayload, dict]:
        if gateway.is_mock:
            return self._mock_generate(points, option_count)
        policy = {
            "questionTypes": ["single_choice", "multiple_choice"],
            "ratio": "correct options and wrong options must be 1:1",
            "stem": "short product + part/location premise only; do not mention page numbers or document positions",
            "distractors": [
                "Never create a wrong option by simply negating the correct option.",
                "Never use childish choices such as no need to inspect, whatever, can be omitted, allow damage, allow broken stitches, allow broken edge.",
                "Wrong options must remain in the same inspection business context.",
                "Wrong options should preferably come from adjacent but different quality categories, and must not also be true under the current stem.",
                "For numeric points, use the same unit with a clearly different but plausible number.",
                "For order points, use a partially wrong order.",
                "For position points, use another plausible part/location.",
                "For stitch integrity points, use appearance/cleanliness/size/flatness requirements instead of current stitch integrity requirements.",
                "For appearance points, use structure/force/stitch requirements instead of current appearance requirements.",
                "For component integrity points, use appearance or position requirements.",
            ],
            "parallelRequirements": "If one knowledge point contains multiple parallel correct requirements, prefer a four-option two-answer question.",
            "options": [
                "Options must not repeat product, part/location, inspection action, or scene context already carried by the stem.",
                "Every option must be short and exam-like, no more than 30 Chinese characters.",
                "Correct options must contain only one atomic standard answer phrase from one atomic clause, not the full knowledge_text.",
                "Wrong options must also be short same-type labels, not full knowledge-point sentences.",
                "Never put complete object + action + standard text into any option.",
                "Never copy long original standard clauses into options. Long standard text belongs only in sourceEvidence or analysis.",
                "If a standard requirement is long, compress it to a short label before putting it into options.",
                "All options must be homogeneous: all parts, all defect types, all requirements, or all actions.",
            ],
        }
        messages = [
            {
                "role": "system",
                "content": (
                    "You generate only strict JSON for inspection multiple choice candidates. "
                    "Use only supplied confirmed knowledge points and evidence. Never output Markdown. "
                    "The stem carries product, part, action, and scene. Options carry only atomic answer phrases. "
                    "Each option must be short, homogeneous, and no more than 30 Chinese characters. "
                    "Never use full knowledge_text or original long standard clauses as an option. "
                    "Standard source text can appear in evidence/analysis only, never in options. "
                    "Wrong options must be professional distractors, not direct opposites or obviously absurd choices."
                ),
            },
            {
                "role": "user",
                "content": _json_dumps({"optionCount": option_count, "points": [knowledge_point_snapshot(p) for p in points], "policy": policy}),
            },
        ]
        started_at = _utcnow()
        response = await gateway.chat(messages)
        metadata = self._metadata_from_response(response, started_at, success=True, prompt_version=GENERATOR_PROMPT_VERSION)
        payload = self._parse_payload(response.content, points)
        return payload, metadata

    async def repair_structure(self, raw_content: str, points: list[DocumentKnowledgePoint], option_count: int) -> tuple[GeneratedCandidatePayload, dict]:
        if gateway.is_mock:
            return self._mock_generate(points, option_count)
        messages = [
            {
                "role": "system",
                "content": (
                    "Repair the invalid response into the required JSON schema only. "
                    "Options must be short atomic answer labels, no more than 30 Chinese characters, "
                    "and must not repeat stem context, full knowledge_text, or original long standard clauses. "
                    "Do not use direct-opposite or childish wrong options; use professional adjacent-category distractors."
                ),
            },
            {
                "role": "user",
                "content": _json_dumps(
                    {
                        "invalidResponse": raw_content[:2000],
                        "optionCount": option_count,
                        "points": [knowledge_point_snapshot(p) for p in points],
                        "distractorPolicy": "Wrong options must not be direct negations and must stay in the same inspection context.",
                    }
                ),
            },
        ]
        started_at = _utcnow()
        response = await gateway.chat(messages)
        metadata = self._metadata_from_response(response, started_at, success=True, prompt_version=GENERATOR_PROMPT_VERSION)
        return self._parse_payload(response.content, points), metadata

    def _mock_generate(self, points: list[DocumentKnowledgePoint], option_count: int) -> tuple[GeneratedCandidatePayload, dict]:
        parallel = _atomic_option_phrases(points[0]) if points else []
        if option_count == 4 and len(points) == 1 and len(parallel) >= 2:
            selected = points[:1]
            point = selected[0]
            question_type = "MULTIPLE_CHOICE"
            stem = self._stem_for(selected)
            distractors = make_contextual_distractors(option_content_from_point(point), point=point, peers=points, count=2, used_texts=parallel[:2])
            options = [
                {"key": "A", "content": parallel[0], "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": parallel[1], "correct": True, "knowledgePointId": point.id},
                {"key": "C", "content": distractors[0], "correct": False, "knowledgePointId": None},
                {"key": "D", "content": distractors[1], "correct": False, "knowledgePointId": None},
            ]
            correct_answers = ["A", "B"]
        elif option_count == 4 and len(points) >= 2:
            selected = points[:2]
            question_type = "MULTIPLE_CHOICE"
            stem = self._stem_for(selected)
            used = [option_content_from_point(point) for point in selected]
            first_distractor = self._distractor_for(selected[0], points, used)
            second_distractor = self._distractor_for(selected[1], points, used + [first_distractor])
            options = [
                self._option("A", selected[0], True),
                self._option("B", selected[1], True),
                {"key": "C", "content": first_distractor, "correct": False, "knowledgePointId": None},
                {"key": "D", "content": second_distractor, "correct": False, "knowledgePointId": None},
            ]
            correct_answers = ["A", "B"]
        else:
            selected = points[:1]
            question_type = "SINGLE_CHOICE"
            stem = self._stem_for(selected)
            correct_text = option_content_from_point(selected[0])
            options = [
                self._option("A", selected[0], True),
                {"key": "B", "content": self._distractor_for(selected[0], points, [correct_text]), "correct": False, "knowledgePointId": None},
            ]
            correct_answers = ["A"]
        evidence = [self._evidence(point) for point in selected]
        payload = GeneratedCandidatePayload.model_validate(
            {
                "questionType": question_type,
                "stem": stem,
                "options": options,
                "correctAnswers": correct_answers,
                "knowledgePointIds": [point.id for point in selected],
                "sourceEvidence": evidence,
            }
        )
        return payload, {
            "generation": {
                "provider": "mock",
                "model": "deterministic-phase3",
                "promptVersion": GENERATOR_PROMPT_VERSION,
                "success": True,
                "startedAt": _utcnow().isoformat(),
                "finishedAt": _utcnow().isoformat(),
            }
        }

    def _option(self, key: str, point: DocumentKnowledgePoint, correct: bool) -> dict[str, Any]:
        return {
            "key": key,
            "content": option_content_from_point(point),
            "correct": correct,
            "knowledgePointId": point.id,
        }

    def _evidence(self, point: DocumentKnowledgePoint) -> dict[str, Any]:
        snapshot = knowledge_point_snapshot(point)
        return {
            "knowledgePointId": point.id,
            "sourceText": point.source_text,
            "documentId": point.document_id,
            "pageId": point.page_id,
            "regionId": point.region_id,
            "snapshot": snapshot,
        }

    def _stem_for(self, points: list[DocumentKnowledgePoint]) -> str:
        return build_product_part_stem(points)

    def _distractor_for(self, point: DocumentKnowledgePoint, peers: list[DocumentKnowledgePoint] | None = None, used_texts: list[str] | None = None) -> str:
        return make_distractor(option_content_from_point(point), point=point, peers=peers, used_texts=used_texts)

    def _parse_payload(self, content: str, points: list[DocumentKnowledgePoint] | None = None) -> GeneratedCandidatePayload:
        data = json.loads(content)
        data = self._normalize_payload_aliases(data, points or [])
        return GeneratedCandidatePayload.model_validate(data)

    def _normalize_payload_aliases(self, data: dict[str, Any], points: list[DocumentKnowledgePoint]) -> dict[str, Any]:
        point_by_id = {point.id: point for point in points}
        data = dict(data)
        if "questionType" not in data:
            data["questionType"] = data.get("question_type") or data.get("type") or data.get("question_type_code")
        raw_answers = (
            data.get("correctAnswers")
            or data.get("correct_answers")
            or data.get("correctAnswer")
            or data.get("correct_answer")
            or data.get("answer")
            or data.get("answers")
            or []
        )
        if isinstance(raw_answers, str):
            correct_answers = [raw_answers.strip().upper()]
        else:
            correct_answers = [str(item).strip().upper() for item in raw_answers if str(item).strip()]
        normalized_options = []
        for index, option in enumerate(data.get("options") or data.get("choices") or []):
            option = dict(option)
            key = str(option.get("key") or option.get("label") or option.get("optionKey") or chr(65 + index)).strip().upper()
            correct = option.get("correct")
            if correct is None:
                correct = option.get("isCorrect")
            if correct is None:
                correct = key in correct_answers
            normalized_options.append(
                {
                    "key": key,
                    "content": _compress_option_text(
                        str(option.get("content") or option.get("text") or option.get("value") or "").strip(),
                        max_length=NORMAL_OPTION_MAX_LENGTH,
                    ),
                    "correct": bool(correct),
                    "knowledgePointId": option.get("knowledgePointId") or option.get("knowledge_point_id"),
                }
            )
        if normalized_options:
            data["options"] = normalized_options
        if not correct_answers:
            correct_answers = [option["key"] for option in normalized_options if option.get("correct")]
        data["correctAnswers"] = correct_answers

        point_ids = (
            data.get("knowledgePointIds")
            or data.get("knowledge_point_ids")
            or data.get("knowledgePoints")
            or data.get("knowledge_points")
            or []
        )
        normalized_point_ids: list[str] = []
        for item in point_ids:
            if isinstance(item, dict):
                value = item.get("id") or item.get("knowledgePointId") or item.get("knowledge_point_id")
            else:
                value = item
            if value:
                normalized_point_ids.append(str(value))
        option_point_ids = [str(option["knowledgePointId"]) for option in normalized_options if option.get("knowledgePointId")]
        if not normalized_point_ids:
            normalized_point_ids = option_point_ids
        if not normalized_point_ids and points:
            normalized_point_ids = [point.id for point in points[: max(1, len(correct_answers))]]
        data["knowledgePointIds"] = list(dict.fromkeys(normalized_point_ids))
        correct_point_ids = iter(data["knowledgePointIds"])
        for option in normalized_options:
            if option.get("correct") is True and not option.get("knowledgePointId"):
                option["knowledgePointId"] = next(correct_point_ids, data["knowledgePointIds"][0] if data["knowledgePointIds"] else None)

        raw_evidence = data.get("sourceEvidence") or data.get("source_evidence") or data.get("evidence") or data.get("sources") or []
        if isinstance(raw_evidence, dict):
            raw_evidence = [raw_evidence]
        evidence = []
        for index, item in enumerate(raw_evidence):
            if not isinstance(item, dict):
                item = {"sourceText": str(item)}
            point_id = (
                item.get("knowledgePointId")
                or item.get("knowledge_point_id")
                or item.get("id")
                or (data["knowledgePointIds"][index] if index < len(data["knowledgePointIds"]) else None)
            )
            point = point_by_id.get(str(point_id)) if point_id else None
            if point_id:
                evidence.append(
                    {
                        "knowledgePointId": str(point_id),
                        "sourceText": item.get("sourceText") or item.get("source_text") or item.get("text") or item.get("quote") or (point.source_text if point else ""),
                        "documentId": item.get("documentId") or item.get("document_id") or (point.document_id if point else ""),
                        "pageId": item.get("pageId") or item.get("page_id") or (point.page_id if point else None),
                        "regionId": item.get("regionId") or item.get("region_id") or (point.region_id if point else None),
                        "snapshot": item.get("snapshot") or (knowledge_point_snapshot(point) if point else {}),
                    }
                )
        if not evidence:
            for point_id in data["knowledgePointIds"]:
                point = point_by_id.get(point_id)
                if point:
                    evidence.append(self._evidence(point))
        data["sourceEvidence"] = evidence
        return data

    def _metadata_from_response(
        self, response: AIResponse, started_at: datetime, *, success: bool, prompt_version: str
    ) -> dict[str, Any]:
        return {
            "generation": {
                "provider": "gateway",
                "model": response.model,
                "promptVersion": prompt_version,
                "requestId": response.trace_id,
                "startedAt": started_at.isoformat(),
                "finishedAt": _utcnow().isoformat(),
                "success": success,
                "tokensInput": response.tokens_input,
                "tokensOutput": response.tokens_output,
                "latencyMs": response.latency_ms,
            }
        }


DIRECT_OPPOSITE_DEFECT_TOKENS = (
    "松线",
    "断线",
    "爆边",
    "破损",
    "脏污",
    "遗漏",
    "跳针",
    "卡滞",
    "歪斜",
    "高低",
    "色差",
    "抽纱",
    "波浪",
    "错误",
    "漏",
)

LOW_VALUE_DISTRACTOR_PHRASES = (
    "不需要检查",
    "无需检查",
    "不用检查",
    "无所谓",
    "随便",
    "可以遗漏",
    "允许遗漏",
    "允许破损",
    "允许断线",
    "允许松线",
    "允许爆边",
    "允许脏污",
    "允许跳针",
    "允许卡滞",
    "允许明显",
    "只需目视外观",
    "仅记录",
    "不按资料要求",
    "把产品扔掉",
)


def make_distractor(
    correct: str,
    *,
    point: DocumentKnowledgePoint | None = None,
    peers: list[DocumentKnowledgePoint] | None = None,
    used_texts: list[str] | None = None,
) -> str:
    return make_contextual_distractors(correct, point=point, peers=peers, count=1, used_texts=used_texts)[0]


def make_contextual_distractors(
    correct: str,
    *,
    point: DocumentKnowledgePoint | None = None,
    peers: list[DocumentKnowledgePoint] | None = None,
    count: int = 1,
    used_texts: list[str] | None = None,
) -> list[str]:
    used = {_normalize_text(item) for item in (used_texts or []) if item}
    correct_norm = _normalize_text(correct)
    candidates = _typed_distractor_candidates(correct, point)
    for peer in peers or []:
        if point is not None and peer.id == point.id:
            continue
        peer_text = option_content_from_point(peer)
        if peer_text:
            candidates.append(peer_text)
    candidates.extend(
        [
            "外观无污渍、无色差",
            "尺寸测量值在公差范围内",
            "部件位置居中且方向一致",
            "表面平整，无明显起伏",
            "受力部位车缝牢固",
            "标识内容与型号一致",
        ]
    )
    output: list[str] = []
    for candidate in candidates:
        text = str(candidate or "").strip()
        normalized = _normalize_text(text)
        if not normalized or normalized in used or normalized == correct_norm:
            continue
        if is_direct_opposite_distractor(correct, text) or is_too_childish_distractor(text):
            continue
        if SequenceMatcher(None, normalized, correct_norm).ratio() >= 0.86:
            continue
        output.append(text)
        used.add(normalized)
        if len(output) >= count:
            return output
    while len(output) < count:
        output.append(f"相邻质量要求项{len(output) + 1}")
    return output


def _compress_option_text(value: str, *, max_length: int = NORMAL_OPTION_MAX_LENGTH) -> str:
    return OptionCompressor().compress_or_original(value, max_length=max_length)


def _typed_distractor_candidates(correct: str, point: DocumentKnowledgePoint | None = None) -> list[str]:
    text = " ".join(
        filter(
            None,
            [
                correct,
                point.category if point else "",
                point.inspection_object if point else "",
                point.inspection_action if point else "",
                point.standard if point else "",
                point.knowledge_text if point else "",
            ],
        )
    )
    candidates: list[str] = []
    numeric = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm|m|次|pcs|PCS)?", correct)
    if numeric:
        value = float(numeric.group(1))
        unit = numeric.group(2) or ""
        replacement = int(value * 2) if value >= 2 and value.is_integer() else round(value + 5, 1)
        candidates.append(re.sub(r"\d+(?:\.\d+)?\s*(mm|cm|m|次|pcs|PCS)?", f"{replacement:g}{unit}", correct, count=1))
    if "边位" in text:
        candidates.append("中间位置")
    if "中间" in text or "居中" in text:
        candidates.append("边位位置")
    if "先" in text and "后" in text:
        candidates.append(re.sub(r"先(.+?)后(.+)", r"先\2后\1", correct, count=1))
    if any(token in text for token in ("松线", "断线", "跳针", "线迹", "线路", "暗线", "接驳", "车缝")):
        candidates.extend(["无污渍、无色差", "尺寸在公差范围内", "表面平整，无明显起伏"])
    if any(token in text for token in ("外观", "脏污", "污渍", "色差", "波浪", "抽纱")):
        candidates.extend(["受力部位车缝牢固", "线迹均匀、无跳针", "部件位置居中"])
    if any(token in text for token in ("遗漏", "完整", "部件", "拉尾绳", "织唛", "内唛", "磁铁扣")):
        candidates.extend(["外观无污渍、无色差", "部件位置居中且方向一致"])
    return candidates


def _parallel_requirements(text: str) -> list[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = [part.strip(" ：:，,、；;。.") for part in re.split(r"[，,、；;]", raw) if part.strip(" ：:，,、；;。.")]
    if len(parts) >= 2 and " " in parts[0]:
        first_tokens = parts[0].split()
        marker_index = next((index for index, token in enumerate(first_tokens) if any(marker in token for marker in ("无", "不", "正确", "顺畅", "平整"))), None)
        if marker_index is not None:
            parts[0] = " ".join(first_tokens[marker_index:])
    requirements = [
        part
        for part in parts
        if len(_normalize_text(part)) >= 2 and any(token in part for token in ("无", "不", "正确", "顺畅", "平整", "均匀", "牢固", "清晰", "一致"))
    ]
    return list(dict.fromkeys(requirements))


def _has_parallel_requirements(point: DocumentKnowledgePoint) -> bool:
    return len(_atomic_option_phrases(point)) >= 2


def is_too_childish_distractor(text: str) -> bool:
    content = str(text or "").strip()
    normalized = _normalize_text(content)
    if any(_normalize_text(phrase) in normalized for phrase in LOW_VALUE_DISTRACTOR_PHRASES):
        return True
    return bool(re.search(r"允许.{0,8}(松线|断线|爆边|破损|脏污|遗漏|跳针|卡滞|歪斜|高低|抽纱|波浪|错误|漏)", content))


def is_direct_opposite_distractor(correct: str, wrong: str) -> bool:
    correct_text = str(correct or "")
    wrong_text = str(wrong or "")
    correct_norm = _normalize_text(correct_text)
    wrong_norm = _normalize_text(wrong_text)
    if not correct_norm or not wrong_norm:
        return False
    if wrong_norm.startswith("不符合") and correct_norm in wrong_norm:
        return True
    if "正确" in correct_text and "错误" in wrong_text:
        return True
    for token in DIRECT_OPPOSITE_DEFECT_TOKENS:
        if (f"无{token}" in correct_text or f"不{token}" in correct_text) and re.search(rf"(允许|可以|可).{{0,4}}{re.escape(token)}", wrong_text):
            return True
    return False


def option_content_from_point(point: DocumentKnowledgePoint) -> str:
    """Return an atomic answer phrase for a confirmed knowledge point."""
    standard = str(point.standard or "").strip()
    if standard and standard not in {"无", "需"}:
        text = _compress_option_text(_clean_option_answer_phrase(standard, point))
        if len(_normalize_text(text)) >= 2:
            return text
    for phrase in _atomic_option_phrases(point):
        if len(_normalize_text(phrase)) >= 2:
            return phrase
    for raw in (point.inspection_object, point.source_text, point.knowledge_text, point.category):
        text = _compress_option_text(_clean_option_answer_phrase(str(raw or ""), point))
        if len(_normalize_text(text)) >= 2 and any(token in text for token in ("无", "不", "正确", "顺畅", "平整", "±", "mm", "次")):
            return text
    text = _compress_option_text(_clean_option_answer_phrase(point.knowledge_text or point.standard or point.source_text or "", point))
    if len(_normalize_text(text)) >= 4:
        return text
    return _compress_option_text(_strip_leading_list_marker(point.standard or point.source_text or point.knowledge_text))


def _atomic_option_phrases(point: DocumentKnowledgePoint) -> list[str]:
    primary = str(point.standard or "").strip()
    if primary and primary not in {"无", "需"}:
        source = primary
    else:
        source = str(point.category or point.knowledge_text or point.source_text or "")
    phrases: list[str] = []
    if not re.search(r"[，,、；;\n]", source):
        return []
    raw_parts = [part.strip(" ：:，,、；;。") for part in re.split(r"[，,、；;\n]", source) if part.strip(" ：:，,、；;。")]
    pending_prefix = ""
    for raw in raw_parts:
        if raw in {"无", "不", "不得", "不能"}:
            pending_prefix = raw
            continue
        text = f"{pending_prefix}{raw}" if pending_prefix else raw
        pending_prefix = ""
        text = _clean_option_answer_phrase(text, point) if primary and primary not in {"无", "需"} else _strip_leading_list_marker(text)
        compressed = OptionCompressor().compress(text, max_length=NORMAL_OPTION_MAX_LENGTH)
        if not (primary and primary not in {"无", "需"}) and compressed and point.category:
            category_prefix = re.split(r"[，,、；;\s]", str(point.category).strip(), maxsplit=1)[0]
            if category_prefix and compressed.startswith(category_prefix) and len(_normalize_text(compressed)) > len(_normalize_text(category_prefix)):
                compressed = compressed[len(category_prefix) :].strip(" ：:，,、；;。")
            inferred_part = (_infer_part_name(point) or "").removesuffix("部位")
            if inferred_part and compressed.startswith(inferred_part) and len(_normalize_text(compressed)) > len(_normalize_text(inferred_part)):
                compressed = compressed[len(inferred_part) :].strip(" ：:，,、；;。")
        if compressed and any(marker in compressed for marker in ("无", "不", "正确", "顺畅", "平整", "均匀", "牢固")):
            phrases.append(compressed)
    if not phrases:
        phrases.extend(_parallel_requirements(source))
    return list(dict.fromkeys(phrases))


def _clean_option_answer_phrase(value: str, point: DocumentKnowledgePoint) -> str:
    text = _strip_leading_list_marker(str(value or "").strip())
    text = re.sub(r"(?<![A-Za-z0-9])A\d+[A-Z0-9-]*(?![A-Za-z0-9])", "", text, flags=re.IGNORECASE)
    text = text.replace("产品", "")
    context_values = [
        point.inspection_object,
        point.inspection_action,
        _action_name_for(point),
    ]
    variants: set[str] = set()
    for raw in context_values:
        cleaned = _strip_leading_list_marker(str(raw or "").strip())
        if not cleaned:
            continue
        cleaned = re.sub(r"(?<![A-Za-z0-9])A\d+[A-Z0-9-]*(?![A-Za-z0-9])", "", cleaned, flags=re.IGNORECASE)
        cleaned = cleaned.replace("产品", "").strip(" ，,;；。")
        variants.add(cleaned)
    for variant in sorted((item for item in variants if len(_normalize_text(item)) >= 2), key=len, reverse=True):
        candidate = text.replace(variant, "")
        if len(_normalize_text(candidate)) >= 2:
            text = candidate
    text = re.sub(r"^(的)?(检验|检查|复核)?(要求|标准|结果)?(应为|为|是|需|需要|满足|要求)?", "", text)
    text = re.sub(r"(检验|检查|复核)?(要求|标准)(为|是|：|:)?", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ：:，,、；;。.")
    return text


def _strip_leading_list_marker(value: str) -> str:
    text = str(value or "").strip()
    if re.match(r"^[（(]?\s*\d{1,2}\s*[）).、．.]+\s*\S+", text):
        text = re.sub(r"^[（(]?\s*\d{1,2}\s*[）).、．.]+\s*", "", text)
    elif re.match(r"^[（(]?\s*\d{1,2}\s+(?!times\b|time\b|次\b|mm\b|cm\b|m\b|pcs\b)\S+", text, flags=re.IGNORECASE):
        text = re.sub(r"^[（(]?\s*\d{1,2}\s+", "", text)
    text = text.lstrip("）).、．. ")
    text = re.sub(r"^第\s*\d+\s*(页|項|项|条|目)\s*", "", text)
    return text.strip()


def build_product_part_stem(points: list[DocumentKnowledgePoint]) -> str:
    first = points[0]
    product = _product_name_for(first)
    part = _part_name_for(first)
    action = _action_name_for(first)
    if len(points) >= 2:
        return f"{product}的{part}，相关检验要求包括哪些？"
    return f"{product}的{part}，{action}应满足什么要求？"


def _product_name_for(point: DocumentKnowledgePoint) -> str:
    text = " ".join(
        str(value or "")
        for value in (
            point.category,
            point.inspection_object,
            point.inspection_action,
            point.standard,
            point.knowledge_text,
            point.source_text,
        )
    )
    match = re.search(r"(?<![A-Za-z0-9])(A\d+[A-Z0-9-]*)(?![A-Za-z0-9])", text, flags=re.IGNORECASE)
    if match:
        return f"{match.group(1).upper()}产品"
    return "该产品"


def _part_name_for(point: DocumentKnowledgePoint) -> str:
    product = _product_name_for(point).removesuffix("产品")
    raw = str(point.inspection_object or point.category or point.knowledge_text[:20] or "相关").strip()
    raw = re.sub(r"(?<![A-Za-z0-9])A\d+[A-Z0-9-]*(?![A-Za-z0-9])", "", raw, flags=re.IGNORECASE)
    raw = raw.replace("产品", "").strip(" ，,;；。")
    raw = _strip_leading_list_marker(raw)
    raw = raw or "相关"
    if raw == product:
        raw = "相关"
    if _looks_like_dimension_label(raw):
        return _dimension_part_name(raw)
    inferred = _infer_part_name(point)
    if inferred and (_looks_like_requirement_fragment(raw) or raw == "相关"):
        return inferred
    if raw.endswith(("部位", "位置", "流程", "作业", "工序")) or any(token in raw for token in ("尺寸", "管控")):
        return raw
    return f"{raw}部位"


def _looks_like_requirement_fragment(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    if len(_normalize_text(text)) <= 3:
        return True
    if text in {"无", "需", "线", "匀", "窄", "称"}:
        return True
    return bool(
        re.match(r"^(无|不|不断|右无|左无|线，|匀无|视|称不|窄，|中不|型号无|脏污|无线头|无褶皱)", text)
    )


def _infer_part_name(point: DocumentKnowledgePoint) -> str | None:
    text = " ".join(
        str(value or "")
        for value in (
            point.inspection_object,
            point.inspection_action,
            point.standard,
            point.knowledge_text,
            point.source_text,
        )
    )
    text = _strip_leading_list_marker(text)
    part_patterns = [
        ("手拉拉链", "拉链部位"),
        ("拉链", "拉链部位"),
        ("后幅袋口", "后幅袋口部位"),
        ("袋口", "袋口部位"),
        ("车缝线路", "车缝线路部位"),
        ("缝线路", "车缝线路部位"),
        ("转缝位", "转缝位部位"),
        ("暗线接驳", "暗线接驳部位"),
        ("刺绣线路", "刺绣线路部位"),
        ("织唛", "织唛部位"),
        ("内唛", "内唛部位"),
        ("里布", "里布部位"),
        ("内观", "内观部位"),
        ("外观", "外观部位"),
        ("型号", "型号标识部位"),
        ("双拉头", "双拉头部位"),
        ("拉尾", "拉尾部位"),
        ("磁铁扣", "磁铁扣部位"),
        ("不良品", "不良品管控流程"),
    ]
    for token, part in part_patterns:
        if token in text:
            return part
    return None


def _looks_like_dimension_label(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    dimension_hits = len(re.findall(r"\d+(?:\.\d+)?\s*(?:mm|cm|m)?\s*(?:±\s*\d+(?:\.\d+)?\s*(?:mm|cm|m)?)?", text, flags=re.IGNORECASE))
    return dimension_hits >= 1 and not any(token in text for token in ("拉链", "里布", "袋口", "外观", "暗线", "线头", "脏污", "褶皱", "刺绣"))


def _dimension_part_name(value: str) -> str:
    text = str(value or "").strip()
    if "*" in text or "×" in text:
        return "外形尺寸测量位置"
    first = re.search(r"\d+(?:\.\d+)?", text)
    if first:
        return f"{first.group(0)}mm尺寸测量位置"
    return "尺寸检验位置"


def _action_name_for(point: DocumentKnowledgePoint) -> str:
    raw = str(point.inspection_action or "检验").strip()
    raw = _strip_leading_list_marker(raw)
    return raw or "检验"


class CandidateValidationContext:
    def __init__(self, task: QuestionGenerationTask, knowledge_points: list[DocumentKnowledgePoint]):
        self.task = task
        self.knowledge_points = {point.id: point for point in knowledge_points}
        self.confirmed_points = [point for point in knowledge_points if point.status == "CONFIRMED"]
        self.selected_points = self.confirmed_points


class QuestionValidator:
    code = "VALIDATION_ERROR"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        return []


class QuestionTypeValidator(QuestionValidator):
    code = "QUESTION_TYPE_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        if _normalize_question_type(candidate.get("question_type", "")) not in ALLOWED_QUESTION_TYPES:
            return [_issue(self.code, "question_type", "本阶段只允许单选或多选候选题", repairable=False)]
        return []


class OptionCountValidator(QuestionValidator):
    code = "OPTION_COUNT_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        count = len(candidate.get("options", []))
        if count not in {2, 4}:
            return [_issue(self.code, "options", "本阶段只允许2个或4个选项")]
        return []


class OptionRatioValidator(QuestionValidator):
    code = "OPTION_RATIO_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        options = candidate.get("options", [])
        correct_count = sum(1 for option in options if option.get("correct") is True)
        wrong_count = sum(1 for option in options if option.get("correct") is False)
        if correct_count != wrong_count:
            return [_issue(self.code, "options", "正确项与错误项数量必须保持1:1")]
        return []


class AnswerConsistencyValidator(QuestionValidator):
    code = "ANSWER_CONSISTENCY_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        options = candidate.get("options", [])
        keys = [str(option.get("key", "")).upper() for option in options]
        correct_keys = [str(option.get("key", "")).upper() for option in options if option.get("correct") is True]
        answer_keys = [str(key).upper() for key in candidate.get("correct_answers", [])]
        if len(answer_keys) != len(set(answer_keys)):
            return [_issue(self.code, "correct_answers", "正确答案包含重复Key")]
        if any(key not in keys for key in answer_keys):
            return [_issue(self.code, "correct_answers", "正确答案Key不存在于选项")]
        if set(answer_keys) != set(correct_keys):
            return [_issue(self.code, "correct_answers", "正确答案与选项correct标记不一致")]
        question_type = _normalize_question_type(candidate.get("question_type", ""))
        if question_type == "single_choice" and len(answer_keys) != 1:
            return [_issue(self.code, "correct_answers", "二选一单选题只能有1个正确答案")]
        if question_type == "multiple_choice" and len(answer_keys) != 2:
            return [_issue(self.code, "correct_answers", "四选二多选题必须有2个正确答案")]
        return []


class OptionUniqueValidator(QuestionValidator):
    code = "OPTION_DUPLICATED"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        seen_keys: set[str] = set()
        seen_texts: set[str] = set()
        for index, option in enumerate(candidate.get("options", [])):
            key = str(option.get("key", "")).upper()
            content = str(option.get("content") or option.get("text") or "").strip()
            if not content:
                return [_issue(self.code, f"options.{index}", "选项内容不能为空")]
            if key in seen_keys:
                return [_issue(self.code, f"options.{key}", "选项Key重复")]
            seen_keys.add(key)
            normalized = _normalize_text(content)
            if normalized in seen_texts:
                return [_issue(self.code, f"options.{key}", "选项文本重复或仅存在标点空格差异")]
            seen_texts.add(normalized)
        return []


class OptionMeaningValidator(QuestionValidator):
    code = "OPTION_CONTENT_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        question_type = _normalize_question_type(candidate.get("question_type", ""))
        if question_type not in {"single_choice", "multiple_choice"}:
            return []
        boolean_options = {"正确", "错误", "对", "错", "是", "否", "true", "false", "yes", "no"}
        for index, option in enumerate(candidate.get("options", [])):
            content = str(option.get("content") or option.get("text") or "").strip()
            normalized = _normalize_text(content)
            if re.search(r"^[（(]?\s*\d{1,2}\s*[）).、．]\s*\S+", content):
                return [
                    _issue(
                        self.code,
                        f"options.{option.get('key') or index}",
                        "选项不能以文档列表编号开头，必须是完整的具体检验要求",
                    )
                ]
            if normalized in {_normalize_text(item) for item in boolean_options}:
                return [
                    _issue(
                        self.code,
                        f"options.{option.get('key') or index}",
                        "文档AI选择题选项必须是具体检验要求，不得使用正确/错误等判断题选项",
                    )
                ]
        return []


class OptionExamStyleValidator(QuestionValidator):
    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        question_type = _normalize_question_type(candidate.get("question_type", ""))
        if question_type not in {"single_choice", "multiple_choice"}:
            return []
        return OptionHardValidator.validate_options(
            candidate.get("options", []),
            max_length=NORMAL_OPTION_MAX_LENGTH,
            field="options",
        )


class OptionAtomicityValidator(QuestionValidator):
    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        question_type = _normalize_question_type(candidate.get("question_type", ""))
        if question_type not in {"single_choice", "multiple_choice"}:
            return []
        issues: list[dict[str, Any]] = []
        stem = str(candidate.get("stem") or "")
        stem_norm = _normalize_text(stem)
        scene_tokens = ["成品检视", "检视", "检查", "复核", "应满足什么要求"]
        for option in candidate.get("options", []):
            key = option.get("key")
            content = str(option.get("content") or option.get("text") or "").strip()
            if not content:
                continue
            content_norm = _normalize_text(content)
            point = context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id"))
            related_points = [point] if point else context.selected_points
            full_knowledge = any(self._looks_like_full_knowledge(content, related) for related in related_points)
            if full_knowledge and re.search(r"(要求|标准|应为|满足)", content):
                issues.append(_issue("OPTION_NOT_ATOMIC", f"options.{key}", "选项像完整考点文本，必须改为标准答案短语"))
                continue
            leaked_terms = self._leaked_terms(content, stem, related_points)
            if leaked_terms:
                issues.append(
                    _issue(
                        "OPTION_CONTEXT_LEAKED",
                        f"options.{key}",
                        f"选项重复包含题干上下文: {'、'.join(leaked_terms[:3])}",
                    )
                )
                continue
            for item in scene_tokens:
                if _normalize_text(item) and _normalize_text(item) in content_norm and _normalize_text(item) in stem_norm:
                    issues.append(_issue("OPTION_CONTEXT_LEAKED", f"options.{key}", "选项重复包含题干场景或提问语义"))
                    break
            if full_knowledge:
                issues.append(_issue("OPTION_NOT_ATOMIC", f"options.{key}", "选项像完整考点文本，必须改为标准答案短语"))
        return issues

    def _leaked_terms(self, content: str, stem: str, points: list[DocumentKnowledgePoint]) -> list[str]:
        content_norm = _normalize_text(content)
        stem_norm = _normalize_text(stem)
        terms: list[str] = []
        for point in points:
            for raw in (
                _product_name_for(point),
                _part_name_for(point),
                _action_name_for(point),
                point.inspection_object,
                point.inspection_action,
            ):
                term = _strip_leading_list_marker(str(raw or "").strip())
                if not term:
                    continue
                for variant in self._term_variants(term):
                    variant_norm = _normalize_text(variant)
                    if len(variant_norm) >= 3 and variant_norm in content_norm and variant_norm in stem_norm:
                        terms.append(variant)
        return list(dict.fromkeys(terms))

    def _term_variants(self, term: str) -> list[str]:
        cleaned = re.sub(r"(?<![A-Za-z0-9])A\d+[A-Z0-9-]*(?![A-Za-z0-9])", "", term, flags=re.IGNORECASE)
        cleaned = cleaned.replace("产品", "").strip(" ，,;；。")
        variants = [term, cleaned, re.sub(r"(部位|位置|流程|工序)$", "", cleaned)]
        return [item for item in variants if item]

    def _looks_like_full_knowledge(self, content: str, point: DocumentKnowledgePoint) -> bool:
        content_norm = _normalize_text(content)
        knowledge_norm = _normalize_text(point.knowledge_text or "")
        if knowledge_norm and (content_norm == knowledge_norm or SequenceMatcher(None, content_norm, knowledge_norm).ratio() >= 0.9):
            return True
        object_hit = self._has_any_variant(content_norm, point.inspection_object)
        action_hit = self._has_any_variant(content_norm, point.inspection_action)
        standard = _clean_option_answer_phrase(point.standard or "", point)
        standard_hit = bool(standard and _normalize_text(standard) in content_norm)
        return object_hit and action_hit and standard_hit

    def _has_any_variant(self, content_norm: str, value: str | None) -> bool:
        for variant in self._term_variants(str(value or "")):
            variant_norm = _normalize_text(variant)
            if len(variant_norm) >= 2 and variant_norm in content_norm:
                return True
        return False


class KnowledgePointBindingValidator(QuestionValidator):
    code = "KNOWLEDGE_POINT_BINDING_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        candidate_point_ids = set(candidate.get("knowledge_point_ids", []))
        if not candidate_point_ids:
            return [_issue(self.code, "knowledge_point_ids", "候选题必须绑定至少一个考点", repairable=False)]
        for point_id in candidate_point_ids:
            point = context.knowledge_points.get(point_id)
            if point is None or point.generation_task_id != context.task.id or point.status != "CONFIRMED":
                return [_issue(self.code, "knowledge_point_ids", "绑定考点必须属于当前任务且已确认", repairable=False)]
        for option in candidate.get("options", []):
            key = option.get("key")
            kp_id = option.get("knowledgePointId") or option.get("knowledge_point_id")
            if option.get("correct") is True and not kp_id:
                return [_issue(self.code, f"options.{key}", "正确选项必须绑定对应考点")]
            if option.get("correct") is True and kp_id not in candidate_point_ids:
                return [_issue(self.code, f"options.{key}", "正确选项绑定考点不属于候选题")]
            if option.get("correct") is False and kp_id:
                return [_issue(self.code, f"options.{key}", "错误选项不得伪造考点绑定")]
        return []


class SourceEvidenceValidator(QuestionValidator):
    code = "SOURCE_EVIDENCE_MISSING"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        evidence_list = candidate.get("source_evidence", [])
        evidence_by_point = {item.get("knowledgePointId") or item.get("knowledge_point_id"): item for item in evidence_list}
        for option in candidate.get("options", []):
            if option.get("correct") is not True:
                continue
            key = option.get("key")
            kp_id = option.get("knowledgePointId") or option.get("knowledge_point_id")
            evidence = evidence_by_point.get(kp_id)
            if not evidence:
                return [_issue(self.code, f"options.{key}", "每个正确选项必须有来源依据")]
            if not (evidence.get("sourceText") or evidence.get("source_text")):
                return [_issue(self.code, f"source_evidence.{kp_id}", "来源文本不能为空")]
            document_id = evidence.get("documentId") or evidence.get("document_id")
            if not any(evidence.get(name) for name in ("documentId", "document_id", "pageId", "page_id", "regionId", "region_id")):
                return [_issue(self.code, f"source_evidence.{kp_id}", "来源定位不能全部为空")]
            point = context.knowledge_points.get(kp_id)
            if point is None or document_id != point.document_id:
                return [_issue(self.code, f"source_evidence.{kp_id}", "来源必须对应当前任务考点")]
        return []


class StemFormatValidator(QuestionValidator):
    code = "STEM_FORMAT_INVALID"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        stem = str(candidate.get("stem") or "").strip()
        if not stem:
            return [_issue(self.code, "stem", "题干不能为空")]
        if re.search(r"第\s*\d+\s*(页|項|项|条|目)", stem):
            return [_issue(self.code, "stem", "题干不能用页码、条目或文档位置作为问题前提")]
        if re.search(r"^[（(]?\s*\d{1,2}\s*[）).、．]\s*\S+", stem):
            return [_issue(self.code, "stem", "题干不能以文档列表编号开头，必须使用产品和部位描述问题前提")]
        if re.search(r"^(目视应|无断线|无破损|无脏污|第\s*\d+)", stem):
            return [_issue(self.code, "stem", "题干必须包含产品、部位或明确检验对象")]
        if len(_normalize_text(stem)) < 8:
            return [_issue(self.code, "stem", "题干过短，无法表达完整检验场景")]
        if re.search(r"答案(是|为)|正确答案|解析|总结|以下是", stem):
            return [_issue(self.code, "stem", "题干包含答案泄露或模型式前言")]
        correct_texts = [str(option.get("content", "")) for option in candidate.get("options", []) if option.get("correct")]
        if correct_texts and all(text and text in stem for text in correct_texts):
            return [_issue(self.code, "stem", "题干不能直接列出全部正确内容")]
        return []


class DistractorSimilarityValidator(QuestionValidator):
    code = "DISTRACTOR_TOO_SIMILAR"

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> list[dict[str, Any]]:
        correct_options = [option for option in candidate.get("options", []) if option.get("correct") is True]
        wrong_options = [option for option in candidate.get("options", []) if option.get("correct") is False]
        for wrong in wrong_options:
            wrong_text = str(wrong.get("content") or "")
            wrong_norm = _normalize_text(wrong_text)
            for correct in correct_options:
                correct_text = str(correct.get("content") or "")
                if wrong_norm == _normalize_text(correct_text):
                    return [_issue(self.code, f"options.{wrong.get('key')}", "错误项与正确项完全相同或仅标点空格不同")]
                ratio = SequenceMatcher(None, wrong_norm, _normalize_text(correct_text)).ratio()
                if _is_trivial_numeric_change(correct_text, wrong_text):
                    return [_issue(self.code, f"options.{wrong.get('key')}", "错误项与正确项高度相似")]
                if ratio >= 0.88 and not _has_meaningful_numeric_change(correct_text, wrong_text):
                    return [_issue(self.code, f"options.{wrong.get('key')}", "错误项与正确项高度相似")]
        return []


def _is_trivial_numeric_change(correct: str, wrong: str) -> bool:
    c_nums = [int(value) for value in re.findall(r"\d+", correct)]
    w_nums = [int(value) for value in re.findall(r"\d+", wrong)]
    if not c_nums or len(c_nums) != len(w_nums):
        return False
    diffs = [abs(c - w) for c, w in zip(c_nums, w_nums, strict=False)]
    return all(diff <= 1 for diff in diffs)


def _has_meaningful_numeric_change(correct: str, wrong: str) -> bool:
    c_nums = [float(value) for value in re.findall(r"\d+(?:\.\d+)?", correct)]
    w_nums = [float(value) for value in re.findall(r"\d+(?:\.\d+)?", wrong)]
    if not c_nums or len(c_nums) != len(w_nums):
        return False
    return any(abs(c - w) > 1 for c, w in zip(c_nums, w_nums, strict=False))


def make_alternate_distractor(correct: str) -> str:
    return make_contextual_distractors(correct, count=1, used_texts=[correct])[0]


class QuestionHardValidationService:
    def __init__(self) -> None:
        self.validators: list[QuestionValidator] = [
            QuestionTypeValidator(),
            OptionCountValidator(),
            OptionRatioValidator(),
            AnswerConsistencyValidator(),
            OptionUniqueValidator(),
            OptionExamStyleValidator(),
            OptionMeaningValidator(),
            OptionAtomicityValidator(),
            KnowledgePointBindingValidator(),
            SourceEvidenceValidator(),
            StemFormatValidator(),
            DistractorSimilarityValidator(),
        ]

    def validate(self, candidate: dict[str, Any], context: CandidateValidationContext) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        for validator in self.validators:
            issues.extend(validator.validate(candidate, context))
        return {"passed": not issues, "issues": issues}


class QuestionSemanticReviewService:
    async def review(self, candidate: dict[str, Any], context: CandidateValidationContext) -> dict[str, Any]:
        if gateway.is_mock:
            return self._mock_review(candidate, context)
        messages = [
            {
                "role": "system",
                "content": (
                    "Review the candidate question only. Return strict JSON with passed and issues. "
                    "Do not repair or rewrite the question. "
                    "Reject wrong options that are direct opposites of correct options, use 'allow + obvious defect', "
                    "are too obviously wrong to be useful, or leave the professional inspection context. "
                    "Reject any option that repeats product, part/location, inspection action, or scene context already in the stem, "
                    "looks like full knowledge_text, or is not an atomic answer phrase. "
                    "Use code OPTION_CONTEXT_LEAKED for repeated stem context and OPTION_NOT_ATOMIC for full knowledge-point text. "
                    "Use code DISTRACTOR_DIRECT_OPPOSITE for direct negation and DISTRACTOR_TOO_CHILDISH for childish distractors."
                ),
            },
            {
                "role": "user",
                "content": _json_dumps(
                    {
                        "candidate": candidate,
                        "confirmedKnowledgePoints": [knowledge_point_snapshot(p) for p in context.confirmed_points],
                    }
                ),
            },
        ]
        started_at = _utcnow()
        response = await gateway.chat(messages)
        try:
            result = self._parse_review_response(response.content)
        except (json.JSONDecodeError, ValidationError) as exc:
            result = {
                "passed": False,
                "issues": [
                    _issue(
                        "SEMANTIC_REVIEW_INVALID",
                        "semanticValidation",
                        f"审核模型返回结构非法: {type(exc).__name__}",
                        repairable=False,
                    )
                ],
            }
        result["modelMetadata"] = {
            "provider": "gateway",
            "model": response.model,
            "promptVersion": REVIEW_PROMPT_VERSION,
            "requestId": response.trace_id,
            "startedAt": started_at.isoformat(),
            "finishedAt": _utcnow().isoformat(),
            "success": result["passed"],
        }
        return result

    def _parse_review_response(self, content: str) -> dict[str, Any]:
        data = json.loads(self._extract_json(content))
        data = self._normalize_review_aliases(data)
        return SemanticReviewResult.model_validate(data).model_dump()

    def _extract_json(self, content: str) -> str:
        text = (content or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
            text = re.sub(r"```$", "", text).strip()
        if not text.startswith("{"):
            start = text.find("{")
            end = text.rfind("}")
            if start >= 0 and end > start:
                text = text[start : end + 1]
        return text

    def _normalize_review_aliases(self, data: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(data)
        raw_passed = (
            normalized.get("passed")
            if "passed" in normalized
            else normalized.get("pass")
            if "pass" in normalized
            else normalized.get("isPassed")
            if "isPassed" in normalized
            else normalized.get("approved")
            if "approved" in normalized
            else normalized.get("valid")
            if "valid" in normalized
            else normalized.get("result")
            if "result" in normalized
            else normalized.get("status")
        )
        issues = normalized.get("issues")
        if issues is None:
            issues = normalized.get("problems") or normalized.get("errors") or normalized.get("findings") or []
        if isinstance(issues, dict):
            issues = [issues]
        if not isinstance(issues, list):
            issues = []
        normalized["issues"] = [self._normalize_review_issue(item) for item in issues]
        if isinstance(raw_passed, str):
            normalized["passed"] = raw_passed.strip().lower() in {"true", "pass", "passed", "ok", "approved", "valid", "yes"}
        elif raw_passed is None:
            normalized["passed"] = not normalized["issues"] if any(key in normalized for key in ("issues", "problems", "errors", "findings")) else False
        else:
            normalized["passed"] = bool(raw_passed)
        return normalized

    def _normalize_review_issue(self, item: Any) -> dict[str, Any]:
        if not isinstance(item, dict):
            return _issue("SEMANTIC_REVIEW_ISSUE", "semanticValidation", str(item), repairable=False)
        code = item.get("code") or item.get("type") or item.get("issueCode") or "SEMANTIC_REVIEW_ISSUE"
        field = item.get("field") or item.get("path") or item.get("target") or "semanticValidation"
        reason = item.get("reason") or item.get("message") or item.get("description") or item.get("detail") or code
        repairable = item.get("repairable")
        if repairable is None:
            repairable = str(code) in REPAIRABLE_CODES
        return {"code": str(code), "field": str(field), "reason": str(reason), "repairable": bool(repairable)}

    def _mock_review(self, candidate: dict[str, Any], context: CandidateValidationContext) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        issues.extend(OptionAtomicityValidator().validate(candidate, context))
        for option in candidate.get("options", []):
            key = option.get("key")
            content = str(option.get("content") or "")
            if option.get("correct"):
                kp_id = option.get("knowledgePointId") or option.get("knowledge_point_id")
                point = context.knowledge_points.get(kp_id)
                grounded_text = " ".join(
                    filter(None, [point.standard if point else "", point.knowledge_text if point else "", point.source_text if point else ""])
                )
                if content and not _is_grounded_option(content, grounded_text):
                    issues.append(_issue("CORRECT_OPTION_UNGROUNDED", f"options.{key}", "正确项不能从绑定考点和来源直接得出", repairable=False))
            else:
                normalized = _normalize_text(content)
                correct_options = [item for item in candidate.get("options", []) if item.get("correct")]
                for correct in correct_options:
                    correct_content = str(correct.get("content") or "")
                    if is_direct_opposite_distractor(correct_content, content):
                        issues.append(
                            _issue(
                                "DISTRACTOR_DIRECT_OPPOSITE",
                                f"options.{key}",
                                "错误项只是正确项的直接反义句，direct_opposite",
                            )
                        )
                        break
                if is_too_childish_distractor(content):
                    issues.append(
                        _issue(
                            "DISTRACTOR_TOO_CHILDISH",
                            f"options.{key}",
                            "错误项过于直接或幼稚，建议改为同业务语境下的非当前考点要求",
                        )
                    )
                current_point_text = "\n".join(
                    " ".join(
                        filter(
                            None,
                            [
                                context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id")).category
                                if option.get("correct") and context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id"))
                                else "",
                                context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id")).inspection_object
                                if option.get("correct") and context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id"))
                                else "",
                                context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id")).inspection_action
                                if option.get("correct") and context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id"))
                                else "",
                                context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id")).standard
                                if option.get("correct") and context.knowledge_points.get(option.get("knowledgePointId") or option.get("knowledge_point_id"))
                                else "",
                            ],
                        )
                    )
                    for option in candidate.get("options", [])
                )
                if normalized and normalized in _normalize_text(current_point_text):
                    issues.append(_issue("DISTRACTOR_AMBIGUOUS", f"options.{key}", "错误项在当前任务资料或其他确认考点中也可能成立"))
                childish_tokens = ("蜡烛", "800℃", "把产品扔掉", "随便", "无所谓", "不需要拉链", "candle")
                if any(token in content.lower() for token in childish_tokens):
                    issues.append(_issue("DISTRACTOR_TOO_CHILDISH", f"options.{key}", "错误项不属于同一专业语境或明显荒谬"))
        stem = str(candidate.get("stem") or "")
        if len(stem) > 60 or any(token in stem for token in ("生产线上的成品", "为确保", "全面质量检验", "工作人员应当")):
            issues.append(_issue("STEM_NOT_CONCISE", "stem", "题干包含不必要背景或重复修饰"))
        return {
            "passed": not issues,
            "issues": issues,
            "modelMetadata": {
                "provider": "mock",
                "model": "deterministic-phase3-reviewer",
                "promptVersion": REVIEW_PROMPT_VERSION,
                "requestId": None,
                "startedAt": _utcnow().isoformat(),
                "finishedAt": _utcnow().isoformat(),
                "success": not issues,
            },
        }


def _is_grounded_option(content: str, grounded_text: str) -> bool:
    content_norm = _normalize_text(content)
    grounded_norm = _normalize_text(grounded_text)
    if not content_norm:
        return False
    if content_norm in grounded_norm:
        return True
    tokens = [token for token in re.split(r"\s+", content.strip()) if token]
    meaningful = [_normalize_text(token) for token in tokens if len(_normalize_text(token)) >= 2]
    if meaningful and all(token in grounded_norm for token in meaningful):
        return True
    return SequenceMatcher(None, content_norm, grounded_norm).ratio() >= 0.45


class QuestionCandidateRepairService:
    def repair(self, candidate: dict[str, Any], issues: list[dict[str, Any]], context: CandidateValidationContext) -> dict[str, Any]:
        if not issues:
            return candidate
        repaired = json.loads(_json_dumps(candidate))
        changes: list[dict[str, Any]] = []
        issue_codes = {issue["code"] for issue in issues}
        if issue_codes <= {"DISTRACTOR_DIRECT_OPPOSITE", "DISTRACTOR_TOO_SIMILAR", "DISTRACTOR_AMBIGUOUS", "DISTRACTOR_TOO_CHILDISH"}:
            for issue_item in issues:
                key = issue_item["field"].split(".")[-1]
                for option in repaired.get("options", []):
                    if str(option.get("key")) == key and option.get("correct") is False:
                        old = option.get("content")
                        correct = self._nearest_correct(repaired)
                        new_content = make_distractor(correct, peers=context.confirmed_points, used_texts=[correct, old or ""])
                        if old == new_content:
                            new_content = make_alternate_distractor(correct)
                        option["content"] = new_content
                        changes.append({"field": f"options.{key}", "before": old, "after": option["content"]})
        elif issue_codes <= {"STEM_NOT_CONCISE", "STEM_FORMAT_INVALID"}:
            old = repaired.get("stem")
            repaired["stem"] = self._concise_stem(context)
            changes.append({"field": "stem", "before": old, "after": repaired["stem"]})
        else:
            repaired = self._rebuild_structure(repaired, context)
            changes.append({"field": "options", "before": "structural invalid", "after": "rebuilt from confirmed knowledge points"})
        repaired.setdefault("_repairChanges", []).extend(changes)
        return repaired

    def _nearest_correct(self, candidate: dict[str, Any]) -> str:
        correct = next((option for option in candidate.get("options", []) if option.get("correct")), {})
        return str(correct.get("content") or "资料要求")

    def _concise_stem(self, context: CandidateValidationContext) -> str:
        points = context.selected_points or context.confirmed_points
        return build_product_part_stem(points[:2])

    def _rebuild_structure(self, candidate: dict[str, Any], context: CandidateValidationContext) -> dict[str, Any]:
        selected = context.selected_points or context.confirmed_points
        points = selected[:2] if candidate.get("question_type") == "multiple_choice" else selected[:1]
        payload, _ = QuestionCandidateModelGenerator()._mock_generate(points, 4 if len(points) == 2 else 2)
        return payload.normalized()


class QuestionCandidateValidationOrchestrator:
    def __init__(self) -> None:
        self.hard = QuestionHardValidationService()
        self.semantic = QuestionSemanticReviewService()
        self.repair = QuestionCandidateRepairService()

    async def validate_candidate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> dict[str, Any]:
        if candidate.question_type == "IMAGE_SINGLE_CHOICE":
            result = await self._validate_image_candidate(db, candidate)
            self._apply_validation_result(candidate, result)
            await recalculate_generation_task_counts(db, task.id)
            return result
        context = await self._context(db, task, candidate)
        payload = candidate_to_payload(candidate)
        candidate.status = "VALIDATING"
        candidate.validation_status = "PENDING"
        hard_result = self.hard.validate(payload, context)
        if hard_result["passed"]:
            semantic_result = await self.semantic.review(payload, context)
        else:
            semantic_result = {"passed": False, "issues": [], "modelMetadata": None}
        result = self._validation_result(hard_result, semantic_result, _json_loads(candidate.validation_result, {}).get("repairHistory", []))
        self._apply_validation_result(candidate, result)
        await recalculate_generation_task_counts(db, task.id)
        return result

    async def _validate_image_candidate(self, db: AsyncSession, candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
        from app.models.document_image import QuestionCandidateMediaLink
        from app.services.image_candidate_service import ImageQuestionHardValidator, json_loads

        link = await db.scalar(
            select(QuestionCandidateMediaLink).where(QuestionCandidateMediaLink.question_candidate_id == candidate.id)
        )
        evidence = json_loads(candidate.source_evidence, [])
        first_evidence = evidence[0] if evidence else {}
        payload = {
            "question_type": candidate.question_type,
            "stem": candidate.stem,
            "options": json_loads(candidate.options, []),
            "answer": (json_loads(candidate.correct_answers, []) or [""])[0],
            "visual_evidence": first_evidence.get("visualEvidence") or (link.visual_evidence if link else ""),
            "standard_evidence": first_evidence.get("sourceText") or first_evidence.get("standardEvidence") or (link.standard_evidence if link else ""),
        }
        hard_result = ImageQuestionHardValidator().validate(payload, media_asset_id=link.image_asset_id if link else None)
        return {
            "passed": hard_result["passed"],
            "validatedAt": _utcnow().isoformat(),
            "validatorVersion": "image-hard-v1",
            "generatorPromptVersion": candidate.generation_prompt_version,
            "reviewPromptVersion": candidate.review_prompt_version,
            "hardValidation": hard_result,
            "semanticValidation": {"passed": hard_result["passed"], "issues": []},
            "repairHistory": json_loads(candidate.validation_result, {}).get("repairHistory", []),
        }

    async def repair_candidate(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> dict[str, Any]:
        if candidate.validation_status != "FAILED":
            raise HTTPException(status_code=409, detail="仅允许修复校验失败的候选题")
        if candidate.generation_attempts >= MAX_GENERATION_ATTEMPTS:
            raise HTTPException(status_code=409, detail="候选题已达到最大自动修复次数")
        existing = _json_loads(candidate.validation_result, {})
        issues = (existing.get("hardValidation") or {}).get("issues", []) + (existing.get("semanticValidation") or {}).get("issues", [])
        context = await self._context(db, task, candidate)
        before = candidate_to_payload(candidate)
        before_snapshot = json.loads(_json_dumps(before))
        repaired = self.repair.repair(before, issues, context)
        changes = repaired.pop("_repairChanges", [])
        candidate.stem = repaired["stem"]
        candidate.question_type = _normalize_question_type(repaired["questionType"] if "questionType" in repaired else repaired["question_type"])
        candidate.options = _json_dumps(repaired["options"])
        candidate.correct_answers = _json_dumps(repaired["correctAnswers"] if "correctAnswers" in repaired else repaired["correct_answers"])
        candidate.knowledge_point_ids = _json_dumps(repaired["knowledgePointIds"] if "knowledgePointIds" in repaired else repaired["knowledge_point_ids"])
        candidate.source_evidence = _json_dumps(repaired["sourceEvidence"] if "sourceEvidence" in repaired else repaired["source_evidence"])
        after_snapshot = candidate_to_payload(candidate)
        candidate.generation_attempts += 1
        history = existing.get("repairHistory", [])
        history.append(
            {
                "attempt": candidate.generation_attempts - 1,
                "repairedAt": _utcnow().isoformat(),
                "issues": issues,
                "changes": changes,
                "beforeCandidate": before_snapshot,
                "afterCandidate": after_snapshot,
            }
        )
        result = await self.validate_candidate(db, task, candidate)
        latest = _json_loads(candidate.validation_result, {})
        latest["repairHistory"] = history
        candidate.validation_result = _json_dumps(latest)
        return result

    async def _context(
        self, db: AsyncSession, task: QuestionGenerationTask, candidate: GeneratedQuestionCandidate
    ) -> CandidateValidationContext:
        point_ids = _json_loads(candidate.knowledge_point_ids, [])
        points = (
            await db.scalars(
                select(DocumentKnowledgePoint).where(
                    DocumentKnowledgePoint.generation_task_id == task.id,
                    DocumentKnowledgePoint.tenant_id == task.tenant_id,
                    DocumentKnowledgePoint.deleted_at.is_(None),
                    or_(DocumentKnowledgePoint.id.in_(point_ids or [""]), DocumentKnowledgePoint.status == "CONFIRMED"),
                )
            )
        ).all()
        point_id_set = set(point_ids)
        ordered = sorted(
            points,
            key=lambda point: (
                0 if point.id in point_id_set else 1,
                point.sort_order or 0,
                point.created_at,
            ),
        )
        context = CandidateValidationContext(task, ordered)
        context.selected_points = [point for point in ordered if point.id in point_id_set and point.status == "CONFIRMED"]
        return context

    def _validation_result(
        self,
        hard_result: dict[str, Any],
        semantic_result: dict[str, Any],
        repair_history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        passed = hard_result["passed"] and semantic_result["passed"]
        return {
            "passed": passed,
            "validatedAt": _utcnow().isoformat(),
            "validatorVersion": VALIDATOR_VERSION,
            "generatorPromptVersion": GENERATOR_PROMPT_VERSION,
            "reviewPromptVersion": REVIEW_PROMPT_VERSION,
            "hardValidation": hard_result,
            "semanticValidation": {
                "passed": semantic_result["passed"],
                "issues": semantic_result.get("issues", []),
            },
            "repairHistory": repair_history,
        }

    def _apply_validation_result(self, candidate: GeneratedQuestionCandidate, result: dict[str, Any]) -> None:
        candidate.validation_result = _json_dumps(result)
        candidate.validated_at = _utcnow()
        if result["passed"]:
            candidate.status = "PENDING_REVIEW"
            candidate.validation_status = "PASSED"
        else:
            candidate.status = "FAILED"
            candidate.validation_status = "FAILED"


def candidate_to_payload(candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
    return {
        "question_type": _normalize_question_type(candidate.question_type),
        "stem": candidate.stem,
        "options": _json_loads(candidate.options, []),
        "correct_answers": _json_loads(candidate.correct_answers, []),
        "knowledge_point_ids": _json_loads(candidate.knowledge_point_ids, []),
        "source_evidence": _json_loads(candidate.source_evidence, []),
    }


class QuestionCandidateGenerationService:
    def __init__(self) -> None:
        self.generator = QuestionCandidateModelGenerator()
        self.orchestrator = QuestionCandidateValidationOrchestrator()

    async def generate_for_task(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user_id: str,
        *,
        knowledge_point_ids: list[str] | None = None,
        option_count: int = 2,
    ) -> list[GeneratedQuestionCandidate]:
        if option_count not in {2, 4}:
            raise HTTPException(status_code=422, detail="optionCount 仅允许 2 或 4")
        points = await self._load_points(db, task, knowledge_point_ids)
        plans = self._plans(points, option_count)
        if not plans:
            raise HTTPException(status_code=409, detail="任务下没有可用于生成的已确认考点")
        task.status = "PROCESSING"
        task.stage = "candidate_generation"
        task.error_message = None
        await db.flush()
        created: list[GeneratedQuestionCandidate] = []
        for plan in plans:
            try:
                candidate = await self._create_candidate_from_plan(db, task, user_id, plan, option_count)
                created.append(candidate)
            except Exception as exc:
                task.error_message = f"候选题生成失败: {type(exc).__name__}: {exc}"
        task.status = "VALIDATING"
        task.stage = "candidate_validation"
        await db.flush()
        for candidate in created:
            await self._validate_with_repairs(db, task, candidate)
        await recalculate_generation_task_counts(db, task.id)
        if created:
            task.status = "PENDING_REVIEW"
            task.stage = "pending_manual_review"
            task.error_message = None
        else:
            task.status = "FAILED"
            task.stage = "candidate_generation_failed"
            task.error_message = task.error_message or "未能生成任何候选题"
        return created

    async def _load_points(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        knowledge_point_ids: list[str] | None,
    ) -> list[DocumentKnowledgePoint]:
        query = select(DocumentKnowledgePoint).where(
            DocumentKnowledgePoint.generation_task_id == task.id,
            DocumentKnowledgePoint.tenant_id == task.tenant_id,
            DocumentKnowledgePoint.deleted_at.is_(None),
        )
        if knowledge_point_ids:
            query = query.where(DocumentKnowledgePoint.id.in_(knowledge_point_ids))
        else:
            query = query.where(DocumentKnowledgePoint.status == "CONFIRMED")
        rows = (await db.scalars(query.order_by(DocumentKnowledgePoint.sort_order.asc(), DocumentKnowledgePoint.created_at.asc()))).all()
        if knowledge_point_ids and len(rows) != len(set(knowledge_point_ids)):
            raise HTTPException(status_code=422, detail="指定考点必须全部属于当前任务")
        invalid = [row.id for row in rows if row.status != "CONFIRMED"]
        if invalid:
            raise HTTPException(status_code=422, detail="只能使用已确认考点生成候选题")
        if not rows:
            raise HTTPException(status_code=409, detail="任务下没有已确认考点")
        return list(rows)

    def _plans(self, points: list[DocumentKnowledgePoint], option_count: int) -> list[list[DocumentKnowledgePoint]]:
        if option_count == 2:
            return [[point] for point in points]
        grouped: dict[tuple[str | None, str | None], list[DocumentKnowledgePoint]] = defaultdict(list)
        for point in points:
            grouped[(point.category, point.inspection_object)].append(point)
        plans: list[list[DocumentKnowledgePoint]] = []
        used: set[str] = set()
        for group_points in grouped.values():
            if len(group_points) >= 2:
                pair = group_points[:2]
                plans.append(pair)
                used.update(point.id for point in pair)
        if not plans:
            return [[point] for point in points]
        plans.extend([[point] for point in points if point.id not in used])
        return plans

    async def _create_candidate_from_plan(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user_id: str,
        points: list[DocumentKnowledgePoint],
        requested_option_count: int,
    ) -> GeneratedQuestionCandidate:
        option_count = 4 if (requested_option_count == 4 and len(points) >= 2) or (len(points) == 1 and _has_parallel_requirements(points[0])) else 2
        raw_error: dict[str, Any] | None = None
        try:
            payload, model_metadata = await self.generator.generate(points, option_count)
        except (json.JSONDecodeError, ValidationError) as exc:
            raw_error = {"errorType": type(exc).__name__, "message": str(exc)[:500]}
            try:
                payload, model_metadata = await self.generator.repair_structure(str(raw_error), points, option_count)
            except (json.JSONDecodeError, ValidationError) as repair_exc:
                payload, model_metadata = self.generator._mock_generate(points, option_count)
                model_metadata.setdefault("generation", {}).update(
                    {
                        "provider": "gateway-fallback",
                        "success": False,
                        "fallbackReason": f"{type(repair_exc).__name__}: {str(repair_exc)[:300]}",
                    }
                )
        normalized = shuffle_candidate_options(payload.normalized())
        evidence = normalized["sourceEvidence"]
        candidate = GeneratedQuestionCandidate(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            question_type=normalized["questionType"],
            stem=normalized["stem"],
            options=_json_dumps(normalized["options"]),
            correct_answers=_json_dumps(normalized["correctAnswers"]),
            status="DRAFT",
            validation_status="PENDING",
            validation_result=_json_dumps(
                {"generationError": raw_error, "repairHistory": [], "generatorPromptVersion": GENERATOR_PROMPT_VERSION}
            ),
            generation_attempts=1,
            knowledge_point_ids=_json_dumps(normalized["knowledgePointIds"]),
            source_evidence=_json_dumps(evidence),
            generation_prompt_version=GENERATOR_PROMPT_VERSION,
            review_prompt_version=REVIEW_PROMPT_VERSION,
            model_metadata=_json_dumps(model_metadata),
            generated_at=_utcnow(),
            content_hash=_candidate_content_hash(normalized),
            created_by=user_id,
        )
        db.add(candidate)
        await db.flush()
        await db.refresh(candidate)
        return candidate

    async def _validate_with_repairs(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        candidate: GeneratedQuestionCandidate,
    ) -> None:
        await self.orchestrator.validate_candidate(db, task, candidate)
        while candidate.validation_status == "FAILED" and candidate.generation_attempts < MAX_GENERATION_ATTEMPTS:
            latest = _json_loads(candidate.validation_result, {})
            issues = (latest.get("hardValidation") or {}).get("issues", []) + (latest.get("semanticValidation") or {}).get("issues", [])
            if not issues or not all(issue.get("repairable") for issue in issues):
                break
            await self.orchestrator.repair_candidate(db, task, candidate)
