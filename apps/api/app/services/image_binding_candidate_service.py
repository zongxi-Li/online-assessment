"""Candidate pairing between V2 embedded image occurrences and knowledge blocks."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentKnowledgeBlock
from app.models.source_document_image import SourceDocumentImageAsset, SourceDocumentImageOccurrence


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _valid_bbox(value: Any) -> list[float] | None:
    if not isinstance(value, list) or len(value) != 4:
        return None
    try:
        bbox = [float(item) for item in value]
    except (TypeError, ValueError):
        return None
    x1, y1, x2, y2 = bbox
    if x2 <= x1 or y2 <= y1:
        return None
    return [max(0.0, min(1.0, item)) for item in bbox]


@dataclass(slots=True)
class ImageBindingCandidate:
    page_number: int
    knowledge_block_id: str
    image_asset_id: str
    image_occurrence_id: str
    bbox_score: float
    reason: str
    image_bbox_norm: list[float]
    knowledge_bbox: list[float]

    def key(self) -> tuple[str, str]:
        return (self.knowledge_block_id, self.image_occurrence_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "knowledge_block_id": self.knowledge_block_id,
            "image_asset_id": self.image_asset_id,
            "image_occurrence_id": self.image_occurrence_id,
            "bbox_score": round(self.bbox_score, 4),
            "reason": self.reason,
            "image_bbox_norm": self.image_bbox_norm,
            "knowledge_bbox": self.knowledge_bbox,
        }


@dataclass(slots=True)
class ImageBindingCandidateResult:
    candidates_by_page: dict[int, list[ImageBindingCandidate]]
    knowledge_block_count: int
    image_occurrence_count: int
    skipped_without_bbox_count: int
    skipped_without_image_count: int

    @property
    def candidate_pair_count(self) -> int:
        return sum(len(items) for items in self.candidates_by_page.values())


class ImageBindingCandidateService:
    """Build geometry-based candidates before visual-model binding."""

    allowed_knowledge_statuses = {"PENDING_REVIEW", "CONFIRMED"}

    async def build_candidates(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
    ) -> ImageBindingCandidateResult:
        occurrences = (
            await db.scalars(
                select(SourceDocumentImageOccurrence)
                .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageOccurrence.image_asset_id)
                .where(
                    SourceDocumentImageOccurrence.tenant_id == tenant_id,
                    SourceDocumentImageOccurrence.source_document_id == document_id,
                    SourceDocumentImageAsset.tenant_id == tenant_id,
                    SourceDocumentImageAsset.source_document_id == document_id,
                )
                .order_by(SourceDocumentImageOccurrence.page_number.asc(), SourceDocumentImageOccurrence.display_order.asc())
            )
        ).all()
        blocks = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .where(
                    DocumentKnowledgeBlock.tenant_id == tenant_id,
                    DocumentKnowledgeBlock.document_id == document_id,
                    DocumentKnowledgeBlock.status.in_(self.allowed_knowledge_statuses),
                )
                .order_by(DocumentKnowledgeBlock.page_number.asc(), DocumentKnowledgeBlock.created_at.asc())
            )
        ).all()

        occurrences_by_page: dict[int, list[tuple[SourceDocumentImageOccurrence, list[float]]]] = {}
        skipped_without_image = 0
        for occurrence in occurrences:
            bbox = _valid_bbox(json_loads(occurrence.bbox_norm_json, []))
            if bbox is None:
                skipped_without_image += 1
                continue
            occurrences_by_page.setdefault(occurrence.page_number, []).append((occurrence, bbox))

        candidates_by_page: dict[int, list[ImageBindingCandidate]] = {}
        skipped_without_bbox = 0
        max_per_block = max(1, int(settings.IMAGE_BINDING_MAX_CANDIDATES_PER_BLOCK or 4))
        for block in blocks:
            block_bbox = _valid_bbox(json_loads(block.bbox_json, []))
            if block_bbox is None:
                skipped_without_bbox += 1
                continue
            page_occurrences = occurrences_by_page.get(block.page_number, [])
            scored: list[ImageBindingCandidate] = []
            for occurrence, image_bbox in page_occurrences:
                score, reason = self._score_pair(image_bbox, block_bbox)
                if score < 0.30:
                    continue
                scored.append(
                    ImageBindingCandidate(
                        page_number=block.page_number,
                        knowledge_block_id=block.id,
                        image_asset_id=occurrence.image_asset_id,
                        image_occurrence_id=occurrence.id,
                        bbox_score=score,
                        reason=reason,
                        image_bbox_norm=image_bbox,
                        knowledge_bbox=block_bbox,
                    )
                )
            for candidate in sorted(scored, key=lambda item: item.bbox_score, reverse=True)[:max_per_block]:
                candidates_by_page.setdefault(candidate.page_number, []).append(candidate)

        return ImageBindingCandidateResult(
            candidates_by_page=candidates_by_page,
            knowledge_block_count=len(blocks),
            image_occurrence_count=len(occurrences),
            skipped_without_bbox_count=skipped_without_bbox,
            skipped_without_image_count=skipped_without_image,
        )

    def _score_pair(self, image_bbox: list[float], block_bbox: list[float]) -> tuple[float, str]:
        ix1, iy1, ix2, iy2 = image_bbox
        kx1, ky1, kx2, ky2 = block_bbox
        image_w = max(ix2 - ix1, 0.001)
        image_h = max(iy2 - iy1, 0.001)
        block_w = max(kx2 - kx1, 0.001)
        block_h = max(ky2 - ky1, 0.001)
        vertical_overlap = max(0.0, min(iy2, ky2) - max(iy1, ky1)) / min(image_h, block_h)
        horizontal_overlap = max(0.0, min(ix2, kx2) - max(ix1, kx1)) / min(image_w, block_w)
        image_cx = (ix1 + ix2) / 2
        image_cy = (iy1 + iy2) / 2
        block_cx = (kx1 + kx2) / 2
        block_cy = (ky1 + ky2) / 2
        distance = math.sqrt((image_cx - block_cx) ** 2 + (image_cy - block_cy) ** 2)
        distance_score = max(0.0, 1.0 - distance / 0.85)
        side_bonus = 0.12 if vertical_overlap >= 0.25 and (ix2 <= kx1 or kx2 <= ix1) else 0.0
        above_below_bonus = 0.08 if horizontal_overlap >= 0.25 and (iy2 <= ky1 or ky2 <= iy1) else 0.0
        score = min(1.0, 0.40 * vertical_overlap + 0.20 * horizontal_overlap + 0.35 * distance_score + side_bonus + above_below_bonus)
        relation_hint = "nearby"
        if side_bonus:
            relation_hint = "image beside knowledge block"
        elif above_below_bonus:
            relation_hint = "image above/below knowledge block"
        return score, (
            f"same page; {relation_hint}; vertical overlap {vertical_overlap:.2f}; "
            f"horizontal overlap {horizontal_overlap:.2f}; distance score {distance_score:.2f}"
        )
