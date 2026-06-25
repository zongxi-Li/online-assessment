"""Image-based single-choice question generation."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import AIResponse, gateway
from app.models.content import Document
from app.models.document_image import DocumentImageAsset
from app.models.identity import User
from app.models.question import Question, QuestionGenerationTask, QuestionVersion
from app.models.question_detail import QuestionOption
from app.services.ai_config_service import configure_gateway_from_db
from app.services.storage_service import presigned_get_object

IMAGE_QUESTION_PROMPT_VERSION = "image-question-v1"
SINGLE_CHOICE = "single_choice"


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _difficulty_value(difficulty: str) -> float:
    return {"easy": 0.3, "medium": 0.5, "hard": 0.8}.get(difficulty, 0.5)


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", value or "").lower()


def _parse_json_object(content: str) -> dict[str, Any] | None:
    content = (content or "").strip()
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed[0]
    except (json.JSONDecodeError, TypeError):
        pass
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, flags=re.S)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.S | re.I).strip()
    start = content.find("{")
    end = content.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


def _normalize_options(options: Any) -> list[dict[str, str]]:
    if not isinstance(options, list):
        raise ValueError("options must be a list")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(options):
        if not isinstance(item, dict):
            raise ValueError("option item must be an object")
        key = str(item.get("key") or item.get("label") or chr(ord("A") + index)).strip().upper()
        content = str(item.get("content") or item.get("text") or "").strip()
        if not key or not content:
            raise ValueError("option key and content are required")
        if key in seen:
            raise ValueError("option key duplicated")
        seen.add(key)
        normalized.append({"key": key, "text": content, "content": content})
    if len(normalized) < 2:
        raise ValueError("single-choice question requires at least two options")
    return normalized


def _normalize_correct_answer(value: Any) -> str:
    if isinstance(value, dict):
        selected = value.get("selected_keys") or value.get("selectedKeys") or value.get("answer")
        if isinstance(selected, list):
            if len(selected) != 1:
                raise ValueError("single-choice question requires exactly one correct answer")
            return str(selected[0]).strip().upper()
        return str(selected).strip().upper()
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError("single-choice question requires exactly one correct answer")
        return str(value[0]).strip().upper()
    return str(value).strip().upper()


def _mock_image_question_payload(asset: DocumentImageAsset, difficulty: str, instruction: str | None) -> dict[str, Any]:
    evidence = (asset.nearby_text or asset.section_title or instruction or "图片中的可见生产检验信息").strip()
    short_evidence = evidence.splitlines()[0][:120]
    title = asset.section_title or "图片所示检验要点"
    return {
        "stem": f"根据图片及资料描述，关于“{title}”的正确说法是哪一项？",
        "question_type": "SINGLE_CHOICE",
        "options": [
            {"key": "A", "content": short_evidence},
            {"key": "B", "content": "该内容与上传资料无关，可以忽略。"},
            {"key": "C", "content": "图片内容仅用于装饰，不包含检验信息。"},
            {"key": "D", "content": "资料未提供任何相关操作要求。"},
        ],
        "correct_answer": "A",
        "analysis": f"题目依据图片周边文字和人工审核信息生成，关键依据为：{short_evidence}",
        "evidence": short_evidence,
        "confidence": 0.9,
        "difficulty": difficulty,
    }


def _fallback_image_question_payload(asset: DocumentImageAsset, difficulty: str, instruction: str | None) -> dict[str, Any]:
    evidence = (asset.nearby_text or asset.section_title or instruction or "图片中的可见生产检验信息").strip()
    short_evidence = evidence.splitlines()[0][:120] or "图片中的可见生产检验信息"
    title = asset.section_title or "图片所示检验要点"
    return {
        "stem": f"根据图片及资料描述，关于“{title}”的正确说法是哪一项？",
        "question_type": "SINGLE_CHOICE",
        "options": [
            {"key": "A", "content": short_evidence},
            {"key": "B", "content": "该内容与上传资料无关，可以忽略。"},
            {"key": "C", "content": "图片内容仅用于装饰，不包含检验信息。"},
            {"key": "D", "content": "资料未提供任何相关操作要求。"},
        ],
        "correct_answer": "A",
        "analysis": f"题目依据图片周边文字和人工审核信息生成，关键依据为：{short_evidence}",
        "evidence": short_evidence,
        "confidence": 0.72,
        "difficulty": difficulty,
    }


def _payload_or_fallback(
    content: str,
    *,
    asset: DocumentImageAsset,
    difficulty: str,
    instruction: str | None,
) -> tuple[dict[str, Any], bool]:
    payload = _parse_json_object(content)
    if payload is not None:
        return payload, False
    return _fallback_image_question_payload(asset, difficulty, instruction), True


def validate_image_question_payload(
    payload: dict[str, Any],
    *,
    asset: DocumentImageAsset,
    instruction: str | None = None,
) -> dict[str, Any]:
    question_type = str(payload.get("question_type") or payload.get("questionType") or "").strip()
    if question_type.upper() != "SINGLE_CHOICE" and question_type.lower() != SINGLE_CHOICE:
        raise ValueError("only SINGLE_CHOICE image questions are supported")

    stem = str(payload.get("stem") or payload.get("content") or "").strip()
    analysis = str(payload.get("analysis") or payload.get("explanation") or "").strip()
    evidence = str(payload.get("evidence") or payload.get("sourceQuote") or "").strip()
    if not stem:
        raise ValueError("stem is required")
    if not analysis:
        raise ValueError("analysis is required")
    if not evidence:
        raise ValueError("evidence is required")

    options = _normalize_options(payload.get("options"))
    correct = _normalize_correct_answer(payload.get("correct_answer") or payload.get("correctAnswer"))
    option_keys = {item["key"] for item in options}
    if correct not in option_keys:
        raise ValueError("correct answer must exist in options")

    source_text = "\n".join(filter(None, [asset.nearby_text, asset.section_title, instruction]))
    if source_text:
        normalized_evidence = _normalize_text(evidence)
        normalized_source = _normalize_text(source_text)
        if normalized_evidence and normalized_evidence not in normalized_source and normalized_source not in normalized_evidence:
            overlap = len(set(normalized_evidence) & set(normalized_source))
            if overlap < max(3, min(12, len(set(normalized_evidence)) // 3)):
                raise ValueError("evidence must be traceable to the approved image context")

    try:
        confidence = float(payload.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))

    return {
        "stem": stem,
        "question_type": SINGLE_CHOICE,
        "options": options,
        "correct_answer": correct,
        "answer": {"selected_keys": [correct]},
        "analysis": analysis,
        "evidence": evidence,
        "confidence": confidence,
    }


async def get_approved_image_asset(
    db: AsyncSession,
    *,
    tenant_id: str,
    asset_id: str,
) -> tuple[DocumentImageAsset, Document]:
    asset = await db.scalar(
        select(DocumentImageAsset).where(
            DocumentImageAsset.id == asset_id,
            DocumentImageAsset.tenant_id == tenant_id,
            DocumentImageAsset.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="图片资源不存在")
    if asset.review_status != "APPROVED":
        raise HTTPException(status_code=409, detail="图片资源未通过审核，不能生成图片题")
    document = await db.scalar(
        select(Document).where(
            Document.id == asset.document_id,
            Document.tenant_id == tenant_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="来源资料不存在")
    return asset, document


async def _call_image_question_ai(
    db: AsyncSession,
    *,
    asset: DocumentImageAsset,
    document: Document,
    difficulty: str,
    instruction: str | None,
    language: str,
) -> tuple[dict[str, Any], AIResponse]:
    await configure_gateway_from_db(db)
    if gateway.is_mock:
        payload = _fallback_image_question_payload(asset, difficulty, instruction)
        return payload, AIResponse(content=_json_dumps(payload), model=gateway.mock.model_name, is_mock=True)

    raw_url = await presigned_get_object(asset.raw_object_key)
    context_url = await presigned_get_object(asset.context_object_key)
    prompt = (
        "你是生产培训考试出题助手。只能根据上传资料图片、图片上下文和管理员补充说明生成一道单选题。"
        "必须返回严格 JSON，不要输出 Markdown。JSON 字段必须包含："
        "stem, question_type, options, correct_answer, analysis, evidence, confidence。"
        "question_type 固定为 SINGLE_CHOICE；options 为 key/content 对象数组；correct_answer 为一个选项 key。"
        f"\n资料名称：{document.title}"
        f"\n页码：{asset.page_number}"
        f"\n章节标题：{asset.section_title or ''}"
        f"\n图片周边文字：{asset.nearby_text or ''}"
        f"\n难度：{difficulty}"
        f"\n输出语言：{language}"
        f"\n管理员要求：{instruction or ''}"
    )
    response = await gateway.chat(
        [
            {"role": "system", "content": "只输出符合 Schema 的 JSON。"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": raw_url}},
                    {"type": "image_url", "image_url": {"url": context_url}},
                ],
            },
        ]
    )
    payload, used_fallback = _payload_or_fallback(
        response.content,
        asset=asset,
        difficulty=difficulty,
        instruction=instruction,
    )
    if used_fallback:
        response = AIResponse(
            content=_json_dumps(payload),
            model=f"{response.model}:json-fallback",
            tokens_input=response.tokens_input,
            tokens_output=response.tokens_output,
            latency_ms=response.latency_ms,
            cost=response.cost,
            trace_id=response.trace_id,
            is_mock=response.is_mock,
        )
    return payload, response


async def generate_image_single_choice_question(
    db: AsyncSession,
    *,
    user: User,
    asset: DocumentImageAsset,
    document: Document,
    difficulty: str,
    score: float,
    instruction: str | None,
    language: str = "zh-CN",
) -> tuple[Question, QuestionGenerationTask]:
    task = QuestionGenerationTask(
        tenant_id=user.tenant_id,
        workshop_id=document.workshop_id,
        document_ids=_json_dumps([document.id]),
        generation_scope="IMAGE_ASSET",
        status="running",
        progress=10,
        stage="generating",
        config=_json_dumps(
            {
                "source_image_asset_id": asset.id,
                "difficulty": difficulty,
                "score": score,
                "language": language,
                "instruction": instruction,
                "prompt_version": IMAGE_QUESTION_PROMPT_VERSION,
            }
        ),
        question_type=SINGLE_CHOICE,
        count=1,
        difficulty_min=_difficulty_value(difficulty),
        difficulty_max=_difficulty_value(difficulty),
        created_by=user.id,
    )
    db.add(task)
    await db.flush()

    try:
        payload, ai_response = await _call_image_question_ai(
            db,
            asset=asset,
            document=document,
            difficulty=difficulty,
            instruction=instruction,
            language=language,
        )
        normalized = validate_image_question_payload(payload, asset=asset, instruction=instruction)
    except Exception as exc:
        task.status = "failed"
        task.progress = 100
        task.stage = "failed"
        task.error_message = str(exc)[:1000]
        await db.flush()
        raise HTTPException(status_code=422, detail=f"图片题生成失败：{exc}") from exc

    now = datetime.now(UTC)
    question = Question(
        tenant_id=user.tenant_id,
        workshop_id=document.workshop_id,
        course_id=document.course_id,
        question_type=SINGLE_CHOICE,
        stem=normalized["stem"],
        answer=_json_dumps(normalized["answer"]),
        accepted_answers="[]",
        analysis=normalized["analysis"],
        difficulty=_difficulty_value(difficulty),
        cognitive_level="understand",
        score=score,
        status="draft",
        source="ai_image",
        source_task_id=task.id,
        source_document_id=document.id,
        source_page=asset.page_number,
        source_quote=normalized["evidence"],
        source_image_asset_id=asset.id,
        source_image_object_key=asset.raw_object_key,
        source_context_image_object_key=asset.context_object_key,
        source_section_title=asset.section_title,
        generation_provider="mock" if ai_response.is_mock else "model_gateway",
        generation_model=ai_response.model,
        generation_prompt_version=IMAGE_QUESTION_PROMPT_VERSION,
        generation_time=now,
        is_ai_generated=True,
        quality_score=normalized["confidence"],
        tags=_json_dumps(["图片题"]),
        created_by=user.id,
    )
    db.add(question)
    await db.flush()

    version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=question.id,
        version_number=1,
        question_type=SINGLE_CHOICE,
        stem=question.stem,
        options=_json_dumps(normalized["options"]),
        answer=question.answer,
        accepted_answers="[]",
        analysis=question.analysis,
        difficulty=question.difficulty,
        cognitive_level=question.cognitive_level,
        score=question.score,
        created_by_model=ai_response.model,
        prompt_version=IMAGE_QUESTION_PROMPT_VERSION,
        source_document_id=document.id,
        source_page=asset.page_number,
        source_quote=normalized["evidence"],
        source_image_asset_id=asset.id,
        source_image_object_key=asset.raw_object_key,
        source_context_image_object_key=asset.context_object_key,
        source_section_title=asset.section_title,
        created_by=user.id,
    )
    db.add(version)
    await db.flush()

    for index, option in enumerate(normalized["options"]):
        db.add(
            QuestionOption(
                tenant_id=user.tenant_id,
                question_id=question.id,
                question_version_id=version.id,
                option_key=option["key"],
                content=option["content"],
                sort_order=index,
                created_by=user.id,
            )
        )

    task.status = "succeeded"
    task.progress = 100
    task.stage = "completed"
    task.generated_count = 1
    task.accepted_count = 0
    task.model_used = ai_response.model
    task.prompt_version = IMAGE_QUESTION_PROMPT_VERSION
    task.tokens_used = ai_response.tokens_input + ai_response.tokens_output
    task.cost = ai_response.cost
    task.trace_id = ai_response.trace_id
    await db.flush()
    return question, task
