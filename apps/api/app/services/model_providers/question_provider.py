"""Question generation providers for confirmed knowledge blocks."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.core.text_generation_modes import (
    LEGACY_TEXT_SINGLE_FOUR,
    QuestionGenerationDifficulty,
    TextGenerationModeSpec,
    get_legacy_text_single_four_spec,
)
from app.models.document_knowledge import DocumentKnowledgeBlock
from app.services.model_providers.base import (
    GeneratedQuestionDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    QuestionGenerationResult,
)

QUESTION_PROMPT_VERSION = "knowledge-block-question-json-v2"
EASY_STEM_TEMPLATES = (
    "{obj}发现异常后正确的做法是什么？",
    "检查{obj}时以下哪种情况合格？",
    "哪种情况应判为返工或报废？",
)
EASY_MOCK_WRONG_OPTIONS = (
    "表面无异常即可放行",
    "轻微问题不影响使用，可继续检验",
    "记录后暂不处理",
    "目视正常即可放行",
)
SUPPORTED_SKIP_REASONS = {
    "INSUFFICIENT_CONTRAST": "skipped_insufficient_contrast",
    "TRIVIAL_NEGATION": "skipped_trivial_negation",
    "INSUFFICIENT_POSITIVE_FACTS": "skipped_insufficient_positive_facts",
    "INSUFFICIENT_DISTRACTORS": "skipped_insufficient_distractors",
    "AMBIGUOUS_SOURCE": "skipped_ambiguous_source",
    "UNSUPPORTED_CONTENT": "skipped_unsupported_content",
}


def _json_loads(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProviderResponseError("question provider returned invalid or truncated JSON") from exc
    if not isinstance(data, dict):
        raise ProviderResponseError("question provider JSON root must be an object")
    return data


def _text(value: str | None) -> str:
    return " ".join(str(value or "").split())


def _normalize_question_type(value: str | None) -> str:
    text = str(value or "").strip().lower()
    aliases = {"single_choice": "single_choice", "single": "single_choice", "multiple_choice": "multiple_choice"}
    return aliases.get(text, text)


def expected_option_keys(option_count: int) -> list[str]:
    return ["A", "B"] if option_count == 2 else ["A", "B", "C", "D"][:option_count]


def normalize_skip_reason(reason: str | None) -> str:
    normalized = str(reason or "").strip().upper()
    return SUPPORTED_SKIP_REASONS.get(normalized, "skipped_other")


class QuestionOptionPayload(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    key: str
    text: str = Field(validation_alias=AliasChoices("text", "content"))

    @field_validator("key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        key = str(value or "").upper()
        if key not in {"A", "B", "C", "D"}:
            raise ValueError("option key must be A/B/C/D")
        return key

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        text = _text(value)
        if not text:
            raise ValueError("option text must not be empty")
        return text


class GeneratedQuestionPayload(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    status: str = "GENERATED"
    skip_reason: str | None = Field(default=None, validation_alias=AliasChoices("skip_reason", "skipReason"))
    question_text: str | None = Field(default=None, validation_alias=AliasChoices("question_text", "stem"))
    question_type: str | None = Field(default=None, validation_alias=AliasChoices("question_type", "questionType"))
    option_count: int | None = Field(default=None, validation_alias=AliasChoices("option_count", "optionCount"))
    options: list[QuestionOptionPayload] = Field(default_factory=list)
    correct_option_key: str | None = Field(default=None, validation_alias=AliasChoices("correct_option_key", "correctOptionKey"))
    correct_option_keys: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("correct_option_keys", "correctOptionKeys"),
    )
    explanation: str = Field(default="", validation_alias=AliasChoices("explanation", "analysis"))
    source_knowledge_block_ids: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("source_knowledge_block_ids", "sourceKnowledgeBlockIds"),
    )
    quality_score: float | None = None
    risk_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_question(self) -> "GeneratedQuestionPayload":
        self.status = str(self.status or "GENERATED").strip().upper()
        if self.status == "SKIPPED":
            if not self.skip_reason:
                raise ValueError("skip_reason is required when status is SKIPPED")
            return self
        if self.status != "GENERATED":
            raise ValueError("status must be GENERATED or SKIPPED")
        if not _text(self.question_text):
            raise ValueError("question_text must not be empty")
        if not self.source_knowledge_block_ids:
            raise ValueError("source_knowledge_block_ids must not be empty")
        return self

    def to_result(self, mode_spec: TextGenerationModeSpec) -> GeneratedQuestionDraft:
        if self.status == "SKIPPED":
            reason = normalize_skip_reason(self.skip_reason)
            return GeneratedQuestionDraft(
                question_text="",
                question_type=mode_spec.question_type,
                option_count=mode_spec.option_count,
                options=[],
                correct_option_key="",
                correct_option_keys=[],
                explanation="",
                source_knowledge_block_ids=[str(item) for item in self.source_knowledge_block_ids],
                status="SKIPPED",
                skip_reason=reason,
            )
        correct_keys = [str(item).upper() for item in self.correct_option_keys]
        if not correct_keys and self.correct_option_key and mode_spec.generation_mode == LEGACY_TEXT_SINGLE_FOUR:
            correct_keys = [str(self.correct_option_key).upper()]
        if not correct_keys and self.correct_option_key:
            raise ValueError("correct_option_keys is required for explicit text generation modes")
        expected_keys = expected_option_keys(mode_spec.option_count)
        option_keys = [option.key for option in self.options]
        if self.question_type and _normalize_question_type(self.question_type) != mode_spec.question_type:
            raise ValueError("question_type does not match generation mode")
        if self.option_count is not None and self.option_count != mode_spec.option_count:
            raise ValueError("option_count does not match generation mode")
        if option_keys != expected_keys:
            raise ValueError("options must contain the expected keys in order")
        if len(correct_keys) != mode_spec.correct_answer_count:
            raise ValueError("correct_option_keys count does not match generation mode")
        if any(key not in set(expected_keys) for key in correct_keys):
            raise ValueError("correct_option_keys must exist in options")
        return GeneratedQuestionDraft(
            question_text=_text(self.question_text),
            question_type=mode_spec.question_type,
            option_count=mode_spec.option_count,
            options=[option.model_dump() for option in self.options],
            correct_option_key=correct_keys[0],
            explanation=_text(self.explanation),
            source_knowledge_block_ids=[str(item) for item in self.source_knowledge_block_ids],
            quality_score=self.quality_score,
            risk_flags=[str(item) for item in self.risk_flags],
            correct_option_keys=correct_keys,
        )


class QuestionGenerationPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    questions: list[GeneratedQuestionPayload]

    @model_validator(mode="before")
    @classmethod
    def normalize_root(cls, data: Any) -> Any:
        if isinstance(data, dict) and "questions" not in data and "results" in data:
            data = {**data, "questions": data.get("results")}
        if isinstance(data, dict) and data.get("status") == "SKIPPED":
            data = {"questions": [data]}
        return data

    @model_validator(mode="after")
    def validate_questions(self) -> "QuestionGenerationPayload":
        if not self.questions:
            raise ValueError("questions must not be empty")
        return self


class MockQuestionGenerationProvider:
    provider_name = "mock"
    model_name = "mock-knowledge-block-question"
    prompt_version = QUESTION_PROMPT_VERSION

    async def generate_questions(
        self,
        blocks: list[DocumentKnowledgeBlock],
        *,
        mode_spec: TextGenerationModeSpec,
        max_candidates: int,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> QuestionGenerationResult:
        questions: list[GeneratedQuestionDraft] = []
        for index in range(max_candidates):
            block = blocks[index % len(blocks)]
            clauses = _requirement_clauses(block.standard or block.source_text)
            correct = _answer_label(clauses[index % len(clauses)])
            options = [
                {"key": "A", "text": correct},
                {"key": "B", "text": "线迹保持顺直完整"},
                {"key": "C", "text": "表面保持洁净平整"},
                {"key": "D", "text": "位置保持正确稳定"},
            ]
            if mode_spec.generation_mode == "TEXT_FOUR_CHOOSE_TWO" and len(clauses) < 2:
                questions.append(
                    GeneratedQuestionDraft(
                        question_text="",
                        question_type=mode_spec.question_type,
                        option_count=mode_spec.option_count,
                        options=[],
                        correct_option_key="",
                        explanation="",
                        source_knowledge_block_ids=[block.id],
                        correct_option_keys=[],
                        status="SKIPPED",
                        skip_reason="skipped_insufficient_positive_facts",
                    )
                )
                continue
            correct_keys = ["A"]
            if mode_spec.option_count == 2:
                if difficulty == QuestionGenerationDifficulty.EASY:
                    options = [
                        {"key": "A", "text": correct},
                        {
                            "key": "B",
                            "text": EASY_MOCK_WRONG_OPTIONS[index % len(EASY_MOCK_WRONG_OPTIONS)],
                        },
                    ]
                else:
                    options = [
                        {"key": "A", "text": correct},
                        {"key": "B", "text": f"{_compact(block.inspection_object, '检验对象')}未复检即可放行"},
                    ]
            elif mode_spec.correct_answer_count == 2:
                second_correct = _answer_label(clauses[(index + 1) % len(clauses)])
                options = [
                    {"key": "A", "text": correct},
                    {"key": "B", "text": "异常项目无需记录即可放行"},
                    {"key": "C", "text": second_correct},
                    {"key": "D", "text": "标准不清时可凭经验检验"},
                ]
                correct_keys = ["A", "C"]
            easy_stem = (
                EASY_STEM_TEMPLATES[index % len(EASY_STEM_TEMPLATES)].format(
                    obj=_compact(block.inspection_object, "现场")[:10]
                )
                if difficulty == QuestionGenerationDifficulty.EASY and mode_spec.generation_mode == "TEXT_BINARY_SINGLE"
                else None
            )
            questions.append(
                GeneratedQuestionDraft(
                    question_text=easy_stem or (
                        f"{_compact(block.inspection_object, '该检验对象')}在执行"
                        f"{_compact(block.inspection_action, '检验')}时，第 {index + 1} 项要求中下列哪项正确？"
                    ),
                    question_type=mode_spec.question_type,
                    option_count=mode_spec.option_count,
                    options=options,
                    correct_option_key=correct_keys[0],
                    explanation=f"依据检验标准：{block.standard or block.source_text}",
                    source_knowledge_block_ids=[block.id],
                    quality_score=0.82,
                    risk_flags=[],
                    correct_option_keys=correct_keys,
                )
            )
        return QuestionGenerationResult(
            questions=questions,
            metadata=ProviderCallMetadata(
                provider=self.provider_name,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                raw_response={"questions": len(questions), "generationMode": mode_spec.generation_mode},
            ),
        )


class DeepSeekQuestionGenerationProvider:
    provider_name = "deepseek"
    prompt_version = QUESTION_PROMPT_VERSION

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 60,
        max_retries: int = 2,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @property
    def chat_completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if self.base_url.endswith("/v1"):
            return f"{self.base_url}/chat/completions"
        return f"{self.base_url}/chat/completions"

    async def generate_questions(
        self,
        blocks: list[DocumentKnowledgeBlock],
        *,
        mode_spec: TextGenerationModeSpec,
        max_candidates: int,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> QuestionGenerationResult:
        prompt = self._build_prompt(
            blocks[:max_candidates],
            mode_spec=mode_spec,
            expected_count=max_candidates,
            difficulty=difficulty,
        )
        request_payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "You output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 4096,
            "response_format": {"type": "json_object"},
        }
        started_at = time.perf_counter()
        last_error: Exception | None = None
        for _ in range(max(self.max_retries, 0) + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.post(
                        self.chat_completions_url,
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=request_payload,
                    )
                    response.raise_for_status()
                    raw_response = response.json()
                content = raw_response["choices"][0]["message"]["content"]
                metadata = ProviderCallMetadata(
                    provider=self.provider_name,
                    model_name=raw_response.get("model", self.model_name),
                    prompt_version=self.prompt_version,
                    latency_ms=int((time.perf_counter() - started_at) * 1000),
                    token_usage=raw_response.get("usage", {}),
                    raw_request=request_payload,
                    raw_response=raw_response,
                )
                return parse_question_generation_json(
                    content,
                    provider=self.provider_name,
                    model_name=self.model_name,
                    mode_spec=mode_spec,
                    metadata=metadata,
                )
            except Exception as exc:  # noqa: BLE001 - retry boundary
                last_error = exc
        raise ProviderResponseError(f"deepseek question provider failed: {last_error}") from last_error

    def parse_model_output(
        self,
        raw_output: str,
        *,
        mode_spec: TextGenerationModeSpec | None = None,
    ) -> QuestionGenerationResult:
        return parse_question_generation_json(
            raw_output,
            provider=self.provider_name,
            model_name=self.model_name,
            mode_spec=mode_spec or get_legacy_text_single_four_spec(),
        )

    def _build_prompt(
        self,
        blocks: list[DocumentKnowledgeBlock],
        *,
        mode_spec: TextGenerationModeSpec,
        expected_count: int,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> str:
        target_counts: dict[str, int] = {}
        unique_blocks: list[DocumentKnowledgeBlock] = []
        for block in blocks:
            target_counts[block.id] = target_counts.get(block.id, 0) + 1
            if target_counts[block.id] == 1:
                unique_blocks.append(block)
        items = [
            {
                "id": block.id,
                "inspection_object": block.inspection_object,
                "inspection_action": block.inspection_action,
                "standard": block.standard,
                "source_text": block.source_text,
                "status": block.status,
            }
            for block in unique_blocks
        ]
        option_count = mode_spec.option_count
        mode_prefix = (
            f"Generation mode: {mode_spec.generation_mode}. question_type={mode_spec.question_type}; "
            f"option_count={mode_spec.option_count}; correct_answer_count={mode_spec.correct_answer_count}; "
            f"required_selection_count={mode_spec.required_selection_count}; scoring_mode={mode_spec.scoring_mode}.\n"
            f"{prompt_rules_for_mode(mode_spec, difficulty=difficulty)}\n"
            "Use correct_option_keys as an array for all explicit text generation modes. "
            "Only legacy four-option single-choice compatibility may use correct_option_key.\n"
            "If the block is unsuitable, return status SKIPPED with skip_reason one of: "
            "INSUFFICIENT_CONTRAST, TRIVIAL_NEGATION, INSUFFICIENT_POSITIVE_FACTS, "
            "INSUFFICIENT_DISTRACTORS, AMBIGUOUS_SOURCE, UNSUPPORTED_CONTENT.\n"
        )
        return (
            mode_prefix
            + "Generate text candidate questions from CONFIRMED knowledge blocks only.\n"
            "Do not read or infer from the original PDF. Use only the provided knowledge block JSON.\n"
            "Output question_text, options, and explanation in Simplified Chinese. Keep brand names, model codes, "
            "units, and technical abbreviations unchanged when needed, but do not translate the whole question into English.\n"
            "Write every question as a standalone exam question. Never mention knowledge blocks, source materials, "
            "provided information, or phrases such as '根据知识块' in question_text.\n"
            f"Return exactly {expected_count} questions. Every question must use exactly one of the provided knowledge block IDs.\n"
            f"Required question count per knowledge block ID: {json.dumps(target_counts, ensure_ascii=False)}. Satisfy every count exactly.\n"
            "When one knowledge block needs multiple questions, test different independent requirements and do not repeat the same stem or answer.\n"
            f"option_count must be {option_count}. Output JSON only using this schema:\n"
            f"{json.dumps(prompt_json_schema_for_mode(mode_spec), ensure_ascii=False)}\n"
            "Avoid weak reverse distractors such as allowing loose thread, broken thread, scatter opening, or ignoring checks.\n"
            f"Knowledge blocks:\n{json.dumps(items, ensure_ascii=False)}"
        )


def prompt_rules_for_mode(
    mode_spec: TextGenerationModeSpec,
    *,
    difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
) -> str:
    if mode_spec.generation_mode == "TEXT_BINARY_SINGLE":
        standard_rules = (
            "TEXT_BINARY_SINGLE rules: generate exactly two options and exactly one correct answer. "
            "Both options must be on the same judgment dimension. The distractor must be a realistic wrong operation, "
            "wrong condition, wrong standard, or common misunderstanding. Do not create a trivial negation pair, "
            "do not make one option absurd, do not make the stem copy the correct answer phrase, and skip with "
            "INSUFFICIENT_CONTRAST or TRIVIAL_NEGATION when the source cannot support a non-trivial contrast."
        )
        if difficulty != QuestionGenerationDifficulty.EASY:
            return standard_rules
        return standard_rules + (
            " 当前为简单出题模式，面向阅读能力较弱的一线工人。"
            "每道题只考一个知识点，只能引用一个来源知识块；题干使用简短、直接、口语化的中文，最多 25 个汉字；"
            "不使用双重否定，不使用‘以下哪项错误’或‘以下哪项不正确’等反向提问，不设置多个前置条件；"
            "三种问法必须混合生成、交替使用，禁止整卷使用同一问法："
            "（一）处置型，如‘发现XX后正确的做法是什么？’；"
            "（二）判定型，如‘检查XX时以下哪种情况合格？’；"
            "（三）条件型，如‘哪种情况应判为返工或报废？’。"
            "两个选项必须是同一判断维度的相反结论（如合格与不合格、允许与不允许、返工与继续使用、"
            "必须报告与自行处理），选项措辞尽量对称、长度相近；"
            "错误项要写成现场真实存在、看起来合理但违背标准细节的判断，例如‘表面脏污不影响使用，可继续检验’、"
            "‘轻微划痕无碍功能，放行即可’，"
            "禁止生成明显违规操作（如剪掉断线继续使用、砂纸打磨划痕、继续拉直到不暴边）和荒谬选项，"
            "不得让选项复制题干措辞；"
            "‘判定为不合格’类结论可以出现在正确项或错误项，但整批试卷中作为选项的‘判定为不合格’出现频率"
            "不得超过 25%，且不得总与明显违规操作配对，同一知识块的多道题必须使用不同结论；"
            "不得改变、降低或虚构原始质量标准；如果来源无法生成符合要求的简单题则返回 SKIPPED。"
        )
    if mode_spec.generation_mode == "TEXT_FOUR_CHOOSE_TWO":
        return (
            "TEXT_FOUR_CHOOSE_TWO rules: generate exactly four options and exactly two correct answers. "
            "Each option must express one independently judgeable conclusion on the same semantic dimension. "
            "The two correct options must be two different facts, not synonym rewrites or split wording of one fact. "
            "The two distractors must be realistic. Never use aggregate options such as all of the above or none of the above. "
            "Skip with INSUFFICIENT_POSITIVE_FACTS or INSUFFICIENT_DISTRACTORS if the source does not support two "
            "independent correct facts and two plausible wrong options."
        )
    return (
        "LEGACY_TEXT_SINGLE_FOUR rules: keep the existing four-option single-choice behavior. "
        "Generate exactly four options and exactly one correct answer."
    )


def prompt_json_schema_for_mode(mode_spec: TextGenerationModeSpec) -> dict[str, Any]:
    option_keys = expected_option_keys(mode_spec.option_count)
    question: dict[str, Any] = {
        "status": "GENERATED",
        "question_text": "Standalone exam stem.",
        "question_type": mode_spec.question_type,
        "option_count": mode_spec.option_count,
        "options": [{"key": key, "text": f"Option {key} text"} for key in option_keys],
        "explanation": "Short explanation grounded in the source knowledge block.",
        "source_knowledge_block_ids": ["kb_001"],
        "quality_score": 0.86,
        "risk_flags": [],
    }
    correct_keys = option_keys[: mode_spec.correct_answer_count]
    if mode_spec.persist_generation_mode:
        question["correct_option_keys"] = correct_keys
    else:
        question["correct_option_key"] = correct_keys[0]
    skipped = {
        "status": "SKIPPED",
        "skip_reason": "INSUFFICIENT_POSITIVE_FACTS",
        "source_knowledge_block_ids": ["kb_001"],
    }
    return {"questions": [question, skipped]}


def parse_question_generation_json(
    raw_output: str,
    *,
    provider: str,
    model_name: str,
    mode_spec: TextGenerationModeSpec | None = None,
    metadata: ProviderCallMetadata | None = None,
) -> QuestionGenerationResult:
    spec = mode_spec or get_legacy_text_single_four_spec()
    data = _json_loads(raw_output)
    try:
        payload = QuestionGenerationPayload.model_validate(data)
        questions = [item.to_result(spec) for item in payload.questions]
    except ValidationError as exc:
        raise ProviderResponseError("question provider JSON schema is invalid") from exc
    except ValueError as exc:
        raise ProviderResponseError("question provider JSON schema is invalid") from exc
    meta = metadata or ProviderCallMetadata(
        provider=provider,
        model_name=model_name,
        prompt_version=QUESTION_PROMPT_VERSION,
        raw_response=data,
    )
    return QuestionGenerationResult(questions=questions, metadata=meta)


def _compact(value: str | None, fallback: str) -> str:
    text = _text(value).strip(" ，,。；;")
    if not text:
        return fallback
    for sep in ("；", ";", "，", ","):
        if sep in text and len(text) > 16:
            text = text.split(sep, 1)[0]
    return text[:40]


def _answer_label(value: str | None) -> str:
    text = _text(value).strip(" ，,。；;")
    if not text:
        return "符合标准要求"
    if ":" in text:
        text = text.split(":", 1)[1].strip()
    for sep in (" and ", "；", ";", "，", ",", "。", "."):
        if sep in text and len(text) > 14:
            text = text.split(sep, 1)[0].strip()
    return (text[:18] or "符合标准要求").strip()


def _requirement_clauses(value: str | None) -> list[str]:
    clauses = [item.strip() for item in re.split(r"[；;。，,\n]+", _text(value)) if item.strip()]
    return clauses or ["符合标准要求"]
