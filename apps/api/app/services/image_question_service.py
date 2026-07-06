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
from app.services.standard_option_service import OptionHardValidator, visible_length
from app.services.storage_service import presigned_get_object

IMAGE_QUESTION_PROMPT_VERSION = "image-question-v2"
SINGLE_CHOICE = "single_choice"
IMAGE_OPTION_MAX_LENGTH = 20
GENERIC_BAD_OPTION_PHRASES = (
    "资料无关",
    "可以忽略",
    "仅用于装饰",
    "不包含检验信息",
    "未提供任何相关",
    "没有相关操作要求",
    "图片中的可见生产检验信息",
)

DEFAULT_IMAGE_QUESTION_PROMPT = """你是生产车间培训考试命题员。请只依据上传资料图片、图片上下文文字和人工审核说明生成一道图片单选题。

命题要求：
1. 题目必须考察真实生产检验动作、部位、判定标准、注意事项或异常处理。
2. 不要生成“资料无关”“可以忽略”“仅用于装饰”“未提供要求”等泛化选项。
3. 每个错误选项都必须像真实但错误的现场做法，例如错误部位、错误顺序、错误处理方式、漏检项目或错误判定标准。
4. 选项不得以资料编号开头，例如“2.”、“3.1”、“A.”这类编号必须去除。
5. 每个选项必须短小，图片题选项不得超过 20 个中文字符。
6. 禁止复制标准原文长句作为选项；标准原文只能进入解析或依据字段。
7. 四个选项必须同质；如果标准要求较长，必须压缩为短标签。
8. 同一图片后续可能生成多题，本题应尽量选择一个明确角度，避免笼统提问“图片中的信息是什么”。
9. 只返回 JSON，不要输出 Markdown。

JSON Schema：
{
  "stem": "题干",
  "question_type": "SINGLE_CHOICE",
  "options": [{"key":"A","content":"选项内容"}],
  "correct_answer": "A",
  "analysis": "解析",
  "evidence": "来自图片上下文或审核说明的依据原文",
  "confidence": 0.0
}
"""


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _difficulty_value(difficulty: str) -> float:
    return {"easy": 0.3, "medium": 0.5, "hard": 0.8}.get(difficulty, 0.5)


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", value or "").lower()


def _strip_source_marker(value: str) -> str:
    text = re.sub(r"^\s*[A-Z][、.．)]\s*", "", value.strip(), flags=re.I)
    # Strip list/section markers such as "2.xxx", "2、xxx", "2.1 xxx".
    text = re.sub(r"^\s*\d+(?:\.\d+)*[、.．)]\s*(?=[^\d\s])", "", text)
    text = re.sub(r"^\s*\d+(?:\.\d+)+\s+(?=\S)", "", text)
    return text.strip()


def _clean_option_content(value: str) -> str:
    text = _strip_source_marker(str(value or ""))
    text = re.sub(r"\s+", " ", text).strip(" ，,。；;")
    return text


def _trim_visible_text(value: str, max_length: int = IMAGE_OPTION_MAX_LENGTH) -> str:
    text = str(value or "")
    while visible_length(text) > max_length and text:
        text = text[:-1].rstrip(" ，,。；;、")
    return text


def _is_generic_bad_option(value: str) -> bool:
    normalized = _normalize_text(value)
    return any(_normalize_text(phrase) in normalized for phrase in GENERIC_BAD_OPTION_PHRASES)


def _split_context_units(value: str) -> list[str]:
    text = _clean_option_content(value)
    parts = [
        _clean_option_content(item)
        for item in re.split(r"[。；;\n]+", text)
        if _clean_option_content(item)
    ]
    if not parts:
        parts = [text] if text else []
    return parts


def _evidence_text(asset: DocumentImageAsset, instruction: str | None) -> str:
    return "\n".join(
        item.strip()
        for item in [asset.nearby_text, asset.section_title, instruction]
        if item and item.strip()
    )


def _primary_evidence(asset: DocumentImageAsset, instruction: str | None) -> str:
    context = _evidence_text(asset, instruction)
    units = _split_context_units(context)
    preferred_words = ("检验", "检查", "确认", "动作", "要求", "功能", "受力", "部件", "外观", "缝位", "跳针")
    for unit in units:
        if any(word in unit for word in preferred_words) and len(unit) >= 6:
            return unit[:120]
    return (units[0] if units else "图片中标注的生产检验要求")[:120]


def _plausible_distractors(correct_text: str) -> list[str]:
    correct = _clean_option_content(correct_text)
    candidates: list[str] = []
    if "一圈" in correct or "全周" in correct:
        candidates.append("只需抽查局部缝位，未见明显异常即可放行")
    if "不跳针" in correct:
        candidates.append("允许轻微跳针，后续工序再统一处理")
    if "无线头" in correct or "线头" in correct:
        candidates.append("线头可保留到包装前再统一修剪")
    if "功能" in correct:
        candidates.append("只核对外观颜色，不需要确认功能状态")
    if "受力" in correct:
        candidates.append("只确认外观件，受力部位无需单独检查")
    if "外观" in correct:
        candidates.append("外观异常可先流转，复检时再统一记录")
    candidates.extend(
        [
            "未确认即流转",
            "异常后补记录",
            "只按经验判断",
        ]
    )
    output: list[str] = []
    seen = {_normalize_text(correct)}
    for candidate in candidates:
        normalized = _normalize_text(candidate)
        if normalized and normalized not in seen:
            seen.add(normalized)
            output.append(candidate)
    return output


