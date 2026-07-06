"""Visual page understanding for PDF visual parsing V2."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.models.document_knowledge import DocumentPage, DocumentVisualBlock

VISUAL_BLOCK_TYPES = {"TITLE", "PARAGRAPH", "TABLE", "IMAGE", "STANDARD", "WARNING", "FOOTER", "HEADER", "NOISE", "UNKNOWN"}


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _normalize_text(text: str | None) -> str:
    return "\n".join(line.strip() for line in str(text or "").splitlines() if line.strip())


class VisualBlockPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str
    text: str | None = None
    summary: str | None = None
    bbox: list[float] | None = None
    confidence: float | None = None
    related_block_ids: list[str] = Field(default_factory=list)
    visual_tags: list[str] = Field(default_factory=list)

    @field_validator("type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        normalized = str(value or "UNKNOWN").upper()
        return normalized if normalized in VISUAL_BLOCK_TYPES else "UNKNOWN"

    @field_validator("bbox")
    @classmethod
    def validate_bbox(cls, value: list[float] | None) -> list[float] | None:
        if value is None:
            return value
        if len(value) != 4:
            raise ValueError("bbox must contain four numbers")
        return [float(item) for item in value]

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if value < 0 or value > 1:
            raise ValueError("confidence must be between 0 and 1")
        return value


class VisualUnderstandingPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    page_number: int
    blocks: list[VisualBlockPayload]


class VisualPageUnderstandingService:
    """Convert one rendered page into persisted visual blocks; never writes questions."""

    def parse_model_output(self, raw_output: str) -> VisualUnderstandingPayload:
        try:
            data = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            raise ValueError("visual model output is not valid JSON") from exc
        try:
            return VisualUnderstandingPayload.model_validate(data)
        except ValidationError as exc:
            raise ValueError("visual model output schema is invalid") from exc

    async def understand_page(self, page: DocumentPage) -> list[DocumentVisualBlock]:
        raw_output = self._mock_model_output(page)
        payload = self.parse_model_output(raw_output)
        blocks: list[DocumentVisualBlock] = []
        for item in payload.blocks:
            blocks.append(
                DocumentVisualBlock(
                    tenant_id=page.tenant_id,
                    document_id=page.document_id,
                    page_id=page.id,
                    page_number=page.page_number,
                    block_type=item.type,
                    text=item.text,
                    summary=item.summary,
                    bbox_json=_json_dumps(item.bbox or []),
                    confidence=item.confidence,
                    related_block_ids_json=_json_dumps(item.related_block_ids),
                    visual_tags_json=_json_dumps(item.visual_tags),
                    raw_model_output_json=raw_output,
                    status="DETECTED",
                )
            )
        return blocks

    def failure_block(self, page: DocumentPage, raw_output: str, reason: str) -> DocumentVisualBlock:
        return DocumentVisualBlock(
            tenant_id=page.tenant_id,
            document_id=page.document_id,
            page_id=page.id,
            page_number=page.page_number,
            block_type="UNKNOWN",
            text=None,
            summary=reason,
            bbox_json="[]",
            confidence=0.0,
            related_block_ids_json="[]",
            visual_tags_json="[]",
            raw_model_output_json=raw_output,
            status="FAILED",
        )

    def _mock_model_output(self, page: DocumentPage) -> str:
        text = _normalize_text(page.raw_text or page.normalized_text)
        lines = [line for line in text.splitlines() if line.strip()]
        blocks: list[dict[str, Any]] = []
        if lines:
            blocks.append(
                {
                    "type": "TITLE",
                    "text": lines[0][:300],
                    "bbox": [40, 40, 555, 90],
                    "confidence": 0.88,
                }
            )
            for index, line in enumerate(lines[1:] or lines[:1], start=1):
                block_type = "STANDARD" if self._looks_like_standard(line) else "PARAGRAPH"
                blocks.append(
                    {
                        "type": block_type,
                        "text": line[:1000],
                        "bbox": [60, 100 + index * 60, 535, 150 + index * 60],
                        "confidence": 0.84 if block_type == "STANDARD" else 0.72,
                    }
                )
        else:
            blocks.append(
                {
                    "type": "IMAGE",
                    "summary": f"第 {page.page_number} 页渲染图，未检测到可用文本层",
                    "bbox": [0, 0, float(page.width or 1), float(page.height or 1)],
                    "confidence": 0.55,
                    "visual_tags": ["page_render", "low_text"],
                }
            )
        return _json_dumps({"page_number": page.page_number, "blocks": blocks})

    def _looks_like_standard(self, line: str) -> bool:
        lowered = line.lower()
        if re.search(r"\d+(?:\.\d+)?\s*(times?|mm|cm|m|%|pcs|次)", lowered):
            return True
        return any(
            token in lowered
            for token in (
                "standard",
                "inspection",
                "requirement",
                "smooth",
                "correct",
                "must",
                "should",
                "no ",
            )
        ) or any(token in line for token in ("检查", "检验", "标准", "要求", "正确", "不得", "无", "不"))
