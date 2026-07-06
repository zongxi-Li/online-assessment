"""Unified validation and snapshot helpers for AB choice candidates."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_image import DocumentImageAsset, QuestionCandidateMediaLink
from app.models.question import GeneratedQuestionCandidate
from app.services.standard_option_service import (
    LEADING_NUMBERED_CLAUSE_RE,
    NUMBERED_CLAUSE_RE,
    OptionHardValidator,
    normalize_for_compare,
    visible_length,
)

CHOICE_OPTION_MAX_LENGTH = 20
CHOICE_KEYS = {"A", "B"}
IMAGE_DEPENDENT_WORDS = (
    "根据图片",
    "观察图片",
    "观察图中",
    "结合图片",
    "结合图中",
    "图中区域",
    "箭头所指",
    "红框位置",
    "局部截图",
)
WEAK_DISTRACTOR_PHRASES = (
    "允许断线",
    "允许松线",
    "允许散口",
    "允许破损",
    "无需检查",
    "不用检查",
    "可以忽略",
    "无要求",
)


def normalize_choice_question_type(question_type: str) -> str:
    value = str(question_type or "").strip()
    aliases = {
        "SINGLE_CHOICE": "single_choice",
        "single_choice": "single_choice",
        "IMAGE_SINGLE_CHOICE": "image_single_choice",
        "image_single_choice": "image_single_choice",
    }
    return aliases.get(value, value.lower())


def json_loads(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def option_text(option: dict[str, Any]) -> str:
    return str(option.get("text") or option.get("content") or "").strip()


def answer_keys(payload: dict[str, Any]) -> list[str]:
    answer = payload.get("answer")
    if isinstance(answer, dict):
        raw = answer.get("selected_keys") or answer.get("selectedKeys") or []
    elif isinstance(answer, list):
        raw = answer
    elif isinstance(answer, str):
        raw = [answer]
    else:
        raw = payload.get("correct_answers") or payload.get("correctAnswers") or []
    return [str(item).strip().upper() for item in raw if str(item).strip()]


def normalize_options(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for index, option in enumerate(options or []):
        key = str(option.get("key") or chr(65 + index)).strip().upper()
        text = option_text(option)
        normalized.append({**option, "key": key, "text": text, "content": text})
    return normalized


@dataclass
class ChoiceValidationResult:
    passed: bool
    issues: list[dict[str, Any]] = field(default_factory=list)
    validator_version: str = "choice-v1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": self.issues,
            "validatorVersion": self.validator_version,
        }


class ChoiceCandidateValidator:
    def issue(self, code: str, field_name: str, reason: str) -> dict[str, Any]:
        return {"code": code, "field": field_name, "reason": reason, "repairable": False}

    def validate_candidate(self, payload: dict[str, Any], *, has_media_link: bool = False) -> ChoiceValidationResult:
        normalized_type = normalize_choice_question_type(str(payload.get("question_type") or payload.get("questionType") or ""))
        checks = [
            self.validate_question_type(payload),
            self.validate_option_count(payload),
            self.validate_answer_count(payload),
            self.validate_answer_key(payload),
            self.validate_option_length(payload),
            self.validate_option_duplicate(payload),
            self.validate_option_atomicity(payload),
            self.validate_weak_distractor(payload),
            self.validate_source_evidence(payload),
        ]
        if normalized_type == "image_single_choice":
            checks.append(self.validate_image_grounding(payload, has_media_link=has_media_link))
        issues = [issue for group in checks for issue in group]
        return ChoiceValidationResult(passed=not issues, issues=issues)

    def validate_question_type(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        normalized = normalize_choice_question_type(str(payload.get("question_type") or payload.get("questionType") or ""))
        if normalized not in {"single_choice", "image_single_choice"}:
            return [self.issue("CHOICE_QUESTION_TYPE_INVALID", "question_type", "选择题链路只允许 single_choice 或 image_single_choice")]
        return []

    def validate_option_count(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        options = normalize_options(payload.get("options") or [])
        keys = {option["key"] for option in options}
        if len(options) != 2 or keys != CHOICE_KEYS:
            return [self.issue("CHOICE_OPTION_COUNT_INVALID", "options", "二选一题必须且只能包含 A、B 两个选项")]
        return []

    def validate_answer_count(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        keys = answer_keys(payload)
        if len(keys) != 1:
            return [self.issue("CHOICE_ANSWER_COUNT_INVALID", "answer.selected_keys", "单选题答案只能有一个")]
        return []

    def validate_answer_key(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        keys = answer_keys(payload)
        option_keys = {option["key"] for option in normalize_options(payload.get("options") or [])}
        if any(key not in CHOICE_KEYS for key in keys):
            return [self.issue("CHOICE_ANSWER_KEY_INVALID", "answer.selected_keys", "答案必须是 A 或 B")]
        if any(key not in option_keys for key in keys):
            return [self.issue("CHOICE_ANSWER_KEY_MISSING", "answer.selected_keys", "答案必须存在于选项中")]
        return []

    def validate_option_length(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        issues = []
        for option in normalize_options(payload.get("options") or []):
            if visible_length(option["text"]) > CHOICE_OPTION_MAX_LENGTH:
                issues.append(
                    self.issue(
                        "CHOICE_OPTION_TOO_LONG",
                        f"options.{option['key']}",
                        f"选项不得超过 {CHOICE_OPTION_MAX_LENGTH} 个中文字符",
                    )
                )
        return issues

    def validate_option_duplicate(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        seen = set()
        for option in normalize_options(payload.get("options") or []):
            normalized = normalize_for_compare(option["text"])
            if not normalized:
                return [self.issue("CHOICE_OPTION_EMPTY", f"options.{option['key']}", "选项不能为空")]
            if normalized in seen:
                return [self.issue("CHOICE_OPTION_DUPLICATED", "options", "选项文本不得重复")]
            seen.add(normalized)
        return []

    def validate_option_atomicity(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        issues = []
        for option in normalize_options(payload.get("options") or []):
            text = option["text"]
            field_name = f"options.{option['key']}"
            if "\n" in text or LEADING_NUMBERED_CLAUSE_RE.search(text) or NUMBERED_CLAUSE_RE.search(text):
                issues.append(self.issue("CHOICE_OPTION_CONTAINS_NUMBERED_CLAUSE", field_name, "选项不能包含编号条款"))
            if sum(text.count(char) for char in "，,、；;") > 2:
                issues.append(self.issue("CHOICE_OPTION_TOO_MANY_CLAUSES", field_name, "选项不能拼接多个标准条款"))
            if OptionHardValidator.too_many_parts_or_checks(text):
                issues.append(self.issue("CHOICE_OPTION_NOT_ATOMIC", field_name, "选项必须是单一检查目标短标签"))
        return issues

    def validate_weak_distractor(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        issues = []
        for option in normalize_options(payload.get("options") or []):
            if any(phrase in option["text"] for phrase in WEAK_DISTRACTOR_PHRASES):
                issues.append(self.issue("CHOICE_WEAK_DISTRACTOR", f"options.{option['key']}", "选项包含低质量反向干扰项"))
        return issues

    def validate_source_evidence(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        normalized_type = normalize_choice_question_type(str(payload.get("question_type") or payload.get("questionType") or ""))
        if normalized_type == "image_single_choice":
            return []
        if str(payload.get("source_quote") or payload.get("sourceQuote") or "").strip():
            return []
        if str(payload.get("standard_evidence") or payload.get("standardEvidence") or "").strip():
            return []
        evidence = payload.get("source_evidence") or payload.get("sourceEvidence") or []
        if isinstance(evidence, list) and any(str(item.get("sourceText") or item.get("source_text") or "").strip() for item in evidence if isinstance(item, dict)):
            return []
        return [self.issue("CHOICE_SOURCE_EVIDENCE_MISSING", "source_quote", "普通选择题必须有 source_quote 或 standard_evidence")]

    def validate_image_grounding(self, payload: dict[str, Any], *, has_media_link: bool = False) -> list[dict[str, Any]]:
        issues = []
        if not (payload.get("source_image_object_key") or payload.get("sourceImageObjectKey") or has_media_link):
            issues.append(self.issue("CHOICE_IMAGE_MISSING", "source_image_object_key", "图片题必须绑定图片"))
        if not str(payload.get("visual_evidence") or payload.get("visualEvidence") or "").strip():
            issues.append(self.issue("CHOICE_IMAGE_VISUAL_EVIDENCE_MISSING", "visual_evidence", "图片题必须有 visual_evidence"))
        stem = str(payload.get("stem") or "").strip()
        if not any(word in stem for word in IMAGE_DEPENDENT_WORDS):
            issues.append(self.issue("CHOICE_IMAGE_STEM_NOT_DEPENDENT", "stem", "图片题题干必须包含图片依赖词"))
        stripped = stem
        for word in IMAGE_DEPENDENT_WORDS:
            stripped = stripped.replace(word, "")
        if re.search(r"(以下.*正确|应满足什么要求|标准要求|正确要求是哪一项)", stripped) and not re.search(
            r"(图中|图片|区域|位置|外观|缺陷|颜色|形状|箭头|红框|截图|标注)",
            stripped,
        ):
            issues.append(self.issue("CHOICE_IMAGE_FAKE_TEXT_ONLY", "stem", "图片题不能伪装成普通文本题"))
        return issues

    def validate_answer_distribution(self, payloads: list[dict[str, Any]]) -> ChoiceValidationResult:
        keys = [answer_keys(payload)[0] for payload in payloads if len(answer_keys(payload)) == 1]
        issues = []
        if len(keys) > 1 and len(set(keys)) == 1:
            issues.append(self.issue("CHOICE_ANSWER_DISTRIBUTION_SINGLE_KEY", "answer.selected_keys", "一批选择题答案不能全部相同"))
        streak_key = None
        streak = 0
        for index, key in enumerate(keys):
            if key == streak_key:
                streak += 1
            else:
                streak_key = key
                streak = 1
            if streak > 3:
                issues.append(self.issue("CHOICE_ANSWER_DISTRIBUTION_STREAK", f"items.{index}", "连续相同答案不能超过 3 道"))
                break
        return ChoiceValidationResult(passed=not issues, issues=issues)


class ChoiceCandidateSnapshotAdapter:
    async def to_snapshot(self, db: AsyncSession, candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
        options = normalize_options(json_loads(candidate.options, []))
        selected = [str(item).upper() for item in json_loads(candidate.correct_answers, [])]
        evidence = json_loads(candidate.source_evidence, [])
        first_evidence = evidence[0] if evidence and isinstance(evidence[0], dict) else {}
        model_metadata = json_loads(candidate.model_metadata, {})
        analysis = str(model_metadata.get("analysis") or first_evidence.get("analysis") or "").strip()
        snapshot = {
            "question_type": normalize_choice_question_type(candidate.question_type),
            "stem": candidate.stem,
            "options": [{"key": option["key"], "text": option["text"]} for option in options],
            "answer": {"selected_keys": selected},
            "analysis": analysis,
            "source_document_id": candidate.source_document_id or first_evidence.get("documentId") or first_evidence.get("sourceDocumentId") or "",
            "source_page": first_evidence.get("sourcePage") or first_evidence.get("sourcePageIndex"),
            "source_quote": first_evidence.get("sourceText") or first_evidence.get("source_text") or "",
            "standard_evidence": first_evidence.get("standardEvidence") or first_evidence.get("standard_evidence") or first_evidence.get("sourceText") or "",
        }
        if snapshot["question_type"] == "image_single_choice":
            link_row = (
                await db.execute(
                    select(QuestionCandidateMediaLink, DocumentImageAsset)
                    .join(DocumentImageAsset, DocumentImageAsset.id == QuestionCandidateMediaLink.image_asset_id)
                    .where(QuestionCandidateMediaLink.question_candidate_id == candidate.id)
                    .order_by(QuestionCandidateMediaLink.created_at.asc())
                    .limit(1)
                )
            ).first()
            link = link_row[0] if link_row else None
            asset = link_row[1] if link_row else None
            snapshot.update(
                {
                    "source_image_object_key": asset.raw_object_key if asset else "",
                    "visual_evidence": link.visual_evidence if link else first_evidence.get("visualEvidence", ""),
                    "standard_evidence": link.standard_evidence if link else snapshot["standard_evidence"],
                    "source_document_id": asset.document_id if asset else snapshot["source_document_id"],
                    "source_page": asset.page_number if asset else snapshot["source_page"],
                }
            )
        return snapshot
