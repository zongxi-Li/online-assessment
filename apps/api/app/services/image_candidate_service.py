"""Image-bound generated question candidates."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import AIResponse, gateway
from app.config import settings
from app.models.content import Document, DocumentVersion
from app.models.document_image import DocumentImageAsset, DocumentImageRegion, QuestionCandidateMediaLink
from app.models.identity import User
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.services.ai_config_service import configure_gateway_from_db, probe_ai_vision_config
from app.services.candidate_review_publish_service import compute_candidate_content_hash
from app.services.document_image_service import perceptual_hash
from app.services.standard_option_service import (
    OptionCompressor,
    OptionHardValidator,
    StandardClauseAtomizer,
    StandardTextCleaner,
)
from app.services.storage_service import presigned_get_object, put_object

IMAGE_SINGLE_CHOICE = "image_single_choice"
IMAGE_CANDIDATE_PROMPT_VERSION = "image-candidate-v1"
IMAGE_VALIDATOR_VERSION = "image-hard-v1"
IMAGE_OPTION_MAX_LENGTH = 20

IMAGE_DEPENDENT_WORDS = (
    "根据图片",
    "观察图片",
    "观察图中",
    "结合图中",
    "图中标注区域",
    "箭头所指",
    "红框位置",
    "局部截图",
)
WEAK_DISTRACTOR_PHRASES = (
    "允许断线",
    "允许松线",
    "允许散口",
    "允许破损",
    "允许错位",
    "无需检查",
    "不用检查",
    "可以忽略",
    "不需要复核",
    "随意",
    "无要求",
)
BOOLEAN_OPTION_WORDS = {"是", "否", "正确", "错误", "对", "错", "true", "false", "yes", "no"}

IMAGE_QUESTION_PROMPT = """你是工业质检培训题生成器。

请基于给定图片信息、图片视觉描述、标准文本和视觉证据，生成一道图片选择题。

硬性要求：
1. 题目必须依赖图片，不能只靠标准文本作答。
2. 题干必须包含“根据图片”“观察图中”“结合图中标注区域”“根据局部截图”等表达。
3. 正确答案必须能被图片视觉信息和标准文本共同支持。
4. 只输出 A、B 两个选项，两个选项必须属于同一类别，例如都是部位名称、都是缺陷类型、都是检视要求、都是操作动作。
5. 每个选项必须短小，图片题选项不得超过 20 个中文字符。
6. 禁止复制标准原文长句作为选项；标准原文只能进入 analysis 或 standard_evidence。
7. 如果标准要求较长，必须压缩为短标签。
8. 禁止生成明显弱智干扰项，例如“允许断线”“允许松线”“允许散口”“无需检查”“可以忽略”。
9. 禁止答案在题干中直接泄露。
10. 干扰项必须来自同类检视场景，具有迷惑性但不正确。
11. 输出必须包含 visual_evidence 和 standard_evidence。
12. 只能输出 JSON，不要输出解释性文字。

