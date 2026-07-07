"""Visual understanding providers for PDF Visual Parse V2."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.models.document_knowledge import DocumentPage
from app.services.model_providers.base import (
    KnowledgeBlockDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    VisualBlockResult,
    VisualPageResult,
)

VISUAL_PROMPT_VERSION = "visual-page-understanding-v2-json-1"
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
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProviderResponseError("visual provider returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ProviderResponseError("visual provider JSON root must be an object")
    return data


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
            visual_blocks=[item.to_result() for item in (self.visual_blocks if self.visual_blocks is not None else self.blocks or [])],
            knowledge_blocks=[item.to_result() for item in self.knowledge_blocks],
            metadata=metadata,
        )


class MockVisualUnderstandingProvider:
    provider_name = "mock"
    model_name = "mock-visual-page-understanding"
    prompt_version = VISUAL_PROMPT_VERSION

    async def understand_page(self, page: DocumentPage) -> VisualPageResult:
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
        return any(
            token in lowered
            for token in ("standard", "inspection", "requirement", "smooth", "correct", "must", "should", "no ")
        ) or any(token in line for token in ("检查", "检验", "标准", "要求", "正确", "不得", "无", "不"))


class DoubaoVisualUnderstandingProvider:
    provider_name = "doubao"
    prompt_version = VISUAL_PROMPT_VERSION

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
        return f"{self.base_url}/v1/chat/completions"

    async def understand_page(self, page: DocumentPage) -> VisualPageResult:
        prompt = self._build_text_layer_prompt(page)
        request_payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "Return strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
            "max_tokens": 2048,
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
                return parse_visual_provider_json(content, provider=self.provider_name, model_name=self.model_name, metadata=metadata)
            except Exception as exc:  # noqa: BLE001 - retry boundary
                last_error = exc
        raise ProviderResponseError(f"doubao visual provider failed: {_error_message(last_error)}") from last_error

    def parse_model_output(self, raw_output: str) -> VisualPageResult:
        return parse_visual_provider_json(raw_output, provider=self.provider_name, model_name=self.model_name)

    def _build_text_layer_prompt(self, page: DocumentPage) -> str:
        text_layer = _normalize_text(page.raw_text or page.normalized_text)[:2500]
        return (
            "Extract reviewable visual structure and inspection knowledge drafts from the provided PDF text layer.\n"
            "Output strict JSON only with keys: page_index, visual_blocks, knowledge_blocks.\n"
            "Each visual block bbox must be normalized [x1,y1,x2,y2] within 0..1. Do not generate questions.\n"
            "Keep output concise: at most 12 visual_blocks and at most 8 knowledge_blocks.\n"
            "Only include useful inspection requirements; skip headers, footers, page numbers, and revision tables.\n"
            "Example: {\"page_index\":1,\"visual_blocks\":[{\"block_type\":\"standard_text\","
            "\"bbox\":[0.12,0.18,0.82,0.31],\"title\":\"Inspection requirement\","
            "\"text\":\"Trim inspection requires no scatter opening and flat edge.\",\"confidence\":0.91,"
            "\"relations\":[],\"quality_flags\":[]}],\"knowledge_blocks\":[{\"knowledge_type\":\"inspection_requirement\","
            "\"subject\":\"trim area\",\"condition\":\"finished product inspection\","
            "\"requirement\":\"no scatter opening and flat edge\",\"source_visual_block_indexes\":[0],"
            "\"confidence\":0.88}]}\n"
            f"Page number: {page.page_number}\n"
            f"Text layer:\n{text_layer}"
        )

    def _build_prompt(self, page: DocumentPage) -> str:
        return (
            "Analyze this rendered PDF page and extract visual blocks and inspection knowledge block drafts.\n"
            "Output JSON with keys: page_index, visual_blocks, knowledge_blocks.\n"
            "Each bbox must be normalized [x1,y1,x2,y2] within 0..1. Do not generate questions.\n"
            "Example: {\"page_index\":1,\"visual_blocks\":[{\"block_type\":\"standard_text\",\"bbox\":[0.12,0.18,0.82,0.31],"
            "\"title\":\"检验要求\",\"text\":\"剪口部位成品检视时，应无散口，边位平整。\",\"confidence\":0.91,"
            "\"relations\":[],\"quality_flags\":[]}],\"knowledge_blocks\":[{\"knowledge_type\":\"inspection_requirement\","
            "\"subject\":\"剪口部位\",\"condition\":\"成品检视时\",\"requirement\":\"无散口，边位平整\","
            "\"source_visual_block_indexes\":[0],\"confidence\":0.88}]}\n"
            f"Page number: {page.page_number}\n"
            f"Text layer:\n{_normalize_text(page.raw_text or page.normalized_text)[:4000]}"
        )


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
