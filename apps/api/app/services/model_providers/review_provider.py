"""Question review providers."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.models.document_knowledge import DocumentKnowledgeBlock
from app.services.model_providers.base import (
    GeneratedQuestionDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    QuestionReviewResult,
)

REVIEW_PROMPT_VERSION = "knowledge-block-question-review-json-v1"


class ReviewPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    passed: bool
    score: float
    issues: list[dict[str, Any]] = Field(default_factory=list)
    suggested_action: str = "accept"


class MockQuestionReviewProvider:
    provider_name = "mock"
    model_name = "mock-knowledge-block-review"
    prompt_version = REVIEW_PROMPT_VERSION

    async def review_question(
        self,
        question: GeneratedQuestionDraft,
        blocks: list[DocumentKnowledgeBlock],
    ) -> QuestionReviewResult:
        return QuestionReviewResult(
            passed=True,
            score=question.quality_score or 0.82,
            issues=[],
            suggested_action="accept",
            metadata=ProviderCallMetadata(
                provider=self.provider_name,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                raw_response={"passed": True},
            ),
        )


class DeepSeekQuestionReviewProvider:
    provider_name = "deepseek"
    prompt_version = REVIEW_PROMPT_VERSION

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

    async def review_question(
        self,
        question: GeneratedQuestionDraft,
        blocks: list[DocumentKnowledgeBlock],
    ) -> QuestionReviewResult:
        prompt = self._build_prompt(question, blocks)
        request_payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "You output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.0,
            "max_tokens": 1024,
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
                return parse_review_json(content, provider=self.provider_name, model_name=self.model_name, metadata=metadata)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        raise ProviderResponseError(f"deepseek review provider failed: {last_error}") from last_error

    def parse_model_output(self, raw_output: str) -> QuestionReviewResult:
        return parse_review_json(raw_output, provider=self.provider_name, model_name=self.model_name)

    def _build_prompt(self, question: GeneratedQuestionDraft, blocks: list[DocumentKnowledgeBlock]) -> str:
        return (
            "Review this generated four-option question against its confirmed knowledge blocks.\n"
            "Return JSON only: {\"passed\":true,\"score\":0.87,\"issues\":[],\"suggested_action\":\"accept\"}.\n"
            f"Question:\n{json.dumps(question.__dict__, ensure_ascii=False, default=str)}\n"
            f"Knowledge blocks:\n{json.dumps([{'id': b.id, 'standard': b.standard, 'source_text': b.source_text} for b in blocks], ensure_ascii=False)}"
        )


def parse_review_json(
    raw_output: str,
    *,
    provider: str,
    model_name: str,
    metadata: ProviderCallMetadata | None = None,
) -> QuestionReviewResult:
    try:
        data = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise ProviderResponseError("review provider returned invalid JSON") from exc
    try:
        payload = ReviewPayload.model_validate(data)
    except ValidationError as exc:
        raise ProviderResponseError("review provider JSON schema is invalid") from exc
    meta = metadata or ProviderCallMetadata(
        provider=provider,
        model_name=model_name,
        prompt_version=REVIEW_PROMPT_VERSION,
        raw_response=data,
    )
    return QuestionReviewResult(
        passed=payload.passed,
        score=payload.score,
        issues=payload.issues,
        suggested_action=payload.suggested_action,
        metadata=meta,
    )
