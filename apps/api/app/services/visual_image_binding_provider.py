"""Provider for binding annotated image labels to knowledge block labels."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.config import settings
from app.services.annotated_page_image_service import AnnotatedPageImage
from app.services.image_binding_candidate_service import ImageBindingCandidate
from app.services.model_providers.base import ProviderResponseError

PROMPT_VERSION = "image-knowledge-binding-annotated-page-v1"
ALLOWED_RELATION_TYPES = {"INSPECTION_OBJECT_IMAGE", "VISUAL_STANDARD_REFERENCE", "CONTEXT_IMAGE"}


@dataclass(slots=True)
class ImageKnowledgeBindingDraft:
    knowledge_block_label: str
    image_label: str
    relation_type: str
    confidence: float
    reason: str = ""


@dataclass(slots=True)
class ImageKnowledgeBindingProviderResult:
    bindings: list[ImageKnowledgeBindingDraft]
    metadata: dict[str, Any] = field(default_factory=dict)


class BindingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_block_label: str
    image_label: str
    relation_type: str = "INSPECTION_OBJECT_IMAGE"
    confidence: float
    reason: str = ""

    @field_validator("knowledge_block_label")
    @classmethod
    def validate_kb_label(cls, value: str) -> str:
        if not value.startswith("KB_"):
            raise ValueError("knowledge_block_label must be KB_x")
        return value

    @field_validator("image_label")
    @classmethod
    def validate_image_label(cls, value: str) -> str:
        if not value.startswith("IMG_"):
            raise ValueError("image_label must be IMG_x")
        return value

    @field_validator("relation_type")
    @classmethod
    def validate_relation_type(cls, value: str) -> str:
        normalized = str(value or "").upper()
        if normalized not in ALLOWED_RELATION_TYPES:
            raise ValueError("relation_type is not allowed")
        return normalized

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float) -> float:
        if value < 0 or value > 1:
            raise ValueError("confidence must be between 0 and 1")
        return value

    def to_draft(self) -> ImageKnowledgeBindingDraft:
        return ImageKnowledgeBindingDraft(
            knowledge_block_label=self.knowledge_block_label,
            image_label=self.image_label,
            relation_type=self.relation_type,
            confidence=float(self.confidence),
            reason=self.reason,
        )


class BindingResponsePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bindings: list[BindingPayload] = Field(default_factory=list)

    def to_result(self, metadata: dict[str, Any] | None = None) -> ImageKnowledgeBindingProviderResult:
        return ImageKnowledgeBindingProviderResult(
            bindings=[item.to_draft() for item in self.bindings],
            metadata=metadata or {},
        )


class VisualImageBindingProvider:
    """Use annotated page images for label-only image/knowledge binding."""

    provider_name = "mock"
    model_name = "mock-image-knowledge-binding"
    prompt_version = PROMPT_VERSION

    async def bind_page(
        self,
        *,
        annotated_image: AnnotatedPageImage,
        page_number: int,
        candidate_pairs: list[ImageBindingCandidate],
    ) -> ImageKnowledgeBindingProviderResult:
        if self._use_doubao():
            return await self._bind_with_doubao(
                annotated_image=annotated_image,
                page_number=page_number,
                candidate_pairs=candidate_pairs,
            )
        return self._mock_bind(
            annotated_image=annotated_image,
            page_number=page_number,
            candidate_pairs=candidate_pairs,
        )

    def parse_model_output(self, raw_output: str, metadata: dict[str, Any] | None = None) -> ImageKnowledgeBindingProviderResult:
        try:
            payload = BindingResponsePayload.model_validate(json.loads(raw_output))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise ProviderResponseError("image binding provider returned invalid JSON") from exc
        return payload.to_result(metadata)

    def _use_doubao(self) -> bool:
        return (
            settings.APP_ENV != "test"
            and str(settings.VISUAL_MODEL_PROVIDER or "").lower() == "doubao"
            and bool(settings.VISUAL_MODEL_BASE_URL)
            and bool(settings.VISUAL_MODEL_API_KEY)
        )

    def _mock_bind(
        self,
        *,
        annotated_image: AnnotatedPageImage,
        page_number: int,
        candidate_pairs: list[ImageBindingCandidate],
    ) -> ImageKnowledgeBindingProviderResult:
        image_label_by_occurrence = {
            item["image_occurrence_id"]: label for label, item in annotated_image.image_label_map.items()
        }
        kb_label_by_block = {
            item["knowledge_block_id"]: label for label, item in annotated_image.knowledge_block_label_map.items()
        }
        bindings: list[ImageKnowledgeBindingDraft] = []
        best_by_block: dict[str, ImageBindingCandidate] = {}
        for candidate in candidate_pairs:
            current = best_by_block.get(candidate.knowledge_block_id)
            if current is None or candidate.bbox_score > current.bbox_score:
                best_by_block[candidate.knowledge_block_id] = candidate
        for candidate in best_by_block.values():
            image_label = image_label_by_occurrence.get(candidate.image_occurrence_id)
            kb_label = kb_label_by_block.get(candidate.knowledge_block_id)
            if not image_label or not kb_label:
                continue
            confidence = min(0.95, max(settings.IMAGE_BINDING_MIN_CONFIDENCE, candidate.bbox_score))
            bindings.append(
                ImageKnowledgeBindingDraft(
                    knowledge_block_label=kb_label,
                    image_label=image_label,
                    relation_type="INSPECTION_OBJECT_IMAGE",
                    confidence=confidence,
                    reason=f"mock binding from candidate geometry: {candidate.reason}",
                )
            )
        return ImageKnowledgeBindingProviderResult(
            bindings=bindings,
            metadata={
                "provider": self.provider_name,
                "model_name": self.model_name,
                "prompt_version": self.prompt_version,
                "page_number": page_number,
                "candidate_pair_count": len(candidate_pairs),
            },
        )

    async def _bind_with_doubao(
        self,
        *,
        annotated_image: AnnotatedPageImage,
        page_number: int,
        candidate_pairs: list[ImageBindingCandidate],
    ) -> ImageKnowledgeBindingProviderResult:
        provider_name = "doubao"
        model_name = settings.VISUAL_MODEL_NAME
        prompt = self._build_prompt(
            page_number=page_number,
            annotated_image=annotated_image,
            candidate_pairs=candidate_pairs,
        )
        data_url = f"data:{annotated_image.content_type};base64,{base64.b64encode(annotated_image.content).decode('ascii')}"
        payload = {
            "model": model_name,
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
            "temperature": 0.0,
            "max_tokens": settings.IMAGE_BINDING_MODEL_MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
        }
        started = time.perf_counter()
        url = settings.VISUAL_MODEL_BASE_URL.rstrip("/")
        if not url.endswith("/chat/completions"):
            url = f"{url}/chat/completions"
        timeout = httpx.Timeout(settings.IMAGE_BINDING_MODEL_TIMEOUT_SECONDS)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.VISUAL_MODEL_API_KEY}"},
                json=payload,
            )
            response.raise_for_status()
            raw_response = response.json()
        content = raw_response["choices"][0]["message"]["content"]
        metadata = {
            "provider": provider_name,
            "model_name": raw_response.get("model", model_name),
            "prompt_version": self.prompt_version,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "token_usage": raw_response.get("usage", {}),
            "raw_request": {
                "model": model_name,
                "page_number": page_number,
                "image_width": annotated_image.width,
                "image_height": annotated_image.height,
                "image_bytes": len(annotated_image.content),
                "candidate_pair_count": len(candidate_pairs),
            },
            "raw_response": {
                "id": raw_response.get("id"),
                "model": raw_response.get("model"),
                "choice_count": len(raw_response.get("choices") or []),
            },
        }
        return self.parse_model_output(content, metadata)

    def _build_prompt(
        self,
        *,
        page_number: int,
        annotated_image: AnnotatedPageImage,
        candidate_pairs: list[ImageBindingCandidate],
    ) -> str:
        return (
            "You are binding inspection knowledge blocks to PDF embedded image regions on an annotated page image.\n"
            "The image contains red IMG_x boxes and blue KB_x boxes. Only use labels listed below.\n"
            "Do not invent labels or database IDs. If no clear relation exists, return no binding.\n"
            "Prioritize inspection object photos that visually support the corresponding inspection standard.\n"
            "Do not bind only by distance; consider nearby headings, visible content, and knowledge text.\n"
            "Return strict JSON only: {\"bindings\":[{\"knowledge_block_label\":\"KB_1\",\"image_label\":\"IMG_1\","
            "\"relation_type\":\"INSPECTION_OBJECT_IMAGE\",\"confidence\":0.86,\"reason\":\"...\"}]}.\n"
            f"Page number: {page_number}\n"
            f"Image labels: {json.dumps(annotated_image.image_label_map, ensure_ascii=False)}\n"
            f"Knowledge block labels: {json.dumps(annotated_image.knowledge_block_label_map, ensure_ascii=False)}\n"
            f"Allowed candidate pairs: {json.dumps([item.to_dict() for item in candidate_pairs], ensure_ascii=False)}"
        )
