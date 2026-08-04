"""Hard validation for text question generation modes."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from app.core.text_generation_modes import (
    QuestionGenerationDifficulty,
    TextGenerationModeSpec,
    normalize_question_generation_difficulty,
)
from app.models.document_knowledge import DocumentKnowledgeBlock

VALIDATOR_VERSION = "text-generation-mode-v2"

AGGREGATE_OPTION_PATTERNS = (
    "以上都正确",
    "以上均正确",
    "以上都不正确",
    "以上均不正确",
    "全部正确",
    "全部不正确",
    "all of the above",
    "none of the above",
)
NEGATION_TOKENS = (
    "不",
    "无",
    "非",
    "未",
    "禁止",
    "允许",
    "可以",
    "不可",
    "不能",
    "必须",
    "无需",
    "not",
    "no",
    "without",
    "with",
    "allow",
    "allowed",
    "forbid",
    "forbidden",
    "must",
    "mustnot",
)
AUXILIARY_TOKENS = ("does", "do", "is", "are", "be")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")


def issue(code: str, field: str, reason: str, *, severity: str = "error", repairable: bool = True) -> dict[str, Any]:
    return {
        "code": code,
        "field": field,
        "reason": reason,
        "message": reason,
        "severity": severity,
        "blocking": severity != "warning",
        "repairable": repairable,
    }


def normalize_text(value: Any) -> str:
    return re.sub(r"[\s\t\r\n,，。；;:：\-—_()（）\[\]【】\"'“”‘’.。]+", "", str(value or "").lower())


def expected_option_keys(option_count: int) -> list[str]:
    return ["A", "B", "C", "D"][:option_count]


def validate_text_candidate(
    payload: dict[str, Any],
    mode_spec: TextGenerationModeSpec,
    blocks: list[DocumentKnowledgeBlock],
    *,
    difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
) -> dict[str, Any]:
    validator = TextCandidateHardValidator(mode_spec, blocks, difficulty=difficulty)
    issues = validator.validate(payload)
    return {"passed": not any(item.get("severity") != "warning" for item in issues), "issues": issues, "validatorVersion": VALIDATOR_VERSION}


class TextCandidateHardValidator:
    EASY_DOUBLE_NEGATION_PATTERNS = ("不得不", "不能不", "不是不", "无不", "未尝不", "不无")
    EASY_VERDICT_TOKENS = ("判定为不合格", "判为不合格", "按不合格处理")
    EASY_OBVIOUS_WRONG_ACTION_TOKENS = (
        "剪断",
        "剪掉",
        "砂纸",
        "锉刀",
        "磨掉",
        "擦掉",
        "抹布",
        "加润滑油",
        "继续拉",
        "继续使用",
        "熨斗",
        "烫平",
    )

    def __init__(
        self,
        mode_spec: TextGenerationModeSpec,
        blocks: list[DocumentKnowledgeBlock],
        *,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> None:
        self.mode_spec = mode_spec
        self.blocks = blocks
        self.block_by_id = {block.id: block for block in blocks}
        self.difficulty = normalize_question_generation_difficulty(difficulty)

    def validate(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        options = list(payload.get("options") or [])
        correct_keys = [str(item).upper() for item in payload.get("correctAnswers") or payload.get("correct_answers") or []]
        option_keys = [str(option.get("key") or "").upper() for option in options]
        option_texts = [str(option.get("content") or option.get("text") or "").strip() for option in options]
        expected_keys = expected_option_keys(self.mode_spec.option_count)

        stem = str(payload.get("stem") or payload.get("question_text") or "").strip()
        if not stem:
            issues.append(issue("STEM_EMPTY", "stem", "stem must not be empty", repairable=False))
        if self._question_type(payload) != self.mode_spec.question_type:
            issues.append(issue("QUESTION_TYPE_MISMATCH", "questionType", "question_type does not match generation mode", repairable=False))
        if int(payload.get("optionCount") or payload.get("option_count") or len(options)) != self.mode_spec.option_count:
            issues.append(issue("OPTION_COUNT_INVALID", "options", "option count does not match generation mode", repairable=False))
        if option_keys != expected_keys:
            issues.append(issue("OPTION_KEYS_INVALID", "options", "option keys must match the generation mode", repairable=False))
        if len(set(option_keys)) != len(option_keys):
            issues.append(issue("OPTION_KEY_DUPLICATE", "options", "option keys must be unique", repairable=False))
        if len(correct_keys) != self.mode_spec.correct_answer_count:
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", "correct answer count does not match generation mode", repairable=False))
        if any(key not in set(option_keys) for key in correct_keys):
            issues.append(issue("CORRECT_KEY_NOT_FOUND", "correctAnswers", "correct key must exist in options", repairable=False))
        required_selection_count = payload.get("requiredSelectionCount") or payload.get("required_selection_count")
        if required_selection_count is not None and int(required_selection_count) != self.mode_spec.required_selection_count:
            issues.append(issue("REQUIRED_SELECTION_COUNT_INVALID", "requiredSelectionCount", "required selection count does not match mode", repairable=False))
        issues.extend(self._validate_language(stem, option_texts, payload))

        seen_texts: set[str] = set()
        normalized_texts: list[str] = []
        for index, text in enumerate(option_texts):
            key = option_keys[index] if index < len(option_keys) else str(index)
            normalized = normalize_text(text)
            normalized_texts.append(normalized)
            if not normalized:
                issues.append(issue("OPTION_CONTENT_EMPTY", f"options.{key}", "option content must not be empty", repairable=False))
            if normalized in seen_texts:
                issues.append(issue("OPTION_DUPLICATE", f"options.{key}", "option content must be unique"))
            seen_texts.add(normalized)
        for left_index, left in enumerate(normalized_texts):
            for right_index, right in enumerate(normalized_texts[left_index + 1 :], start=left_index + 1):
                if left and right and SequenceMatcher(None, left, right).ratio() >= 0.94:
                    issues.append(
                        issue(
                            "OPTION_TOO_SIMILAR",
                            f"options.{option_keys[left_index]}/{option_keys[right_index]}",
                            "option contents are too similar",
                        )
                    )

        evidence_issues = self._validate_source_evidence(payload, correct_keys)
        issues.extend(evidence_issues)
        if self.mode_spec.generation_mode == "TEXT_BINARY_SINGLE":
            issues.extend(self._validate_binary(stem, options, correct_keys))
            if self.difficulty == QuestionGenerationDifficulty.EASY:
                issues.extend(self._validate_easy(stem, payload, options))
        elif self.mode_spec.generation_mode == "TEXT_FOUR_CHOOSE_TWO":
            issues.extend(self._validate_four_choose_two(payload, options, correct_keys))
        return issues

    def _validate_easy(
        self,
        stem: str,
        payload: dict[str, Any],
        options: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        if len(CJK_RE.findall(stem)) > 25:
            issues.append(issue("EASY_STEM_TOO_LONG", "stem", "简单题题干最多包含 25 个汉字"))

        source_ids: set[str] = set()

        def add_source_ids(value: Any) -> None:
            values = value if isinstance(value, list) else [value]
            source_ids.update(str(item) for item in values if item)

        for field in (
            "knowledgeBlockIds",
            "knowledge_block_ids",
            "sourceKnowledgeBlockIds",
            "source_knowledge_block_ids",
            "knowledgeBlockId",
            "knowledge_block_id",
            "sourceKnowledgeBlockId",
            "source_knowledge_block_id",
        ):
            add_source_ids(payload.get(field))
        for item in payload.get("sourceEvidence") or payload.get("source_evidence") or []:
            if not isinstance(item, dict):
                continue
            for field in ("knowledgeBlockId", "knowledge_block_id", "sourceKnowledgeBlockId", "source_knowledge_block_id"):
                add_source_ids(item.get(field))
        for option in options:
            for field in ("knowledgeBlockId", "knowledge_block_id", "sourceKnowledgeBlockId", "source_knowledge_block_id"):
                add_source_ids(option.get(field))
        if len(source_ids) != 1:
            issues.append(
                issue(
                    "EASY_MULTIPLE_KNOWLEDGE_POINTS",
                    "knowledgeBlockIds",
                    "简单题必须且只能引用一个来源知识块",
                    repairable=False,
                )
            )

        if any(pattern in stem for pattern in self.EASY_DOUBLE_NEGATION_PATTERNS):
            issues.append(issue("EASY_DOUBLE_NEGATION", "stem", "简单题题干不得使用双重否定"))

        option_texts = [str(option.get("content") or option.get("text") or "") for option in options]
        verdict_indexes = [
            index
            for index, text in enumerate(option_texts)
            if any(token in text for token in self.EASY_VERDICT_TOKENS)
        ]
        for verdict_index in verdict_indexes:
            other_texts = [text for index, text in enumerate(option_texts) if index != verdict_index]
            if any(
                any(token in other for token in self.EASY_OBVIOUS_WRONG_ACTION_TOKENS)
                for other in other_texts
            ):
                key = str(options[verdict_index].get("key") or "")
                issues.append(
                    issue(
                        "EASY_WEAK_VERDICT_PATTERN",
                        f"options.{key}",
                        "‘判定为不合格’与明显违规操作配对，正确项可被推测，建议人工复核",
                        severity="warning",
                    )
                )
        return issues

    def _validate_language(self, stem: str, option_texts: list[str], payload: dict[str, Any]) -> list[dict[str, Any]]:
        if not self._source_requires_chinese_output():
            return []
        generated_text = "\n".join(
            [
                stem,
                *option_texts,
                str(payload.get("explanation") or payload.get("analysis") or ""),
            ]
        )
        if self._is_english_dominant(generated_text):
            return [
                issue(
                    "LANGUAGE_MISMATCH",
                    "stem/options",
                    "Chinese source knowledge requires Simplified Chinese question and option text",
                )
            ]
        return []

    def _source_requires_chinese_output(self) -> bool:
        source_text = "\n".join(
            str(
                getattr(block, "standard", None)
                or getattr(block, "acceptance_criteria", None)
                or getattr(block, "source_text", None)
                or ""
            )
            for block in self.blocks
        )
        return len(CJK_RE.findall(source_text)) >= 4

    def _is_english_dominant(self, text: str) -> bool:
        cjk_count = len(CJK_RE.findall(text))
        latin_count = len(LATIN_RE.findall(text))
        if latin_count < 12:
            return False
        if cjk_count < 4:
            return True
        return latin_count >= cjk_count * 3

    def _question_type(self, payload: dict[str, Any]) -> str:
        raw = str(payload.get("questionType") or payload.get("question_type") or "").strip().lower()
        return {"single": "single_choice", "multiple": "multiple_choice"}.get(raw, raw)

    def _validate_source_evidence(self, payload: dict[str, Any], correct_keys: list[str]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        source_ids = [str(item) for item in payload.get("knowledgeBlockIds") or payload.get("knowledge_block_ids") or []]
        evidence = [item for item in payload.get("sourceEvidence") or payload.get("source_evidence") or [] if isinstance(item, dict)]
        if not source_ids:
            issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_IDS_MISSING", "knowledgeBlockIds", "source knowledge block id is required", repairable=False))
        for block_id in source_ids:
            block = self.block_by_id.get(block_id)
            if block is None:
                issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_NOT_FOUND", "knowledgeBlockIds", "source knowledge block does not exist", repairable=False))
            elif block.status != "CONFIRMED":
                issues.append(issue("SOURCE_KNOWLEDGE_BLOCK_NOT_CONFIRMED", "knowledgeBlockIds", "source knowledge block must be confirmed", repairable=False))
        evidence_ids = {str(item.get("knowledgeBlockId") or item.get("sourceKnowledgeBlockId") or "") for item in evidence}
        for block_id in source_ids:
            if block_id not in evidence_ids:
                issues.append(issue("SOURCE_GROUNDING_MISSING", "sourceEvidence", "source evidence must reference the source block"))
        if correct_keys and not evidence:
            issues.append(issue("CORRECT_ANSWER_SOURCE_MISSING", "sourceEvidence", "correct answer must have source evidence"))
        return issues

    def _validate_binary(self, stem: str, options: list[dict[str, Any]], correct_keys: list[str]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        if len(options) != 2:
            issues.append(issue("OPTION_COUNT_INVALID", "options", "TEXT_BINARY_SINGLE requires exactly two options", repairable=False))
        if len(correct_keys) != 1:
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", "TEXT_BINARY_SINGLE requires exactly one correct answer", repairable=False))
        if len(options) == 2:
            left = str(options[0].get("content") or options[0].get("text") or "")
            right = str(options[1].get("content") or options[1].get("text") or "")
            if self._looks_like_trivial_negation(left, right):
                issues.append(issue("TRIVIAL_NEGATION", "options", "binary options are a trivial negation pair"))
        correct_texts = [
            str(option.get("content") or option.get("text") or "")
            for option in options
            if str(option.get("key") or "").upper() in set(correct_keys)
        ]
        stem_norm = normalize_text(stem)
        for text in correct_texts:
            norm = normalize_text(text)
            if norm and len(norm) >= 4 and norm in stem_norm:
                issues.append(issue("STEM_REVEALS_ANSWER", "stem", "stem directly reveals the correct answer"))
        return issues

    def _validate_four_choose_two(
        self,
        payload: dict[str, Any],
        options: list[dict[str, Any]],
        correct_keys: list[str],
    ) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        if len(options) != 4:
            issues.append(issue("OPTION_COUNT_INVALID", "options", "TEXT_FOUR_CHOOSE_TWO requires exactly four options", repairable=False))
        if len(correct_keys) != 2:
            issues.append(issue("ANSWER_COUNT_INVALID", "correctAnswers", "TEXT_FOUR_CHOOSE_TWO requires exactly two correct answers", repairable=False))
        for option in options:
            text = str(option.get("content") or option.get("text") or "")
            if any(pattern in text.lower() for pattern in AGGREGATE_OPTION_PATTERNS):
                issues.append(issue("AGGREGATE_OPTION_FORBIDDEN", f"options.{option.get('key')}", "aggregate options are forbidden"))
            if self._looks_compound(text):
                issues.append(issue("COMPOUND_OPTION", f"options.{option.get('key')}", "each option must express one conclusion", severity="warning"))
        correct_texts = [
            str(option.get("content") or option.get("text") or "")
            for option in options
            if str(option.get("key") or "").upper() in set(correct_keys)
        ]
        if len(correct_texts) == 2 and self._too_similar(correct_texts[0], correct_texts[1]):
            issues.append(issue("CORRECT_OPTIONS_TOO_SIMILAR", "correctAnswers", "two correct options must be independent facts"))
        if self._positive_fact_count(payload) < 2:
            issues.append(issue("INSUFFICIENT_POSITIVE_FACTS", "sourceEvidence", "four-choose-two requires two independent supported facts", severity="warning"))
        return issues

    def _looks_like_trivial_negation(self, left: str, right: str) -> bool:
        left_norm = normalize_text(left)
        right_norm = normalize_text(right)
        if not left_norm or not right_norm:
            return False
        left_without = self._strip_negation_tokens(left_norm)
        right_without = self._strip_negation_tokens(right_norm)
        if left_without and left_without == right_without:
            return True
        return SequenceMatcher(None, left_without, right_without).ratio() >= 0.9 and self._token_delta_is_negation(left_norm, right_norm)

    def _strip_negation_tokens(self, text: str) -> str:
        value = text
        for token in NEGATION_TOKENS + AUXILIARY_TOKENS:
            value = value.replace(token, "")
        return value

    def _token_delta_is_negation(self, left: str, right: str) -> bool:
        return any((token in left) != (token in right) for token in NEGATION_TOKENS)

    def _too_similar(self, left: str, right: str) -> bool:
        left_norm = normalize_text(left)
        right_norm = normalize_text(right)
        return bool(left_norm and right_norm and SequenceMatcher(None, left_norm, right_norm).ratio() >= 0.94)

    def _looks_compound(self, text: str) -> bool:
        separators = re.findall(r"[;；、]| and |以及|并且|同时", text.lower())
        return len(separators) >= 2

    def _positive_fact_count(self, payload: dict[str, Any]) -> int:
        evidence = [item for item in payload.get("sourceEvidence") or payload.get("source_evidence") or [] if isinstance(item, dict)]
        fact_count = 0
        for item in evidence:
            text = str(item.get("sourceText") or item.get("standard") or "")
            clauses = [normalize_text(part) for part in re.split(r"[;；。。，,\n]+", text) if normalize_text(part)]
            fact_count += max(1, len(set(clauses))) if text else 0
        return fact_count
