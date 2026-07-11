"""Visual page understanding facade for PDF Visual Parse V2."""

from __future__ import annotations

import json
from typing import Any

from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock
from app.services.model_providers.base import KnowledgeBlockDraft, ProviderResponseError, VisualPageResult
from app.services.model_providers.provider_factory import create_visual_understanding_provider
from app.services.model_providers.visual_provider import parse_visual_provider_json, visual_result_to_raw_json


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class VisualPageUnderstandingService:
    """Convert one rendered page into persisted visual blocks; never writes questions."""

    def __init__(self) -> None:
        self.provider = create_visual_understanding_provider()
        self._last_results: dict[str, VisualPageResult] = {}

    def parse_model_output(self, raw_output: str) -> VisualPageResult:
        try:
            return parse_visual_provider_json(
                raw_output,
                provider=getattr(self.provider, "provider_name", "mock"),
                model_name=getattr(self.provider, "model_name", "mock-visual-page-understanding"),
            )
        except ProviderResponseError as exc:
            raise ValueError(str(exc)) from exc

    async def understand_page(
        self,
        page: DocumentPage,
        *,
        attempt: int = 1,
        max_attempts: int = 1,
    ) -> list[DocumentVisualBlock]:
        try:
            result = await self.provider.understand_page(
                page,
                attempt=attempt,
                max_attempts=max_attempts,
            )
        except ProviderResponseError:
            raise
        raw_output = visual_result_to_raw_json(result)
        self._last_results[page.id] = result
        provider_metadata = result.metadata.model_dump() if result.metadata else {}
        blocks: list[DocumentVisualBlock] = []
        for item in result.visual_blocks:
            metadata = {
                **provider_metadata,
                "quality_flags": item.quality_flags,
                "relations": item.relations,
                "provider": getattr(self.provider, "provider_name", provider_metadata.get("provider", "mock")),
            }
            blocks.append(
                DocumentVisualBlock(
                    tenant_id=page.tenant_id,
                    document_id=page.document_id,
                    page_id=page.id,
                    page_number=page.page_number,
                    block_type=item.block_type,
                    text=item.text,
                    summary=item.summary,
                    bbox_json=_json_dumps(item.bbox),
                    confidence=item.confidence,
                    related_block_ids_json=_json_dumps(item.relations),
                    visual_tags_json=_json_dumps(item.quality_flags),
                    raw_model_output_json=_json_dumps({"result": json.loads(raw_output), "metadata": metadata}),
                    status="DETECTED",
                )
            )
        return blocks

    def knowledge_blocks_from_last_result(
        self,
        page: DocumentPage,
        visual_blocks: list[DocumentVisualBlock],
        *,
        user_id: str | None = None,
    ) -> list[DocumentKnowledgeBlock]:
        result = self._last_results.get(page.id)
        if result is None or not result.knowledge_blocks:
            return []
        created: list[DocumentKnowledgeBlock] = []
        for draft in result.knowledge_blocks:
            source_blocks = self._source_blocks_for_draft(draft, visual_blocks)
            if not source_blocks:
                continue
            source_text = draft.requirement or " ".join((block.text or block.summary or "") for block in source_blocks)
            bbox = source_blocks[0].bbox_json if source_blocks else "[]"
            created.append(
                DocumentKnowledgeBlock(
                    tenant_id=page.tenant_id,
                    document_id=page.document_id,
                    page_id=page.id,
                    page_number=page.page_number,
                    source_block_ids_json=_json_dumps([block.id for block in source_blocks]),
                    knowledge_type=(draft.knowledge_type or "inspection_requirement").upper(),
                    inspection_object=draft.subject or None,
                    inspection_action=draft.condition or None,
                    standard=draft.requirement,
                    acceptance_criteria=draft.requirement,
                    source_text=source_text,
                    bbox_json=bbox,
                    confidence=draft.confidence,
                    status="PENDING_REVIEW",
                    created_by=user_id,
                    metadata_json=_json_dumps(
                        {
                            "provider": getattr(self.provider, "provider_name", "mock"),
                            "model_name": getattr(self.provider, "model_name", "unknown"),
                            "prompt_version": getattr(self.provider, "prompt_version", None),
                            "quality_flags": draft.quality_flags,
                            "source": "visual_provider_knowledge_draft",
                        }
                    ),
                )
            )
        return created

    def _source_blocks_for_draft(
        self,
        draft: KnowledgeBlockDraft,
        visual_blocks: list[DocumentVisualBlock],
    ) -> list[DocumentVisualBlock]:
        source: list[DocumentVisualBlock] = []
        for index in draft.source_visual_block_indexes:
            if 0 <= index < len(visual_blocks):
                source.append(visual_blocks[index])
        return source

    def failure_block(
        self,
        page: DocumentPage,
        raw_output: str,
        reason: str,
        metadata: dict[str, Any] | None = None,
    ) -> DocumentVisualBlock:
        provider = getattr(self.provider, "provider_name", "mock")
        model_name = getattr(self.provider, "model_name", "unknown")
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
            visual_tags_json=_json_dumps(["provider_failure"]),
            raw_model_output_json=_json_dumps(
                {
                    "raw_response": raw_output,
                    "failure_reason": reason,
                    "provider": provider,
                    "model_name": model_name,
                    "metadata": metadata or {},
                }
            ),
            status="FAILED",
        )
