"""Question generation providers for confirmed knowledge blocks."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.models.document_knowledge import DocumentKnowledgeBlock
from app.services.model_providers.base import (
    GeneratedQuestionDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    QuestionGenerationResult,
)

QUESTION_PROMPT_VERSION = "knowledge-block-question-json-v2"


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


class QuestionOptionPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    key: str
    text: str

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
    model_config = ConfigDict(extra="allow")

    question_text: str
    question_type: str = "single_choice"
    option_count: int = 4
    options: list[QuestionOptionPayload]
    correct_option_key: str
    explanation: str = ""
    source_knowledge_block_ids: list[str]
    quality_score: float | None = None
    risk_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_question(self) -> "GeneratedQuestionPayload":
        if not _text(self.question_text):
            raise ValueError("question_text must not be empty")
        if self.option_count != 4:
            raise ValueError("option_count must be 4")
        if [option.key for option in self.options] != ["A", "B", "C", "D"]:
            raise ValueError("options must contain A/B/C/D in order")
        if str(self.correct_option_key or "").upper() not in {"A", "B", "C", "D"}:
            raise ValueError("correct_option_key must be A/B/C/D")
        if not self.source_knowledge_block_ids:
            raise ValueError("source_knowledge_block_ids must not be empty")
        return self

    def to_result(self) -> GeneratedQuestionDraft:
        return GeneratedQuestionDraft(
            question_text=_text(self.question_text),
            question_type=self.question_type,
            option_count=self.option_count,
            options=[option.model_dump() for option in self.options],
            correct_option_key=str(self.correct_option_key).upper(),
            explanation=_text(self.explanation),
            source_knowledge_block_ids=[str(item) for item in self.source_knowledge_block_ids],
            quality_score=self.quality_score,
            risk_flags=[str(item) for item in self.risk_flags],
        )


class QuestionGenerationPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    questions: list[GeneratedQuestionPayload]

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
        option_count: int,
        max_candidates: int,
    ) -> QuestionGenerationResult:
        if option_count != 4:
            raise ProviderResponseError("mock question provider only supports option_count=4")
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
            questions.append(
                GeneratedQuestionDraft(
                    question_text=(
                        f"{_compact(block.inspection_object, '该检验对象')}在执行"
                        f"{_compact(block.inspection_action, '检验')}时，第 {index + 1} 项要求中下列哪项正确？"
                    ),
                    question_type="single_choice",
                    option_count=4,
                    options=options,
                    correct_option_key="A",
                    explanation=f"依据检验标准：{block.standard or block.source_text}",
                    source_knowledge_block_ids=[block.id],
                    quality_score=0.82,
                    risk_flags=[],
                )
            )
        return QuestionGenerationResult(
            questions=questions,
            metadata=ProviderCallMetadata(
                provider=self.provider_name,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                raw_response={"questions": len(questions)},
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
        option_count: int,
        max_candidates: int,
    ) -> QuestionGenerationResult:
        if option_count != 4:
            raise ProviderResponseError("deepseek question provider only supports option_count=4")
        prompt = self._build_prompt(blocks[:max_candidates], option_count=option_count, expected_count=max_candidates)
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
                return parse_question_generation_json(content, provider=self.provider_name, model_name=self.model_name, metadata=metadata)
            except Exception as exc:  # noqa: BLE001 - retry boundary
                last_error = exc
        raise ProviderResponseError(f"deepseek question provider failed: {last_error}") from last_error

    def parse_model_output(self, raw_output: str) -> QuestionGenerationResult:
        return parse_question_generation_json(raw_output, provider=self.provider_name, model_name=self.model_name)

    def _build_prompt(self, blocks: list[DocumentKnowledgeBlock], *, option_count: int, expected_count: int) -> str:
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
        return (
            "Generate four-option single-choice candidate questions from CONFIRMED knowledge blocks only.\n"
            "Do not read or infer from the original PDF. Use only the provided knowledge block JSON.\n"
            "Write every question as a standalone exam question. Never mention knowledge blocks, source materials, "
            "provided information, or phrases such as '根据知识块' in question_text.\n"
            f"Return exactly {expected_count} questions. Every question must use exactly one of the provided knowledge block IDs.\n"
            f"Required question count per knowledge block ID: {json.dumps(target_counts, ensure_ascii=False)}. Satisfy every count exactly.\n"
            "When one knowledge block needs multiple questions, test different independent requirements and do not repeat the same stem or answer.\n"
            f"option_count must be {option_count}. Output JSON only using this schema:\n"
            "{\"questions\":[{\"question_text\":\"A28产品剪口部位成品检视时，下列哪项符合检验要求？\","
            "\"question_type\":\"single_choice\",\"option_count\":4,"
            "\"options\":[{\"key\":\"A\",\"text\":\"剪口无散口，边位平整\"},{\"key\":\"B\",\"text\":\"剪口边位保持线迹完整\"},"
            "{\"key\":\"C\",\"text\":\"剪口表面保持洁净\"},{\"key\":\"D\",\"text\":\"剪口位置保持正确\"}],"
            "\"correct_option_key\":\"A\",\"explanation\":\"依据检验标准，剪口部位成品检视时应无散口，边位平整。\","
            "\"source_knowledge_block_ids\":[\"kb_001\"],\"quality_score\":0.86,\"risk_flags\":[]}]}\n"
            "Avoid weak reverse distractors such as allowing loose thread, broken thread, scatter opening, or ignoring checks.\n"
            f"Knowledge blocks:\n{json.dumps(items, ensure_ascii=False)}"
        )


def parse_question_generation_json(
    raw_output: str,
    *,
    provider: str,
    model_name: str,
    metadata: ProviderCallMetadata | None = None,
) -> QuestionGenerationResult:
    data = _json_loads(raw_output)
    try:
        payload = QuestionGenerationPayload.model_validate(data)
    except ValidationError as exc:
        raise ProviderResponseError("question provider JSON schema is invalid") from exc
    meta = metadata or ProviderCallMetadata(
        provider=provider,
        model_name=model_name,
        prompt_version=QUESTION_PROMPT_VERSION,
        raw_response=data,
    )
    return QuestionGenerationResult(questions=[item.to_result() for item in payload.questions], metadata=meta)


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