输出格式：
{
  "question_type": "image_single_choice",
  "stem": "",
  "options": [
    {"key": "A", "text": ""},
    {"key": "B", "text": ""}
  ],
  "answer": "",
  "analysis": "",
  "visual_evidence": "",
  "standard_evidence": "",
  "difficulty": "EASY|MEDIUM|HARD"
}
"""


@dataclass(frozen=True)
class ImageFactCard:
    media_asset_id: str
    media_region_id: str | None
    source_document_id: str | None
    source_page_index: int
    visual_summary: str
    standard_text: str
    visible_objects: list[str]
    visible_defects: list[str]
    questionable_points: list[str]
    atomic_clauses: list[dict[str, str]]
    reject_reason: str | None = None

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "mediaAssetId": self.media_asset_id,
            "mediaRegionId": self.media_region_id,
            "sourceDocumentId": self.source_document_id,
            "sourcePageIndex": self.source_page_index,
            "visualSummary": self.visual_summary,
            "visibleObjects": self.visible_objects,
            "visibleDefects": self.visible_defects,
            "standardText": self.standard_text,
            "atomicClauses": self.atomic_clauses,
            "questionablePoints": self.questionable_points,
            "rejectReason": self.reject_reason,
        }


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def json_loads(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def normalize_text(value: str) -> str:
    return re.sub(r"[\s，。！？、；：“”‘’（）【】《》,.!?;:'\"()[\]{}<>-]+", "", value or "").lower()


def issue(code: str, field: str, reason: str, *, repairable: bool = False) -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": repairable}


def image_candidate_to_payload(candidate: GeneratedQuestionCandidate) -> dict[str, Any]:
    return {
        "question_type": candidate.question_type,
        "stem": candidate.stem,
        "options": json_loads(candidate.options, []),
        "correct_answers": json_loads(candidate.correct_answers, []),
        "source_evidence": json_loads(candidate.source_evidence, []),
        "model_metadata": json_loads(candidate.model_metadata, {}),
    }


class ImageQuestionHardValidator:
    def validate(self, payload: dict[str, Any], *, media_asset_id: str | None) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        question_type = str(payload.get("question_type") or payload.get("questionType") or "").upper()
        if question_type not in {IMAGE_SINGLE_CHOICE.upper(), "IMAGE_SINGLE_CHOICE"}:
            issues.append(issue("REJECTED_INVALID_IMAGE_QUESTION_TYPE", "question_type", "图片题题型必须是 image_single_choice"))
        if not media_asset_id:
            issues.append(issue("REJECTED_NO_IMAGE_BOUND", "media_asset_id", "图片题必须绑定图片资源"))

        stem = str(payload.get("stem") or "").strip()
        if not any(word in stem for word in IMAGE_DEPENDENT_WORDS):
            issues.append(issue("REJECTED_NOT_IMAGE_DEPENDENT", "stem", "题干必须显式要求观察图片"))

        visual_evidence = str(payload.get("visual_evidence") or payload.get("visualEvidence") or "").strip()
        if len(normalize_text(visual_evidence)) < 6:
            issues.append(issue("REJECTED_NO_VISUAL_GROUNDING", "visual_evidence", "缺少有效视觉证据"))

        standard_evidence = str(payload.get("standard_evidence") or payload.get("standardEvidence") or "").strip()
        if len(normalize_text(standard_evidence)) < 4:
            issues.append(issue("REJECTED_NO_STANDARD_EVIDENCE", "standard_evidence", "缺少标准文本依据"))

        options = payload.get("options") or []
        answer = str(payload.get("answer") or payload.get("correct_answer") or "").strip().upper()
        normalized_options = self._normalize_options(options, compress=False)
        if len(normalized_options) != 2 or {item["key"] for item in normalized_options} != {"A", "B"}:
            issues.append(issue("REJECTED_OPTION_COUNT_INVALID", "options", "图片单选题必须有 A/B 两个选项"))
        if answer not in {"A", "B"}:
            issues.append(issue("REJECTED_ANSWER_INVALID", "answer", "答案必须是 A/B"))

        option_texts = [item["content"] for item in normalized_options]
        issues.extend(OptionHardValidator.validate_options(normalized_options, max_length=IMAGE_OPTION_MAX_LENGTH, field="options"))
        if any(not item for item in option_texts) or len({normalize_text(item) for item in option_texts}) != len(option_texts):
            issues.append(issue("REJECTED_OPTION_NOT_HOMOGENEOUS", "options", "选项不能为空或重复"))
        lengths = [len(normalize_text(item)) for item in option_texts if normalize_text(item)]
        if lengths and max(lengths) > min(lengths) * 3 + 8:
            issues.append(issue("REJECTED_OPTION_NOT_HOMOGENEOUS", "options", "选项长度差异过大"))
        if any(normalize_text(item) in BOOLEAN_OPTION_WORDS for item in option_texts):
            issues.append(issue("REJECTED_OPTION_NOT_HOMOGENEOUS", "options", "图片选择题不能混入是/否/正确/错误类选项"))
        if self._mixed_sentence_and_phrase(option_texts):
            issues.append(issue("REJECTED_OPTION_NOT_HOMOGENEOUS", "options", "选项类别不一致"))

        wrong_texts = [item["content"] for item in normalized_options if item["key"] != answer]
        if any(phrase in text for text in wrong_texts for phrase in WEAK_DISTRACTOR_PHRASES):
            issues.append(issue("REJECTED_WEAK_DISTRACTORS", "options", "错误项包含明显低质量反向干扰项"))

        correct_text = next((item["content"] for item in normalized_options if item["key"] == answer), "")
        if correct_text and normalize_text(correct_text) in normalize_text(stem):
            issues.append(issue("REJECTED_ANSWER_LEAKED", "stem", "题干直接泄露正确答案"))

        if self._looks_like_text_only_question(stem):
            issues.append(issue("REJECTED_FAKE_IMAGE_QUESTION", "stem", "题目去掉图片提示后仍像普通文本题"))

        return {
            "passed": not issues,
            "issues": issues,
            "validatorVersion": IMAGE_VALIDATOR_VERSION,
        }

    def normalize_payload(self, payload: dict[str, Any], *, fallback_difficulty: str = "MEDIUM") -> dict[str, Any]:
        options = self._normalize_options(payload.get("options") or [], compress=True)
        answer = str(payload.get("answer") or payload.get("correct_answer") or payload.get("correctAnswer") or "").strip().upper()
        return {
            "question_type": IMAGE_SINGLE_CHOICE,
            "stem": str(payload.get("stem") or "").strip(),
            "options": [{**option, "correct": option["key"] == answer} for option in options],
            "correct_answers": [answer] if answer else [],
            "answer": answer,
            "analysis": str(payload.get("analysis") or "").strip(),
            "visual_evidence": str(payload.get("visual_evidence") or payload.get("visualEvidence") or "").strip(),
            "standard_evidence": str(payload.get("standard_evidence") or payload.get("standardEvidence") or "").strip(),
            "difficulty": str(payload.get("difficulty") or fallback_difficulty).upper(),
        }

    def _normalize_options(self, options: Any, *, compress: bool = False) -> list[dict[str, str]]:
        if not isinstance(options, list):
            return []
        normalized: list[dict[str, str]] = []
        for index, option in enumerate(options):
            if not isinstance(option, dict):
                continue
            key = str(option.get("key") or chr(65 + index)).strip().upper()
            content = str(option.get("content") or option.get("text") or "").strip()
            if compress:
                content = OptionCompressor().compress_or_original(content, max_length=IMAGE_OPTION_MAX_LENGTH)
            normalized.append({"key": key, "content": content, "text": content})
        return normalized

    def _mixed_sentence_and_phrase(self, texts: list[str]) -> bool:
        if not texts:
            return False
        sentence_like = [bool(re.search(r"(应该|需要|必须|不得|禁止|允许|检查|确认|无需|不用)", text)) for text in texts]
        return any(sentence_like) and not all(sentence_like)

    def _looks_like_text_only_question(self, stem: str) -> bool:
        stripped = stem
        for word in IMAGE_DEPENDENT_WORDS:
            stripped = stripped.replace(word, "")
        if re.search(r"[\u4e00-\u9fa5A-Za-z0-9]+产品[\u4e00-\u9fa5A-Za-z0-9]+部位.*(应满足什么要求|正确要求是哪一项|标准要求)", stripped):
            return True
        return bool(re.search(r"(应满足什么要求|正确要求是哪一项|以下.*正确|标准要求)", stripped)) and not re.search(
            r"(位置|区域|部位|外观|缺陷|颜色|形状|箭头|红框|标注|截图|图中)", stripped
        )


class ImageFactCardBuilder:
    async def build(
        self,
        db: AsyncSession,
        *,
        asset: DocumentImageAsset,
        media_region_id: str | None,
        standard_text: str,
        visual_summary: str | None,
    ) -> ImageFactCard:
        region = None
        if media_region_id:
            region = await db.scalar(
                select(DocumentImageRegion).where(
                    DocumentImageRegion.id == media_region_id,
                    DocumentImageRegion.image_asset_id == asset.id,
                    DocumentImageRegion.tenant_id == asset.tenant_id,
                )
            )
            if region is None:
                raise HTTPException(status_code=404, detail="图片区域不存在")
        summary = (visual_summary or asset.visual_summary or "").strip()
        if not summary:
            raise HTTPException(status_code=422, detail="当前图片缺少视觉描述；如 API 未通过识图探测，请人工填写 visualSummary")
        objects = [item.strip() for item in re.split(r"[，,、；;\n]", summary) if 2 <= len(item.strip()) <= 30][:8]
        cleaner = StandardTextCleaner()
        cleaned_standard = cleaner.clean(standard_text)
        atomic_clauses = StandardClauseAtomizer(cleaner).atomize(cleaned_standard)
        standard_units = [item["source_text"] for item in atomic_clauses[:8]] or [item.strip() for item in re.split(r"[。；;\n]", cleaned_standard) if item.strip()]
        questionable = standard_units[:5] or [cleaned_standard.strip()]
        return ImageFactCard(
            media_asset_id=asset.id,
            media_region_id=region.id if region else None,
            source_document_id=asset.document_id,
            source_page_index=asset.page_number,
            visual_summary=summary,
            standard_text=cleaned_standard.strip(),
            visible_objects=objects,
            visible_defects=[item for item in objects if any(token in item for token in ("散口", "断线", "松线", "破损", "错位", "污"))],
            questionable_points=questionable,
            atomic_clauses=atomic_clauses[:20],
        )


class ImageQuestionPromptBuilder:
    def build(
        self,
        fact_card: ImageFactCard,
        *,
        difficulty: str,
        count: int,
        option_count: int,
        target_answer_keys: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return [
            {"role": "system", "content": "只输出 JSON 数组或单个 JSON 对象，不要输出解释性文字。"},
            {
                "role": "user",
                "content": json_dumps(
                    {
                        "prompt": IMAGE_QUESTION_PROMPT,
                        "count": count,
                        "difficulty": difficulty.upper(),
                        "optionCount": option_count,
                        "targetAnswerKeys": target_answer_keys or [],
                        "factCard": fact_card.to_prompt_dict(),
                        "optionRules": {
                            "maxChineseChars": IMAGE_OPTION_MAX_LENGTH,
                            "onlyKeys": ["A", "B"],
                            "answerMustUseTargetKey": True,
                            "mustBeShortLabels": True,
                            "forbidOriginalLongStandardClauseInOptions": True,
                            "longStandardTextOnlyInAnalysisOrEvidence": True,
                            "mustBeHomogeneous": True,
                        },
                    }
                ),
            },
        ]


class ImageQuestionGenerator:
    async def generate(
        self,
        db: AsyncSession,
        *,
        asset: DocumentImageAsset,
        fact_card: ImageFactCard,
        count: int,
        difficulty: str,
        option_count: int = 2,
        target_answer_keys: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        await configure_gateway_from_db(db)
        vision = await probe_ai_vision_config(db)
        if gateway.is_mock or not vision.get("supported"):
            return [
                self._mock_payload(
                    fact_card,
                    difficulty,
                    index,
                    option_count=option_count,
                    target_answer_key=(target_answer_keys or [])[index] if index < len(target_answer_keys or []) else None,
                )
                for index in range(count)
            ], {
                "provider": "mock" if gateway.is_mock else "manual-visual-summary",
                "model": vision.get("model") or gateway.mock.model_name,
                "visionCapability": vision,
                "promptVersion": IMAGE_CANDIDATE_PROMPT_VERSION,
            }
        raw_url = await presigned_get_object(asset.raw_object_key)
        messages = ImageQuestionPromptBuilder().build(
            fact_card,
            difficulty=difficulty,
            count=count,
            option_count=option_count,
            target_answer_keys=target_answer_keys,
        )
        messages[-1]["content"] = [
            {"type": "text", "text": messages[-1]["content"]},
            {"type": "image_url", "image_url": {"url": raw_url}},
        ]
        started = datetime.now(UTC)
        response = await gateway.chat(messages)
        payloads = self._parse_response(response, fact_card, difficulty, count, option_count=option_count, target_answer_keys=target_answer_keys)
        return payloads, self._metadata(response, vision, started)

    def _mock_payload(
        self,
        fact_card: ImageFactCard,
        difficulty: str,
        index: int,
        *,
        option_count: int = 2,
        target_answer_key: str | None = None,
    ) -> dict[str, Any]:
        visual = fact_card.visual_summary.rstrip("。")
        standard = fact_card.standard_text.rstrip("。")
        base = self._answer_phrase(visual, standard)
        distractors = self._distractors(base)
        payload = {
            "question_type": IMAGE_SINGLE_CHOICE,
            "stem": "根据图片，图中标注或展示的质检位置最应按哪一项要求进行确认？",
            "options": [
                {"key": "A", "text": base},
                {"key": "B", "text": distractors[0]},
            ],
            "answer": "A",
            "analysis": f"图片可见信息为“{visual}”，结合标准依据可确认该项要求。",
            "visual_evidence": visual,
            "standard_evidence": standard,
            "difficulty": difficulty.upper(),
        }
        payload = shuffle_image_payload(payload, salt=str(index), option_count=option_count)
        if target_answer_key:
            payload = force_image_answer_key(payload, target_answer_key)
        return payload

    def _answer_phrase(self, visual: str, standard: str) -> str:
        for text in (standard, visual):
            parts = [part.strip(" ，,。；;") for part in re.split(r"[。；;\n]", text) if part.strip()]
            for part in parts:
                compressed = OptionCompressor().compress(part, max_length=IMAGE_OPTION_MAX_LENGTH)
                if compressed and not any(token in compressed for token in ("根据图片", "观察")):
                    return compressed
        return "图中部位符合标准要求"

    def _distractors(self, answer: str) -> list[str]:
        pool = [
            "相邻缝位外观平整",
            "边缘位置对齐一致",
            "表面无明显污渍",
            "装配方向保持一致",
            "标识位置清晰可辨",
            "尺寸位置在公差范围内",
        ]
        return [item for item in pool if normalize_text(item) != normalize_text(answer)][:3]

    def _parse_response(
        self,
        response: AIResponse,
        fact_card: ImageFactCard,
        difficulty: str,
        count: int,
        *,
        option_count: int,
        target_answer_keys: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        try:
            parsed = json.loads(response.content)
        except (TypeError, json.JSONDecodeError):
            return [
                self._mock_payload(
                    fact_card,
                    difficulty,
                    index,
                    option_count=option_count,
                    target_answer_key=(target_answer_keys or [])[index] if index < len(target_answer_keys or []) else None,
                )
                for index in range(count)
            ]
        if isinstance(parsed, dict):
            payloads = [parsed]
        elif isinstance(parsed, list):
            payloads = [item for item in parsed if isinstance(item, dict)][:count]
        else:
            payloads = []
        if not payloads:
            payloads = [
                self._mock_payload(
                    fact_card,
                    difficulty,
                    index,
                    option_count=option_count,
                    target_answer_key=(target_answer_keys or [])[index] if index < len(target_answer_keys or []) else None,
                )
                for index in range(count)
            ]
        output = []
        for index, payload in enumerate(payloads):
            if target_answer_keys and index < len(target_answer_keys):
                payload = force_image_answer_key(payload, target_answer_keys[index])
            output.append(payload)
        return output

    def _metadata(self, response: AIResponse, vision: dict[str, Any], started: datetime) -> dict[str, Any]:
        return {
            "provider": "model_gateway",
            "model": response.model,
            "promptVersion": IMAGE_CANDIDATE_PROMPT_VERSION,
            "visionCapability": vision,
            "tokensInput": response.tokens_input,
            "tokensOutput": response.tokens_output,
            "latencyMs": response.latency_ms,
            "traceId": response.trace_id,
            "startedAt": started.isoformat(),
            "finishedAt": datetime.now(UTC).isoformat(),
        }


def shuffle_image_payload(payload: dict[str, Any], *, salt: str = "", option_count: int = 2) -> dict[str, Any]:
    options = [dict(option) for option in payload.get("options", [])]
    if len(options) != option_count:
        return payload
    answer = str(payload.get("answer") or "").upper()
    seed = hashlib.sha256(json_dumps({"payload": payload, "salt": salt},).encode("utf-8")).hexdigest()

    def sort_key(item: dict[str, Any]) -> str:
        return hashlib.sha256(f"{seed}|{item.get('key')}|{item.get('text') or item.get('content')}".encode("utf-8")).hexdigest()

    shuffled = sorted(options, key=sort_key)
    relabeled = []
    new_answer = "A"
    for index, option in enumerate(shuffled):
        old_key = str(option.get("key") or "").upper()
        key = chr(65 + index)
        text = str(option.get("text") or option.get("content") or "")
        if old_key == answer:
            new_answer = key
        relabeled.append({"key": key, "text": text, "content": text})
    return {**payload, "options": relabeled, "answer": new_answer}


def force_image_answer_key(payload: dict[str, Any], target_key: str) -> dict[str, Any]:
    target = "B" if str(target_key).upper() == "B" else "A"
    answer = str(payload.get("answer") or "").upper()
    if answer == target:
        return payload
    options = [dict(option) for option in payload.get("options", [])]
    if {str(option.get("key") or "").upper() for option in options} != {"A", "B"}:
        return payload
    swapped = []
    for option in options:
        key = str(option.get("key") or "").upper()
        if key == answer:
            option["key"] = target
        elif key == target:
            option["key"] = answer
        swapped.append(option)
    swapped.sort(key=lambda item: str(item.get("key") or ""))
    return {**payload, "options": swapped, "answer": target}


class ImageQuestionCandidateService:
    def __init__(self) -> None:
        self.fact_builder = ImageFactCardBuilder()
        self.generator = ImageQuestionGenerator()
        self.validator = ImageQuestionHardValidator()

    async def create_upload_asset(
        self,
        db: AsyncSession,
        *,
        user: User,
        content: bytes,
        filename: str | None,
        content_type: str | None,
        workshop_id: str | None,
        document_id: str | None,
        source_page_index: int,
        visual_summary: str | None = None,
    ) -> DocumentImageAsset:
        if not content:
            raise HTTPException(status_code=422, detail="图片内容不能为空")
        if len(content) > settings.FILE_MAX_SIZE_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"图片不能超过 {settings.FILE_MAX_SIZE_MB} MB")
        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
            with Image.open(BytesIO(content)) as image:
                width, height = image.width, image.height
                fmt = (image.format or Path(filename or "").suffix.lstrip(".") or "png").lower()
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(status_code=422, detail="图片损坏或格式不受支持") from exc
        if fmt == "jpg":
            fmt = "jpeg"
        if fmt not in {"png", "jpeg", "webp"}:
            fmt = "png"
        document = await self._ensure_document(
            db,
            user=user,
            content=content,
            filename=filename,
            fmt=fmt,
            content_type=content_type,
            workshop_id=workshop_id,
            document_id=document_id,
        )
        existing_index = (
            await db.scalar(
                select(DocumentImageAsset.image_index)
                .where(DocumentImageAsset.document_id == document.id, DocumentImageAsset.page_number == source_page_index)
                .order_by(DocumentImageAsset.image_index.desc())
                .limit(1)
            )
        ) or 0
        asset_id = str(uuid4())
        ext = "jpg" if fmt == "jpeg" else fmt
        raw_key = f"documents/{document.id}/assets/{asset_id}/raw.{ext}"
        context_key = f"documents/{document.id}/assets/{asset_id}/context.{ext}"
        thumbnail_key = f"documents/{document.id}/assets/{asset_id}/thumbnail.jpg"
        await put_object(raw_key, content, f"image/{fmt}")
        await put_object(context_key, content, f"image/{fmt}")
        thumbnail = self._thumbnail(content)
        await put_object(thumbnail_key, thumbnail, "image/jpeg")
        asset = DocumentImageAsset(
            id=asset_id,
            tenant_id=user.tenant_id,
            document_id=document.id,
            page_number=source_page_index,
            image_index=existing_index + 1,
            extraction_method="MANUAL_UPLOAD",
            section_title=Path(filename or "图片资料").stem[:500],
            nearby_text=None,
            bbox_pdf="[0, 0, 1, 1]",
            raw_object_key=raw_key,
            context_object_key=context_key,
            thumbnail_object_key=thumbnail_key,
            width=width,
            height=height,
            sha256=hashlib.sha256(content).hexdigest(),
            perceptual_hash=perceptual_hash(content),
            detection_confidence=1.0,
            quality_score=1.0,
            visual_summary=(visual_summary or "").strip() or None,
            review_status="APPROVED",
            reviewed_by=user.id,
            reviewed_at=datetime.now(UTC),
            model_metadata=json_dumps({"upload": {"filename": filename, "content_type": content_type}}),
        )
        db.add(asset)
        await db.flush()
        await db.refresh(asset)
        return asset

    async def _ensure_document(
        self,
        db: AsyncSession,
        *,
        user: User,
        content: bytes,
        filename: str | None,
        fmt: str,
        content_type: str | None,
        workshop_id: str | None,
        document_id: str | None,
    ) -> Document:
        if document_id:
            document = await db.scalar(
                select(Document).where(
                    Document.id == document_id,
                    Document.tenant_id == user.tenant_id,
                    Document.deleted_at.is_(None),
                )
            )
            if document is None:
                raise HTTPException(status_code=404, detail="来源文档不存在")
            return document
        if workshop_id:
            from app.core.deps import ensure_workshop_access

            ensure_workshop_access(user, workshop_id)
        else:
            workshop_id = user.workshop_id
        storage_key = f"image-question/{user.tenant_id}/{workshop_id or 'global'}/{uuid4()}.{fmt}"
        await put_object(storage_key, content, content_type or f"image/{fmt}")
        title = Path(filename or "图片题资料").stem[:500] or "图片题资料"
        document = Document(
            tenant_id=user.tenant_id,
            workshop_id=workshop_id,
            title=title,
            file_type=fmt,
            file_size=len(content),
            file_hash=hashlib.sha256(content).hexdigest(),
            original_filename=filename or f"image.{fmt}",
            storage_key=storage_key,
            status="PARSED",
            page_count=1,
            created_by=user.id,
        )
        db.add(document)
        await db.flush()
        db.add(
            DocumentVersion(
                tenant_id=user.tenant_id,
                document_id=document.id,
                version_number=1,
                storage_key=storage_key,
                file_hash=document.file_hash,
                page_count=1,
                parsed_status="parsed",
            )
        )
        await db.flush()
        return document

    def _thumbnail(self, content: bytes) -> bytes:
        with Image.open(BytesIO(content)) as image:
            image.thumbnail((360, 360), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.convert("RGB").save(output, format="JPEG", quality=85, optimize=True)
            return output.getvalue()

    async def update_visual_summary(self, db: AsyncSession, *, asset: DocumentImageAsset, visual_summary: str) -> DocumentImageAsset:
        asset.visual_summary = visual_summary.strip()[:4000]
        await db.flush()
        await db.refresh(asset)
        return asset

    async def generate_candidates(
        self,
        db: AsyncSession,
        *,
        user: User,
        media_asset_id: str,
        media_region_id: str | None,
        source_document_id: str | None,
        standard_text: str,
        visual_summary: str | None,
        count: int,
        difficulty: str,
        workshop_id: str | None = None,
        option_count: int = 2,
        target_answer_keys: list[str] | None = None,
    ) -> list[GeneratedQuestionCandidate]:
        if option_count != 2:
            raise HTTPException(status_code=422, detail="图片选择题当前只支持 A/B 二选一")
        asset = await self._get_asset(db, user, media_asset_id)
        document = await db.get(Document, asset.document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="图片来源文档不存在")
        from app.core.deps import ensure_workshop_access

        ensure_workshop_access(user, document.workshop_id)
        fact_card = await self.fact_builder.build(
            db,
            asset=asset,
            media_region_id=media_region_id,
            standard_text=standard_text,
            visual_summary=visual_summary,
        )
        if visual_summary and visual_summary.strip() and visual_summary.strip() != (asset.visual_summary or "").strip():
            asset.visual_summary = visual_summary.strip()
        task = QuestionGenerationTask(
            tenant_id=user.tenant_id,
            workshop_id=workshop_id or document.workshop_id or user.workshop_id,
            course_id=document.course_id,
            document_ids=json_dumps([source_document_id or document.id]),
            generation_scope="IMAGE_CANDIDATE",
            status="PROCESSING",
            progress=20,
            stage="image_candidate_generation",
            config=json_dumps(
                {
                    "mediaAssetId": media_asset_id,
                    "mediaRegionId": media_region_id,
                    "sourceDocumentId": source_document_id or document.id,
                    "difficulty": difficulty,
                    "optionCount": option_count,
                    "targetAnswerKeys": target_answer_keys or [],
                    "promptVersion": IMAGE_CANDIDATE_PROMPT_VERSION,
                }
            ),
            question_type=IMAGE_SINGLE_CHOICE,
            count=count,
            difficulty_min={"EASY": 0.3, "MEDIUM": 0.5, "HARD": 0.8}.get(difficulty.upper(), 0.5),
            difficulty_max={"EASY": 0.3, "MEDIUM": 0.5, "HARD": 0.8}.get(difficulty.upper(), 0.5),
            created_by=user.id,
        )
        db.add(task)
        await db.flush()
        payloads, metadata = await self.generator.generate(
            db,
            asset=asset,
            fact_card=fact_card,
            count=count,
            difficulty=difficulty,
            option_count=option_count,
            target_answer_keys=target_answer_keys,
        )
        created: list[GeneratedQuestionCandidate] = []
        for index, raw_payload in enumerate(payloads[:count]):
            normalized = self.validator.normalize_payload(raw_payload, fallback_difficulty=difficulty)
            validation = self.validator.validate(normalized, media_asset_id=asset.id)
            candidate = GeneratedQuestionCandidate(
                tenant_id=user.tenant_id,
                generation_task_id=task.id,
                source_document_id=source_document_id or document.id,
                question_type=IMAGE_SINGLE_CHOICE,
                stem=normalized["stem"],
                options=json_dumps(normalized["options"]),
                correct_answers=json_dumps(normalized["correct_answers"]),
                status="PENDING_REVIEW" if validation["passed"] else "FAILED",
                validation_status="PASSED" if validation["passed"] else "FAILED",
                validation_result=json_dumps(
                    {
                        "passed": validation["passed"],
                        "validatedAt": datetime.now(UTC).isoformat(),
                        "hardValidation": validation,
                        "semanticValidation": {"passed": validation["passed"], "issues": []},
                    }
                ),
                generation_attempts=1,
                knowledge_point_ids="[]",
                source_evidence=json_dumps(
                    [
                        {
                            "type": "IMAGE_STANDARD",
                            "mediaAssetId": asset.id,
                            "mediaRegionId": media_region_id,
                            "sourceDocumentId": source_document_id or document.id,
                            "sourceText": normalized["standard_evidence"],
                            "visualEvidence": normalized["visual_evidence"],
                        }
                    ]
                ),
                generation_prompt_version=IMAGE_CANDIDATE_PROMPT_VERSION,
                review_prompt_version=IMAGE_VALIDATOR_VERSION,
                model_metadata=json_dumps({**metadata, "factCard": fact_card.to_prompt_dict(), "analysis": normalized["analysis"]}),
                generated_at=datetime.now(UTC),
                validated_at=datetime.now(UTC),
                created_by=user.id,
            )
            candidate.content_hash = compute_candidate_content_hash(candidate)
            if validation["passed"]:
                candidate.validated_content_hash = candidate.content_hash
            db.add(candidate)
            await db.flush()
            db.add(
                QuestionCandidateMediaLink(
                    tenant_id=user.tenant_id,
                    question_candidate_id=candidate.id,
                    image_asset_id=asset.id,
                    image_region_id=media_region_id,
                    relation_type="MAIN_IMAGE",
                    visual_evidence=normalized["visual_evidence"],
                    standard_evidence=normalized["standard_evidence"],
                )
            )
            created.append(candidate)
            if index + 1 >= count:
                break
        task.total_candidate_count = len(created)
        task.passed_candidate_count = sum(1 for item in created if item.validation_status == "PASSED")
        task.failed_candidate_count = sum(1 for item in created if item.validation_status == "FAILED")
        task.generated_count = task.total_candidate_count
        task.accepted_count = task.passed_candidate_count
        task.status = "PENDING_REVIEW" if created else "FAILED"
        task.progress = 100
        task.stage = "pending_manual_review" if created else "image_candidate_generation_failed"
        task.model_used = metadata.get("model")
        task.prompt_version = IMAGE_CANDIDATE_PROMPT_VERSION
        await db.flush()
        for candidate in created:
            await db.refresh(candidate)
        return created

    async def _get_asset(self, db: AsyncSession, user: User, asset_id: str) -> DocumentImageAsset:
        asset = await db.scalar(
            select(DocumentImageAsset).where(
                DocumentImageAsset.id == asset_id,
                DocumentImageAsset.tenant_id == user.tenant_id,
                DocumentImageAsset.deleted_at.is_(None),
            )
        )
        if asset is None:
            raise HTTPException(status_code=404, detail="图片资源不存在")
        if asset.review_status not in {"APPROVED", "PENDING"}:
            raise HTTPException(status_code=409, detail="图片资源不可用于出题")
        return asset


async def candidate_media_links_out(db: AsyncSession, candidate_id: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(QuestionCandidateMediaLink, DocumentImageAsset)
            .join(DocumentImageAsset, DocumentImageAsset.id == QuestionCandidateMediaLink.image_asset_id)
            .where(QuestionCandidateMediaLink.question_candidate_id == candidate_id)
            .order_by(QuestionCandidateMediaLink.created_at.asc())
        )
    ).all()
    return [
        {
            "id": link.id,
            "mediaAssetId": link.image_asset_id,
            "mediaRegionId": link.image_region_id,
            "imageUrl": await presigned_get_object(asset.raw_object_key),
            "thumbnailUrl": await presigned_get_object(asset.thumbnail_object_key),
            "relationType": link.relation_type,
            "visualEvidence": link.visual_evidence,
            "standardEvidence": link.standard_evidence,
            "sourcePageIndex": asset.page_number,
            "visualSummary": asset.visual_summary,
        }
        for link, asset in rows
    ]


async def image_asset_out(asset: DocumentImageAsset) -> dict[str, Any]:
    return {
        "mediaAssetId": asset.id,
        "id": asset.id,
        "sourceDocumentId": asset.document_id,
        "sourcePageIndex": asset.page_number,
        "assetType": asset.extraction_method,
        "width": asset.width,
        "height": asset.height,
        "sha256Hash": asset.sha256,
        "qualityScore": asset.quality_score,
        "ocrText": asset.ocr_text,
        "visualSummary": asset.visual_summary,
        "url": await presigned_get_object(asset.raw_object_key),
        "thumbnailUrl": await presigned_get_object(asset.thumbnail_object_key),
        "createdAt": asset.created_at,
        "updatedAt": asset.updated_at,
    }
