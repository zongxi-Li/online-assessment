"""Visual understanding providers for PDF Visual Parse V2."""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.config import settings
from app.models.document_knowledge import DocumentPage
from app.services.model_providers.base import (
    KnowledgeBlockDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    VisualBlockResult,
    VisualPageResult,
)
from app.services.storage_service import get_object
from app.services.visual_image_utils import PreparedVisualImage, prepare_visual_image_from_bytes

logger = logging.getLogger(__name__)

VISUAL_PROMPT_VERSION = "visual-page-understanding-v2-json-2"
VISUAL_BLOCK_TYPES = {
    "TITLE",
    "PARAGRAPH",
    "TABLE",
    "IMAGE",
    "STANDARD",
    "STANDARD_TEXT",
    "WARNING",
    "FOOTER",
    "HEADER",
    "NOISE",
    "UNKNOWN",
}


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _json_loads(raw: str) -> dict[str, Any]:
    text = _strip_json_fence(raw)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProviderResponseError("visual provider returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ProviderResponseError("visual provider JSON root must be an object")
    return data


def _strip_json_fence(raw: str) -> str:
    text = str(raw or "").strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    return fenced.group(1).strip() if fenced else text


def _normalize_text(text: str | None) -> str:
    return "\n".join(line.strip() for line in str(text or "").splitlines() if line.strip())


def _error_message(exc: Exception | None) -> str:
    if exc is None:
        return "unknown error"
    if isinstance(exc, httpx.HTTPStatusError):
        response_text = exc.response.text[:500] if exc.response is not None else ""
        return f"{type(exc).__name__}: HTTP {exc.response.status_code} {response_text}"
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def _normalized_bbox_from_page(index: int) -> list[float]:
    top = min(0.12 + index * 0.08, 0.86)
    return [0.1, top, 0.9, min(top + 0.05, 0.96)]


def _is_transient_network_error(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {408, 409, 425, 429, 500, 502, 503, 504}
    return isinstance(exc, httpx.TimeoutException | httpx.TransportError)


def _is_timeout_error(exc: Exception | None) -> bool:
    return isinstance(exc, httpx.TimeoutException) or "timeout" in type(exc).__name__.lower() if exc else False


def _provider_error_metadata(exc: Exception | None) -> dict[str, Any]:
    """Keep actionable provider diagnostics without retaining request credentials."""
    metadata: dict[str, Any] = {}
    if isinstance(exc, httpx.TimeoutException):
        metadata["error_kind"] = "REQUEST_TIMEOUT"
        return metadata
    if not isinstance(exc, httpx.HTTPStatusError) or exc.response is None:
        return metadata

    response = exc.response
    metadata["http_status_code"] = response.status_code
    metadata["request_id"] = response.headers.get("x-request-id") or response.headers.get("x-tt-logid")
    body: Any = None
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = response.text[:500]
    if isinstance(body, dict):
        error = body.get("error") if isinstance(body.get("error"), dict) else body
        metadata["provider_error_code"] = error.get("code") or error.get("Code")
        metadata["provider_error_message"] = str(
            error.get("message") or error.get("Message") or error.get("error_message") or ""
        )[:500]
    else:
        metadata["provider_error_message"] = str(body or "")[:500]
    if response.status_code == 429:
        metadata["error_kind"] = "RATE_LIMIT"
    elif 400 <= response.status_code < 500:
        metadata["error_kind"] = "PERMANENT_CLIENT_ERROR"
    return metadata


class VisualBlockPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    block_type: str | None = None
    type: str | None = None
    bbox: list[float]
    title: str | None = None
    text: str | None = None
    summary: str | None = None
    confidence: float | None = None
    relations: list[Any] = Field(default_factory=list)
    quality_flags: list[str] = Field(default_factory=list)

    @field_validator("bbox")
    @classmethod
    def validate_bbox(cls, value: list[float]) -> list[float]:
        if len(value) != 4:
            raise ValueError("bbox must contain four numbers")
        normalized = [float(item) for item in value]
        x1, y1, x2, y2 = normalized
        if not all(0 <= item <= 1 for item in normalized) or x2 <= x1 or y2 <= y1:
            raise ValueError("bbox must be normalized [x1,y1,x2,y2] within 0..1")
        return normalized

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if value < 0 or value > 1:
            raise ValueError("confidence must be between 0 and 1")
        return value

    @model_validator(mode="after")
    def validate_text(self) -> "VisualBlockPayload":
        if not _normalize_text(self.text or self.summary or self.title):
            raise ValueError("visual block text/title/summary must not be empty")
        return self

    def to_result(self) -> VisualBlockResult:
        raw_type = (self.block_type or self.type or "UNKNOWN").upper()
        block_type = raw_type if raw_type in VISUAL_BLOCK_TYPES else "UNKNOWN"
        if block_type == "STANDARD_TEXT":
            block_type = "STANDARD"
        return VisualBlockResult(
            block_type=block_type,
            bbox=self.bbox,
            text=_normalize_text(self.text or self.title or self.summary),
            title=self.title,
            summary=self.summary,
            confidence=self.confidence,
            relations=self.relations,
            quality_flags=self.quality_flags,
        )


class KnowledgeBlockPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    knowledge_type: str = "inspection_requirement"
    subject: str = ""
    condition: str = ""
    requirement: str
    source_visual_block_indexes: list[int] = Field(default_factory=list)
    confidence: float | None = None
    quality_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_requirement(self) -> "KnowledgeBlockPayload":
        if not _normalize_text(self.requirement):
            raise ValueError("knowledge block requirement must not be empty")
        if not self.source_visual_block_indexes:
            raise ValueError("knowledge block must reference source visual blocks")
        return self

    def to_result(self) -> KnowledgeBlockDraft:
        return KnowledgeBlockDraft(
            knowledge_type=self.knowledge_type,
            subject=_normalize_text(self.subject),
            condition=_normalize_text(self.condition),
            requirement=_normalize_text(self.requirement),
            source_visual_block_indexes=[int(item) for item in self.source_visual_block_indexes],
            confidence=self.confidence,
            quality_flags=self.quality_flags,
        )


class VisualPagePayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    page_index: int | None = None
    page_number: int | None = None
    visual_blocks: list[VisualBlockPayload] | None = None
    blocks: list[VisualBlockPayload] | None = None
    knowledge_blocks: list[KnowledgeBlockPayload] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_blocks(self) -> "VisualPagePayload":
        blocks = self.visual_blocks if self.visual_blocks is not None else self.blocks
        if not blocks:
            raise ValueError("visual_blocks must not be empty")
        return self

    def to_result(self, metadata: ProviderCallMetadata | None = None) -> VisualPageResult:
        return VisualPageResult(
            page_index=int(self.page_index or self.page_number or 1),
            visual_blocks=[
                item.to_result()
                for item in (self.visual_blocks if self.visual_blocks is not None else self.blocks or [])
            ],
            knowledge_blocks=[item.to_result() for item in self.knowledge_blocks],
            metadata=metadata,
        )


class MockVisualUnderstandingProvider:
    provider_name = "mock"
    model_name = "mock-visual-page-understanding"
    prompt_version = VISUAL_PROMPT_VERSION

    async def understand_page(
        self,
        page: DocumentPage,
        *,
        attempt: int = 1,
        max_attempts: int = 1,
    ) -> VisualPageResult:
        del attempt, max_attempts
        text = _normalize_text(page.raw_text or page.normalized_text)
        lines = [line for line in text.splitlines() if line.strip()]
        visual_blocks: list[VisualBlockResult] = []
        knowledge_blocks: list[KnowledgeBlockDraft] = []
        if lines:
            visual_blocks.append(
                VisualBlockResult(
                    block_type="TITLE",
                    bbox=[0.08, 0.05, 0.92, 0.1],
                    text=lines[0][:300],
                    confidence=0.88,
                )
            )
            for index, line in enumerate(lines[1:] or lines[:1], start=1):
                block_type = "STANDARD" if self._looks_like_standard(line) else "PARAGRAPH"
                visual_blocks.append(
                    VisualBlockResult(
                        block_type=block_type,
                        bbox=_normalized_bbox_from_page(index),
                        text=line[:1000],
                        confidence=0.84 if block_type == "STANDARD" else 0.72,
                    )
                )
                if block_type == "STANDARD":
                    knowledge_blocks.append(
                        KnowledgeBlockDraft(
                            knowledge_type="inspection_requirement",
                            subject=lines[0][:80],
                            condition="",
                            requirement=line[:1000],
                            source_visual_block_indexes=[index],
                            confidence=0.82,
                        )
                    )
        else:
            visual_blocks.append(
                VisualBlockResult(
                    block_type="IMAGE",
                    bbox=[0.0, 0.0, 1.0, 1.0],
                    text=f"Rendered page {page.page_number}; no usable text layer detected.",
                    summary=f"Rendered page {page.page_number}; no usable text layer detected.",
                    confidence=0.55,
                    quality_flags=["low_text"],
                )
            )
        metadata = ProviderCallMetadata(
            provider=self.provider_name,
            model_name=self.model_name,
            prompt_version=self.prompt_version,
            raw_response={"page_index": page.page_number, "visual_blocks": len(visual_blocks)},
        )
        return VisualPageResult(
            page_index=page.page_number,
            visual_blocks=visual_blocks,
            knowledge_blocks=knowledge_blocks,
            metadata=metadata,
        )

    def parse_model_output(self, raw_output: str) -> VisualPageResult:
        return parse_visual_provider_json(raw_output, provider=self.provider_name, model_name=self.model_name)

    def _looks_like_standard(self, line: str) -> bool:
        lowered = line.lower()
        if re.search(r"\d+(?:\.\d+)?\s*(times?|mm|cm|m|%|pcs)", lowered):
            return True
        english_tokens = ("standard", "inspection", "requirement", "smooth", "correct", "must", "should", "no ")
        chinese_tokens = ("检查", "检验", "标准", "要求", "正确", "不得", "无", "不")
        return any(token in lowered for token in english_tokens) or any(token in line for token in chinese_tokens)


class MiniMaxVisualUnderstandingProvider:
    provider_name = "minimax"
    prompt_version = VISUAL_PROMPT_VERSION

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 60,
        connect_timeout_seconds: int | None = None,
        write_timeout_seconds: int | None = None,
        read_timeout_seconds: int | None = None,
        pool_timeout_seconds: int | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: int | float | None = None,
        image_max_side: int | None = None,
        image_quality: int | None = None,
        image_format: str | None = None,
        max_output_tokens: int | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds or settings.VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS
        self.write_timeout_seconds = write_timeout_seconds or settings.VISUAL_MODEL_WRITE_TIMEOUT_SECONDS
        self.read_timeout_seconds = read_timeout_seconds or settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS
        self.pool_timeout_seconds = pool_timeout_seconds or settings.VISUAL_MODEL_POOL_TIMEOUT_SECONDS
        self.max_retries = max_retries
        self.retry_backoff_seconds = float(
            retry_backoff_seconds
            if retry_backoff_seconds is not None
            else settings.VISUAL_MODEL_RETRY_BACKOFF_SECONDS
        )
        self.image_max_side = image_max_side or settings.PDF_VISUAL_IMAGE_MAX_SIDE
        self.image_quality = image_quality or settings.PDF_VISUAL_IMAGE_QUALITY
        self.image_format = image_format or settings.PDF_VISUAL_IMAGE_FORMAT
        self.max_output_tokens = max_output_tokens or settings.VISUAL_MODEL_MAX_OUTPUT_TOKENS

    @property
    def chat_completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    @property
    def timeout(self) -> httpx.Timeout:
        return self.timeout_for_attempt(1)

    def timeout_for_attempt(self, attempt: int) -> httpx.Timeout:
        read_timeout = self.read_timeout_seconds if attempt <= 1 else min(self.read_timeout_seconds, 75)
        return httpx.Timeout(
            timeout=self.timeout_seconds,
            connect=self.connect_timeout_seconds,
            write=self.write_timeout_seconds,
            read=read_timeout,
            pool=self.pool_timeout_seconds,
        )

    async def understand_page(
        self,
        page: DocumentPage,
        *,
        attempt: int = 1,
        max_attempts: int = 1,
    ) -> VisualPageResult:
        if not page.rendered_image_key:
            raise ProviderResponseError("rendered image is required for MiniMax visual provider")
        attempt = max(1, min(int(attempt), max(1, int(max_attempts))))
        original_image = await get_object(page.rendered_image_key)
        attempts: list[dict[str, Any]] = []
        started_at = time.perf_counter()
        last_error: Exception | None = None
        # Production retry ownership is the parse service. Keep this provider
        # call single-shot so the persisted outer attempt is the only source of truth.
        total_attempts = 1

        for _ in range(total_attempts):
            prompt = self._build_prompt(page, attempt=attempt)
            prepared = self.prepare_image_for_attempt(original_image, attempt=attempt)
            request_payload = self._build_request_payload(prompt, prepared, attempt=attempt)
            logger.info(
                "minimax visual request attempt=%s/%s page=%s image=%sx%s bytes=%s quality=%s max_completion_tokens=%s read_timeout=%s",
                attempt,
                max_attempts,
                page.page_number,
                prepared.width,
                prepared.height,
                prepared.image_bytes,
                prepared.quality,
                request_payload["max_completion_tokens"],
                self.timeout_for_attempt(attempt).read,
            )
            attempt_started_at = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self.timeout_for_attempt(attempt)) as client:
                    response = await client.post(
                        self.chat_completions_url,
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=request_payload,
                    )
                    response.raise_for_status()
                    raw_response = response.json()
                latency_ms = int((time.perf_counter() - attempt_started_at) * 1000)
                attempt_meta = self._attempt_metadata(page, attempt, prepared, latency_ms=latency_ms)
                attempt_meta["status"] = "SUCCEEDED"
                attempts.append(attempt_meta)
                logger.info("minimax visual request succeeded", extra=attempt_meta)
                content = raw_response["choices"][0]["message"]["content"]
                metadata = ProviderCallMetadata(
                    provider=self.provider_name,
                    model_name=raw_response.get("model", self.model_name),
                    prompt_version=self.prompt_version,
                    latency_ms=int((time.perf_counter() - started_at) * 1000),
                    token_usage=raw_response.get("usage", {}),
                    raw_request=self._redacted_request_metadata(request_payload, prepared),
                    raw_response=self._redacted_response_metadata(raw_response),
                )
                metadata.raw_request["attempts"] = attempts
                metadata.raw_request["retry_count"] = max(0, len(attempts) - 1)
                metadata.raw_request["provider_timeout_count"] = sum(1 for item in attempts if item.get("is_timeout"))
                return parse_visual_provider_json(
                    content,
                    provider=self.provider_name,
                    model_name=self.model_name,
                    metadata=metadata,
                )
            except Exception as exc:  # noqa: BLE001 - provider retry boundary
                latency_ms = int((time.perf_counter() - attempt_started_at) * 1000)
                last_error = exc
                attempt_meta = self._attempt_metadata(page, attempt, prepared, latency_ms=latency_ms)
                attempt_meta["status"] = "FAILED"
                attempt_meta["error_type"] = type(exc).__name__
                attempt_meta["error_message"] = str(exc)[:1000]
                attempt_meta["is_timeout"] = _is_timeout_error(exc)
                attempts.append(attempt_meta)
                logger.warning("minimax visual request failed", extra=attempt_meta)
                break

        failure_metadata = {
            "provider": self.provider_name,
            "model_name": self.model_name,
            "prompt_version": self.prompt_version,
            "attempts": attempts,
            "retry_count": max(0, len(attempts) - 1),
            "provider_timeout_count": sum(1 for item in attempts if item.get("is_timeout")),
            "timeout_read_seconds": self.timeout_for_attempt(attempt).read,
            **_provider_error_metadata(last_error),
        }
        raise ProviderResponseError(
            f"MiniMax visual provider failed: {_error_message(last_error)}",
            metadata=failure_metadata,
        ) from last_error

    def parse_model_output(self, raw_output: str) -> VisualPageResult:
        return parse_visual_provider_json(raw_output, provider=self.provider_name, model_name=self.model_name)

    def prepare_image_for_attempt(self, image_bytes: bytes, *, attempt: int) -> PreparedVisualImage:
        step = max(0, attempt - 1)
        max_side = max(900, int(self.image_max_side) - step * 300)
        quality = max(60, int(self.image_quality) - step * 5)
        return prepare_visual_image_from_bytes(
            image_bytes,
            max_side=max_side,
            quality=quality,
            image_format=self.image_format,
        )

    def _build_request_payload(self, prompt: str, image: PreparedVisualImage, *, attempt: int = 1) -> dict[str, Any]:
        data_url = f"data:{image.content_type};base64,{base64.b64encode(image.content).decode('ascii')}"
        max_tokens = self._max_tokens_for_attempt(attempt)
        return {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "Return strict JSON only. Do not generate questions."},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
            "temperature": 0.1,
            "max_completion_tokens": max_tokens,
            "thinking": {"type": "disabled"},
        }

    def _build_prompt(self, page: DocumentPage, *, attempt: int = 1) -> str:
        visual_limit = 8 if attempt <= 1 else 5
        knowledge_limit = 5 if attempt <= 1 else 3
        text_limit = max(100, 180 - (attempt - 1) * 40)
        text_layer = _normalize_text(page.raw_text or page.normalized_text)[:900]
        return (
            "Analyze this rendered PDF page image and extract only reviewable visual semantic blocks.\n"
            "Output strict JSON only with keys: page_index, visual_blocks, knowledge_blocks.\n"
            "Do not generate questions. Do not invent content that is not visible on the page.\n"
            "Each visual block bbox must be normalized [x1,y1,x2,y2] within 0..1.\n"
            f"Keep output small: at most {visual_limit} visual_blocks and at most {knowledge_limit} knowledge_blocks.\n"
            f"Each visual block text must be no more than {text_limit} Chinese characters.\n"
            "Do not exhaustively OCR the page. Use the text-layer hint as the primary text source when it matches the image.\n"
            "Skip product photos unless they contain inspection labels. Skip headers, footers, page numbers, catalog text, revision tables, and decorative noise.\n"
            "For dense pages, merge nearby inspection requirements by region instead of listing every numbered clause.\n"
            "For inspection requirements, create concise knowledge_blocks and reference visual block indexes.\n"
            "Required JSON example: "
            '{"page_index":1,"visual_blocks":[{"block_type":"standard_text","bbox":[0.12,0.18,0.82,0.31],'
            '"title":"Inspection requirement","text":"Trim inspection requires no scatter opening and flat edge.",'
            '"confidence":0.91,"relations":[],"quality_flags":[]}],"knowledge_blocks":[{"knowledge_type":'
            '"inspection_requirement","subject":"trim area","condition":"finished product inspection",'
            '"requirement":"no scatter opening and flat edge","source_visual_block_indexes":[0],"confidence":0.88}]}\n'
            f"Page number: {page.page_number}\n"
            f"Optional OCR/text-layer hint, use only when it matches the image:\n{text_layer}"
        )

    def _max_tokens_for_attempt(self, attempt: int) -> int:
        if attempt <= 1:
            return min(self.max_output_tokens, 1536)
        return min(self.max_output_tokens, 1024)

    def _attempt_metadata(
        self,
        page: DocumentPage,
        attempt: int,
        image: PreparedVisualImage,
        *,
        latency_ms: int,
    ) -> dict[str, Any]:
        return {
            "document_id": page.document_id,
            "page_number": page.page_number,
            "attempt": attempt,
            "image_width": image.width,
            "image_height": image.height,
            "image_bytes": image.image_bytes,
            "image_format": image.format,
            "image_quality": image.quality,
            "image_max_side": image.max_side,
            "timeout_read_seconds": self.timeout_for_attempt(attempt).read,
            "max_tokens": self._max_tokens_for_attempt(attempt),
            "latency_ms": latency_ms,
            "provider": self.provider_name,
            "model_name": self.model_name,
            "error_type": None,
            "error_message": None,
            "is_timeout": False,
        }

    def _redacted_request_metadata(self, request_payload: dict[str, Any], image: PreparedVisualImage) -> dict[str, Any]:
        return {
            "model": request_payload.get("model"),
            "temperature": request_payload.get("temperature"),
            "max_completion_tokens": request_payload.get("max_completion_tokens"),
            "thinking": request_payload.get("thinking"),
            "image": {
                "width": image.width,
                "height": image.height,
                "image_bytes": image.image_bytes,
                "format": image.format,
                "quality": image.quality,
                "max_side": image.max_side,
            },
            "messages": [
                {"role": "system", "content": "Return strict JSON only. Do not generate questions."},
                {"role": "user", "content": [{"type": "text"}, {"type": "image_url", "image_url": {"url": "<redacted>"}}]},
            ],
        }

    def _redacted_response_metadata(self, raw_response: dict[str, Any]) -> dict[str, Any]:
        choices = raw_response.get("choices") or []
        return {
            "id": raw_response.get("id"),
            "model": raw_response.get("model"),
            "usage": raw_response.get("usage", {}),
            "choice_count": len(choices) if isinstance(choices, list) else 0,
        }


