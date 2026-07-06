"""Quality cleaning for PDF visual parsing V2 knowledge blocks."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


NOISE_PATTERNS = [
    r"^\s*第\s*\d+\s*页\s*$",
    r"^\s*page\s*\d+\s*$",
    r"^\s*目录\s*$",
    r"^\s*contents?\s*$",
    r"^\s*修订记录\s*$",
    r"^\s*签核\s*$",
    r"^\s*版本\s*[:：]?\s*[\w.\-]+\s*$",
]


def normalize_text(value: str | None) -> str:
    text = str(value or "").lower()
    return re.sub(r"[\s\t\r\n,，。；;：:\-—_()（）\[\]【】]+", "", text)


def normalized_key_for(block: DocumentKnowledgeBlock) -> str:
    raw = "|".join(
        normalize_text(value)
        for value in (block.inspection_object, block.inspection_action, block.standard or block.source_text)
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:40]


def source_block_ids(block: DocumentKnowledgeBlock) -> list[str]:
    return [str(item) for item in json_loads(block.source_block_ids_json, []) if str(item).strip()]


def issue(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


class KnowledgeBlockCleaningService:
    """Normalize, deduplicate, and mark quality status for reviewable knowledge blocks."""

    async def clean_document(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        rows = (
            await db.scalars(
                select(DocumentKnowledgeBlock)
                .where(
                    DocumentKnowledgeBlock.tenant_id == tenant_id,
                    DocumentKnowledgeBlock.document_id == document_id,
                )
                .order_by(DocumentKnowledgeBlock.page_number.asc(), DocumentKnowledgeBlock.created_at.asc())
            )
        ).all()
        cleaned = self.clean_blocks(list(rows), user_id=user_id)
        await db.flush()
        return cleaned

    def clean_blocks(self, blocks: list[DocumentKnowledgeBlock], *, user_id: str | None = None) -> dict[str, Any]:
        now = datetime.now(UTC)
        seen: dict[str, DocumentKnowledgeBlock] = {}
        counts = {"total": len(blocks), "passed": 0, "warning": 0, "failed": 0, "disabled": 0, "merged": 0}
        previous: DocumentKnowledgeBlock | None = None
        for block in blocks:
            issues = self._clean_one(block)
            if self._is_duplicate(block, seen):
                issues.append(issue("DUPLICATE_KNOWLEDGE_BLOCK", "重复知识块已禁用"))
                block.status = "DISABLED"
            else:
                seen[block.normalized_key or normalized_key_for(block)] = block

            if previous and self._can_merge(previous, block):
                previous.standard = self._merge_text(previous.standard, block.standard)
                previous.source_text = self._merge_text(previous.source_text, block.source_text)
                previous.source_block_ids_json = json_dumps(
                    list(dict.fromkeys([*source_block_ids(previous), *source_block_ids(block)]))
                )
                block.status = "DISABLED"
                issues.append(issue("MERGED_INTO_ADJACENT_BLOCK", "已合并到同页相邻标准块"))
                counts["merged"] += 1

            self._apply_quality(block, issues, now, user_id)
            if block.quality_status == "PASS":
                counts["passed"] += 1
            elif block.quality_status == "WARNING":
                counts["warning"] += 1
            else:
                counts["failed"] += 1
            if block.status == "DISABLED":
                counts["disabled"] += 1
            if block.status != "DISABLED" and block.quality_status != "FAILED":
                previous = block
        return counts

    def _clean_one(self, block: DocumentKnowledgeBlock) -> list[dict[str, str]]:
        issues: list[dict[str, str]] = []
        block.source_text = " ".join(str(block.source_text or "").split())
        if not source_block_ids(block):
            issues.append(issue("MISSING_SOURCE_BLOCK_IDS", "缺少来源视觉块"))
        if not block.page_number:
            issues.append(issue("MISSING_PAGE_NUMBER", "缺少来源页码"))
        if self._looks_like_noise(block.source_text):
            issues.append(issue("NOISE_BLOCK", "页眉、页脚、页码、目录或签核类噪声"))
            block.status = "DISABLED"
        if not block.inspection_object:
            block.inspection_object = self._infer_object(block.source_text)
            if block.inspection_object:
                issues.append(issue("INFERRED_INSPECTION_OBJECT", "已从来源文本补全检查对象"))
        if not block.inspection_action:
            block.inspection_action = self._infer_action(block.source_text)
            if block.inspection_action:
                issues.append(issue("INFERRED_INSPECTION_ACTION", "已从来源文本补全检查动作"))
        if not block.standard:
            block.standard = self._infer_standard(block.source_text, block.inspection_action)
            if block.standard:
                issues.append(issue("INFERRED_STANDARD", "已从来源文本补全标准要求"))
        if not block.standard or len(normalize_text(block.standard)) < 3:
            issues.append(issue("MISSING_STANDARD", "缺少可用标准要求"))
        if not block.inspection_object:
            issues.append(issue("MISSING_INSPECTION_OBJECT", "缺少检查对象"))
        if not block.inspection_action:
            issues.append(issue("MISSING_INSPECTION_ACTION", "缺少检查动作"))
        block.normalized_key = normalized_key_for(block)
        return issues

    def _apply_quality(
        self,
        block: DocumentKnowledgeBlock,
        issues: list[dict[str, str]],
        cleaned_at: datetime,
        user_id: str | None,
    ) -> None:
        fatal_codes = {"NOISE_BLOCK", "DUPLICATE_KNOWLEDGE_BLOCK", "MISSING_STANDARD", "MISSING_SOURCE_BLOCK_IDS", "MISSING_PAGE_NUMBER"}
        codes = {item["code"] for item in issues}
        if codes & fatal_codes:
            block.quality_status = "FAILED"
        elif issues:
            block.quality_status = "WARNING"
        else:
            block.quality_status = "PASS"
        if block.quality_status != "PASS" and block.status == "CONFIRMED":
            block.status = "PENDING_REVIEW"
        block.quality_issues_json = json_dumps(issues)
        block.cleaned_at = cleaned_at
        block.updated_by = user_id or block.updated_by

    def _looks_like_noise(self, text: str) -> bool:
        normalized = str(text or "").strip()
        if not normalized:
            return True
        if len(normalize_text(normalized)) <= 2:
            return True
        return any(re.search(pattern, normalized, flags=re.IGNORECASE) for pattern in NOISE_PATTERNS)

    def _is_duplicate(self, block: DocumentKnowledgeBlock, seen: dict[str, DocumentKnowledgeBlock]) -> bool:
        key = block.normalized_key or normalized_key_for(block)
        return key in seen and block.status != "DISABLED"

    def _can_merge(self, previous: DocumentKnowledgeBlock, current: DocumentKnowledgeBlock) -> bool:
        if current.status == "DISABLED" or previous.status == "DISABLED":
            return False
        if previous.page_number != current.page_number:
            return False
        if normalize_text(previous.inspection_object) != normalize_text(current.inspection_object):
            return False
        if normalize_text(previous.inspection_action) != normalize_text(current.inspection_action):
            return False
        return bool(previous.standard and current.standard and normalize_text(previous.standard) != normalize_text(current.standard))

    def _merge_text(self, left: str | None, right: str | None) -> str:
        parts = [part.strip(" ；;") for part in (left or "", right or "") if part and part.strip(" ；;")]
        return "；".join(list(dict.fromkeys(parts)))

    def _infer_object(self, text: str) -> str | None:
        if "：" in text:
            prefix = text.split("：", 1)[0]
        elif ":" in text:
            prefix = text.split(":", 1)[0]
        else:
            prefix = text[:80]
        match = re.search(r"(.{2,40}?)(?:检查|检验|inspection|check|standard|requirement)", prefix, flags=re.IGNORECASE)
        return (match.group(1) if match else prefix).strip(" ：:")[:120] or None

    def _infer_action(self, text: str) -> str | None:
        if "：" in text:
            return text.split("：", 1)[0].strip()[:120]
        if ":" in text:
            return text.split(":", 1)[0].strip()[:120]
        match = re.search(r"(检查|检验|复核|测量|inspection|check|review|measure)", text, flags=re.IGNORECASE)
        return match.group(0) if match else None

    def _infer_standard(self, text: str, action: str | None) -> str | None:
        if "：" in text:
            return text.split("：", 1)[1].strip(" ；;。")[:1000] or None
        if ":" in text:
            return text.split(":", 1)[1].strip(" ；;。")[:1000] or None
        if action and text.startswith(action):
            return text[len(action) :].strip(" ：:；;。")[:1000] or None
        return text.strip(" ；;。")[:1000] or None