def _repair_image_options(
    options: list[dict[str, str]],
    correct_key: str,
    *,
    asset: DocumentImageAsset,
    instruction: str | None,
) -> list[dict[str, str]]:
    fallback_correct = _primary_evidence(asset, instruction)
    by_key = {item["key"]: item for item in options}
    correct_option = by_key.get(correct_key)
    if correct_option is None:
        raise ValueError("correct answer must exist in options")
    if _is_generic_bad_option(correct_option["content"]) or len(correct_option["content"]) < 6:
        correct_option["text"] = fallback_correct
        correct_option["content"] = fallback_correct

    distractors = iter(_plausible_distractors(correct_option["content"]))
    seen = {_normalize_text(correct_option["content"])}
    repaired: list[dict[str, str]] = []
    for option in options:
        content = _clean_option_content(option["content"])
        normalized = _normalize_text(content)
        if option["key"] != correct_key and (
            not content
            or _is_generic_bad_option(content)
            or normalized in seen
            or normalized == _normalize_text(correct_option["content"])
        ):
            content = next(distractors, "只按经验判断")
            normalized = _normalize_text(content)
        seen.add(normalized)
        repaired.append({"key": option["key"], "text": content, "content": content})

    while len(repaired) < 4:
        key = chr(ord("A") + len(repaired))
        content = next(distractors, f"漏检第{len(repaired)}项")
        repaired.append({"key": key, "text": content, "content": content})
    return repaired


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
        content = _trim_visible_text(_clean_option_content(str(item.get("content") or item.get("text") or "")))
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


def _fallback_image_question_payload(asset: DocumentImageAsset, difficulty: str, instruction: str | None) -> dict[str, Any]:
    evidence = _primary_evidence(asset, instruction)
    title = _clean_option_content(asset.section_title or "图片所示检验要求")
    distractors = _plausible_distractors(evidence)
    return {
        "stem": f"根据图片及资料说明，关于“{title}”的正确检验要求是哪一项？",
        "question_type": "SINGLE_CHOICE",
        "options": [
            {"key": "A", "content": evidence},
            {"key": "B", "content": distractors[0]},
            {"key": "C", "content": distractors[1]},
            {"key": "D", "content": distractors[2]},
        ],
        "correct_answer": "A",
        "analysis": f"本题依据图片周边文字或人工审核说明生成，关键依据为：{evidence}",
        "evidence": evidence,
        "confidence": 0.72,
        "difficulty": difficulty,
    }


def _mock_image_question_payload(asset: DocumentImageAsset, difficulty: str, instruction: str | None) -> dict[str, Any]:
    payload = _fallback_image_question_payload(asset, difficulty, instruction)
    payload["confidence"] = 0.9
    return payload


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
    evidence = _clean_option_content(str(payload.get("evidence") or payload.get("sourceQuote") or ""))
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
    options = _repair_image_options(options, correct, asset=asset, instruction=instruction)
    option_issues = [
        issue
        for issue in OptionHardValidator.validate_options(options, max_length=IMAGE_OPTION_MAX_LENGTH, field="options")
        if issue.get("code") != "REJECTED_OPTION_NOT_ATOMIC"
    ]
    if option_issues:
        raise ValueError(option_issues[0]["code"])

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
        f"{DEFAULT_IMAGE_QUESTION_PROMPT}\n"
        f"资料名称：{document.title}\n"
        f"页码：{asset.page_number}\n"
        f"章节标题：{asset.section_title or ''}\n"
        f"图片周边文字：{asset.nearby_text or ''}\n"
        f"难度：{difficulty}\n"
        f"输出语言：{language}\n"
        f"管理员补充要求：{instruction or ''}\n"
    )
    response = await gateway.chat(
        [
            {"role": "system", "content": "只输出符合 Schema 的 JSON，不要输出解释性文字。"},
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
        status="PROCESSING",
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
        task.status = "FAILED"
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
        source="LEGACY_AI",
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

    version_options = [
        {**option, "is_correct": option["key"] == normalized["correct_answer"]}
        for option in normalized["options"]
    ]
    version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=question.id,
        version_number=1,
        question_type=SINGLE_CHOICE,
        stem=question.stem,
        options=_json_dumps(version_options),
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

    for index, option in enumerate(version_options):
        db.add(
            QuestionOption(
                tenant_id=user.tenant_id,
                question_id=question.id,
                question_version_id=version.id,
                option_key=option["key"],
                content=option["content"],
                sort_order=index,
                is_correct=option["is_correct"],
                created_by=user.id,
            )
        )

    task.status = "COMPLETED"
    task.progress = 100
    task.stage = "completed"
    task.generated_count = 1
    task.accepted_count = 0
    task.total_candidate_count = 1
    task.passed_candidate_count = 0
    task.failed_candidate_count = 0
    task.model_used = ai_response.model
    task.prompt_version = IMAGE_QUESTION_PROMPT_VERSION
    task.tokens_used = ai_response.tokens_input + ai_response.tokens_output
    task.cost = ai_response.cost
    task.trace_id = ai_response.trace_id
    await db.flush()
    return question, task