def parse_visual_provider_json(
    raw_output: str,
    *,
    provider: str,
    model_name: str,
    metadata: ProviderCallMetadata | None = None,
) -> VisualPageResult:
    data = _json_loads(raw_output)
    try:
        payload = VisualPagePayload.model_validate(data)
    except ValidationError as exc:
        raise ProviderResponseError("visual provider JSON schema is invalid") from exc
    meta = metadata or ProviderCallMetadata(
        provider=provider,
        model_name=model_name,
        prompt_version=VISUAL_PROMPT_VERSION,
        raw_response=data,
    )
    result = payload.to_result(meta)
    visual_count = len(result.visual_blocks)
    for block in result.knowledge_blocks:
        invalid_indexes = [idx for idx in block.source_visual_block_indexes if idx < 0 or idx >= visual_count]
        if invalid_indexes:
            raise ProviderResponseError("knowledge block references out-of-range visual block indexes")
    return result


def visual_result_to_raw_json(result: VisualPageResult) -> str:
    return _json_dumps(
        {
            "page_index": result.page_index,
            "visual_blocks": [
                {
                    "block_type": block.block_type,
                    "bbox": block.bbox,
                    "title": block.title,
                    "text": block.text,
                    "summary": block.summary,
                    "confidence": block.confidence,
                    "relations": block.relations,
                    "quality_flags": block.quality_flags,
                }
                for block in result.visual_blocks
            ],
            "knowledge_blocks": [
                {
                    "knowledge_type": block.knowledge_type,
                    "subject": block.subject,
                    "condition": block.condition,
                    "requirement": block.requirement,
                    "source_visual_block_indexes": block.source_visual_block_indexes,
                    "confidence": block.confidence,
                    "quality_flags": block.quality_flags,
                }
                for block in result.knowledge_blocks
            ],
            "metadata": result.metadata.model_dump() if result.metadata else {},
        }
    )
