"""Assemble reviewable knowledge blocks from visual blocks."""

from __future__ import annotations

import json
import re
from typing import Any

from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentVisualBlock


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class KnowledgeBlockAssemblerService:
    """Build PENDING_REVIEW knowledge blocks; never confirms or generates questions."""

    def assemble_page_blocks(self, blocks: list[DocumentVisualBlock], *, user_id: str | None = None) -> list[DocumentKnowledgeBlock]:
        useful = [block for block in blocks if block.status != "FAILED" and block.block_type not in {"NOISE", "HEADER", "FOOTER"}]
        titles = [block for block in useful if block.block_type == "TITLE"]
        images = [block for block in useful if block.block_type == "IMAGE"]
        standards = [block for block in useful if block.block_type in {"STANDARD", "TABLE", "PARAGRAPH"}]
        assembled: list[DocumentKnowledgeBlock] = []
        for standard_block in standards:
            source_text = (standard_block.text or standard_block.summary or "").strip()
            if len(source_text) < 4 or standard_block.block_type == "PARAGRAPH" and not self._looks_useful(source_text):
                continue
            title = titles[-1] if titles else None
            image = images[-1] if images else None
            source_ids = [block.id for block in (title, image, standard_block) if block is not None]
            parsed = self._parse_standard(source_text, title.text if title else None)
            confidence_values = [item for item in (standard_block.confidence, title.confidence if title else None) if item is not None]
            confidence = min(confidence_values) if confidence_values else standard_block.confidence
            assembled.append(
                DocumentKnowledgeBlock(
                    tenant_id=standard_block.tenant_id,
                    document_id=standard_block.document_id,
                    page_id=standard_block.page_id,
                    page_number=standard_block.page_number,
                    source_block_ids_json=_json_dumps(source_ids),
                    knowledge_type="INSPECTION_STANDARD" if parsed["standard"] else "UNKNOWN",
                    inspection_object=parsed["inspection_object"],
                    inspection_action=parsed["inspection_action"],
                    standard=parsed["standard"],
                    defect_type=parsed["defect_type"],
                    acceptance_criteria=parsed["standard"],
                    risk_level=parsed["risk_level"],
                    source_text=source_text,
                    visual_description=image.summary if image else None,
                    bbox_json=standard_block.bbox_json or "[]",
                    confidence=confidence,
                    status="PENDING_REVIEW",
                    created_by=user_id,
                    metadata_json=_json_dumps(
                        {
                            "assembler": "knowledge-block-v2-rule-1",
                            "titleBlockId": title.id if title else None,
                            "imageBlockId": image.id if image else None,
                            "sourceBlockBbox": _json_loads(standard_block.bbox_json, []),
                        }
                    ),
                )
            )
        return assembled

    def _looks_useful(self, text: str) -> bool:
        lowered = text.lower()
        return any(token in lowered for token in ("inspection", "standard", "smooth", "correct", "must", "should", "no ")) or any(
            token in text for token in ("检查", "检验", "标准", "要求", "正确", "不得", "无", "不")
        )

    def _parse_standard(self, text: str, title: str | None) -> dict[str, str | None]:
        source = " ".join(part.strip() for part in [title or "", text] if part and part.strip())
        if "：" in text:
            action, standard = text.split("：", 1)
        elif ":" in text:
            action, standard = text.split(":", 1)
        else:
            action, standard = None, text
        inspection_object = title or self._leading_phrase(source)
        standard = standard.strip(" ;；。") if standard else None
        defect_type = None
        if standard and any(token in standard for token in ("破损", "断线", "脏污", "散口", "跳针")):
            defect_type = next((token for token in ("破损", "断线", "脏污", "散口", "跳针") if token in standard), None)
        return {
            "inspection_object": inspection_object[:300] if inspection_object else None,
            "inspection_action": action.strip()[:300] if action else None,
            "standard": standard[:1000] if standard else None,
            "defect_type": defect_type,
            "risk_level": "MEDIUM" if defect_type else None,
        }

    def _leading_phrase(self, text: str) -> str | None:
        normalized = " ".join(text.split())
        if not normalized:
            return None
        match = re.match(r"(.{2,60}?)(?:检查|检验|inspection|standard|requirement)", normalized, flags=re.IGNORECASE)
        if match:
            return match.group(0)
        return normalized[:80]
