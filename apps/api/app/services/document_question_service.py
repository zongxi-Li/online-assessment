"""Source-grounded structured question generation and validation."""

import json
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import gateway
from app.models.content import Document
from app.models.identity import User
from app.models.operations import PaperQuestion, PaperVersion
from app.models.paper import Paper
from app.models.question import Question, QuestionGenerationTask, QuestionVersion
from app.models.question_detail import QuestionAcceptedAnswer, QuestionOption
from app.models.training import DocumentChunk
from app.schemas.workshop_training import DocumentQuestionGeneration, QuestionTypeConfig

DIFFICULTY = {"easy": 0.3, "medium": 0.5, "hard": 0.8}


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


async def _current_options(db: AsyncSession, question: Question, version: QuestionVersion | None) -> list[dict]:
    rows = (
        await db.execute(
            select(QuestionOption)
            .where(QuestionOption.question_id == question.id, QuestionOption.deleted_at.is_(None))
            .order_by(QuestionOption.sort_order)
        )
    ).scalars().all()
    if rows:
        return [{"key": row.option_key, "text": row.content} for row in rows]
    return _json_value(version.options if version else "[]") or []


def _canonical_answer(question_type: str, value: Any) -> dict[str, Any]:
    value = _json_value(value)
    if question_type in {"single_choice", "multiple_choice", "scenario_choice"}:
        if isinstance(value, dict):
            value = value.get("selected_keys", value.get("selectedKeys", value.get("value", [])))
        if isinstance(value, str):
            normalized = unicodedata.normalize("NFKC", value).strip()
            parts = [
                part.strip(" .:：、,，;；")
                for part in re.split(r"[,，、;；/\s]+|和|与|及", normalized)
                if part.strip(" .:：、,，;；")
            ]
            if len(parts) <= 1:
                letters = re.findall(r"(?<![A-Za-z0-9])([A-Z])(?![A-Za-z0-9])", normalized.upper())
                parts = letters or [normalized]
            value = parts
        keys = value if isinstance(value, list) else [value]
        return {"selected_keys": [str(key) for key in keys if key is not None]}
    if question_type == "true_false":
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, str):
            value = value.strip().lower() in {"true", "正确", "对", "1"}
        return {"value": bool(value)}
    if question_type == "fill_blank":
        if isinstance(value, dict):
            value = value.get("blanks", value.get("value", []))
        return {"blanks": value if isinstance(value, list) else [value]}
    if question_type == "ordering":
        if isinstance(value, dict):
            value = value.get("order", value.get("selected_keys", []))
        return {"order": [str(item) for item in value] if isinstance(value, list) else []}
    return {"value": value}


def _normalize_options(options: Any) -> list[dict[str, str]]:
    if not isinstance(options, list):
        return []
    normalized = []
    for index, option in enumerate(options):
        if isinstance(option, dict):
            key = option.get("key") or option.get("id") or chr(65 + index)
            text = option.get("text") or option.get("content") or option.get("value")
        else:
            key, text = chr(65 + index), option
        if text is not None:
            normalized.append({"key": str(key), "text": str(text)})
    return normalized


def _normalized_source_text(text: str) -> str:
    return "".join(
        character.casefold()
        for character in unicodedata.normalize("NFKC", text)
        if not character.isspace()
    )


def _normalized_source_with_offsets(text: str) -> tuple[str, list[int]]:
    normalized_characters: list[str] = []
    offsets: list[int] = []
    for index, character in enumerate(text):
        for normalized in unicodedata.normalize("NFKC", character).casefold():
            if normalized.isspace():
                continue
            normalized_characters.append(normalized)
            offsets.append(index)
    return "".join(normalized_characters), offsets


def _anchor_source_quote(chunk: DocumentChunk, source_quote: str) -> str | None:
    if source_quote in chunk.content:
        return source_quote
    normalized_quote = _normalized_source_text(source_quote)
    if len(normalized_quote) < 8:
        return None
    normalized_content, offsets = _normalized_source_with_offsets(chunk.content)
    normalized_start = normalized_content.find(normalized_quote)
    if normalized_start >= 0:
        original_start = offsets[normalized_start]
        original_end = offsets[normalized_start + len(normalized_quote) - 1] + 1
        return chunk.content[original_start:original_end].strip()
    candidates = [
        match.group().strip()
        for match in re.finditer(r"[^。！？；;\n]{8,}[。！？；;]?", chunk.content)
        if match.group().strip()
    ]
    best = max(
        candidates,
        key=lambda candidate: SequenceMatcher(
            None,
            normalized_quote,
            _normalized_source_text(candidate),
        ).ratio(),
        default=None,
    )
    if best is None:
        return None
    similarity = SequenceMatcher(None, normalized_quote, _normalized_source_text(best)).ratio()
    return best if similarity >= 0.82 else None


def _source_sentences(chunk: DocumentChunk) -> list[str]:
    sentences = [
        match.group().strip()
        for match in re.finditer(r"[^。！？；;\n]{8,}[。！？；;]?", chunk.content)
        if match.group().strip()
    ]
    if sentences:
        return sentences
    content = chunk.content.strip()
    return [content[: min(180, len(content))].strip()] if content else []


def _select_source_fallback(
    source_chunks: list[DocumentChunk],
    *,
    source_page: Any,
    content: Any,
    options: list[dict[str, str]],
    analysis: Any,
) -> tuple[DocumentChunk | None, str | None]:
    try:
        requested_page = int(source_page or 0)
    except (TypeError, ValueError):
        requested_page = 0
    page_chunks = [chunk for chunk in source_chunks if chunk.page_number == requested_page]
    candidates = page_chunks or source_chunks
    query = " ".join(
        [
            str(content or ""),
            str(analysis or ""),
            " ".join(str(option.get("text") or option.get("content") or "") for option in options),
        ]
    )
    normalized_query = _normalized_source_text(query)
    best_chunk: DocumentChunk | None = None
    best_quote: str | None = None
    best_score = -1.0
    for chunk in candidates:
        for sentence in _source_sentences(chunk):
            score = SequenceMatcher(None, normalized_query, _normalized_source_text(sentence)).ratio()
            if score > best_score:
                best_chunk = chunk
                best_quote = sentence
                best_score = score
    return best_chunk, best_quote


def validate_generated_question(
    raw: dict[str, Any], expected_type: str, source_chunks: list[DocumentChunk]
) -> dict[str, Any]:
    question_type = raw.get("questionType") or raw.get("question_type")
    content = raw.get("content") or raw.get("stem")
    options = _normalize_options(raw.get("options", []))
    source_quote = str(raw.get("sourceQuote") or raw.get("source_quote") or "").strip()
    source_page = raw.get("sourcePage") or raw.get("source_page")
    try:
        requested_page = int(source_page or 0)
    except (TypeError, ValueError):
        requested_page = 0
    if question_type != expected_type:
        raise ValueError("题型与请求不一致")
    if not content or len(str(content).strip()) < 4:
        raise ValueError("题干为空或过短")
    matching_chunk = None
    anchored_quote = None
    for chunk in source_chunks:
        if chunk.page_number != requested_page or not source_quote:
            continue
        anchored_quote = _anchor_source_quote(chunk, source_quote)
        if anchored_quote:
            matching_chunk = chunk
            break
    if matching_chunk is None or anchored_quote is None:
        matching_chunk, anchored_quote = _select_source_fallback(
            source_chunks,
            source_page=source_page,
            content=content,
            options=options,
            analysis=raw.get("explanation") or raw.get("analysis"),
        )
    if matching_chunk is None or anchored_quote is None:
        raise ValueError("来源页码或原文片段无法在资料中核验")

    answer = _canonical_answer(expected_type, raw.get("correctAnswer", raw.get("answer")))
    option_keys_list = [option["key"] for option in options]
    if len(option_keys_list) != len(set(option_keys_list)):
        raise ValueError("选项键不能重复")
    option_keys = {option["key"] for option in options}
    if expected_type in {"single_choice", "scenario_choice"}:
        keys = answer["selected_keys"]
        if len(keys) != 1 or keys[0] not in option_keys or len(options) < 2:
            raise ValueError("单选题必须有且只有一个有效答案")
    elif expected_type == "multiple_choice":
        keys = answer["selected_keys"]
        if len(set(keys)) < 2 or len(keys) != len(set(keys)) or not set(keys).issubset(option_keys):
            raise ValueError("多选题至少需要两个有效答案")
    elif expected_type == "true_false":
        raw_answer = raw.get("correctAnswer", raw.get("answer"))
        if isinstance(raw_answer, dict):
            raw_answer = raw_answer.get("value")
        valid_text = {"true", "false", "正确", "错误", "对", "错", "1", "0"}
        if not isinstance(raw_answer, bool) and str(raw_answer).strip().lower() not in valid_text:
            raise ValueError("判断题答案必须为明确的正确或错误")
    elif expected_type == "fill_blank" and not all(str(item).strip() for item in answer["blanks"]):
        raise ValueError("填空题缺少标准答案")
    elif expected_type == "ordering":
        order = answer["order"]
        if len(order) < 2 or len(order) != len(set(order)) or set(order) != option_keys:
            raise ValueError("排序题答案必须完整覆盖全部步骤")

    accepted = raw.get("acceptedAnswers", raw.get("accepted_answers", []))
    if not isinstance(accepted, list):
        accepted = [accepted]
    return {
        "question_type": expected_type,
        "stem": str(content).strip(),
        "options": options,
        "answer": answer,
        "accepted_answers": [str(item) for item in accepted if str(item).strip()],
        "analysis": str(raw.get("explanation") or raw.get("analysis") or "").strip() or None,
        "difficulty": raw.get("difficulty", "medium"),
        "source_quote": anchored_quote,
        "source_page": matching_chunk.page_number,
        "source_document_id": matching_chunk.document_id,
        "source_document_version_id": matching_chunk.document_version_id,
    }


def _mock_from_source(config: QuestionTypeConfig, chunk: DocumentChunk, index: int) -> dict[str, Any]:
    quote = chunk.content[: min(180, len(chunk.content))].strip()
    focus_start = min((index * 17) % max(1, len(quote)), max(0, len(quote) - 1))
    focus = (quote[focus_start : focus_start + 36] or quote[:36]).strip()
    clauses = [part.strip() for part in re.split(r"[。；;\n]", quote) if len(part.strip()) >= 2]
    if not clauses:
        clauses = [quote]
    keys = [chr(65 + i) for i in range(max(2, min(4, len(clauses))))]
    options = [{"key": key, "text": clauses[i % len(clauses)]} for i, key in enumerate(keys)]
    question_type = config.question_type
    if question_type in {"single_choice", "scenario_choice"}:
        options = [
            {"key": "A", "text": clauses[0]},
            {"key": "B", "text": "资料中未出现该表述"},
            {"key": "C", "text": "与资料原文相反"},
        ]
        answer: Any = "A"
        stem = f"根据培训资料中关于“{focus}”的内容，下列哪项与原文一致？"
    elif question_type == "multiple_choice":
        valid = clauses[:2] if len(clauses) >= 2 else [clauses[0], quote]
        options = [
            {"key": "A", "text": valid[0]},
            {"key": "B", "text": valid[1]},
            {"key": "C", "text": "资料中未提及的内容"},
        ]
        answer = ["A", "B"]
        stem = f"根据培训资料中关于“{focus}”的内容，下列哪些表述可由原文直接支持？"
    elif question_type == "true_false":
        options = []
        answer = True
        stem = f"判断以下表述是否与资料一致：{clauses[0]}。"
    elif question_type == "fill_blank":
        answer_text = clauses[0][: min(20, len(clauses[0]))]
        options = []
        answer = [answer_text]
        stem = f"根据资料中“{focus}”附近的原文填写关键内容：______。"
    else:
        steps = clauses[:4]
        if len(steps) < 2:
            middle = max(1, len(quote) // 2)
            steps = [quote[:middle], quote[middle:]]
        options = [{"key": chr(65 + i), "text": step} for i, step in enumerate(steps)]
        answer = [option["key"] for option in options]
        stem = f"按照资料中“{focus}”附近内容的先后顺序排列以下步骤。"
    return {
        "questionType": question_type,
        "content": stem,
        "options": options,
        "correctAnswer": answer,
        "acceptedAnswers": answer if question_type == "fill_blank" else [],
        "explanation": f"答案依据资料第 {chunk.page_number or 1} 页原文。",
        "difficulty": config.difficulty,
        "score": config.score,
        "sourceQuote": quote,
        "sourcePage": chunk.page_number or 1,
    }


def _parse_ai_json(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    value = json.loads(cleaned)
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError("每次只允许返回一道题")
        value = value[0]
    if not isinstance(value, dict):
        raise ValueError("AI 输出不是 JSON 对象")
    return value


def _strict_prompt_suffix(question_type: str) -> str:
    type_rules = {
        "single_choice": 'correctAnswer must be one option key string, for example "A".',
        "scenario_choice": 'correctAnswer must be one option key string, for example "A".',
        "multiple_choice": (
            'correctAnswer must be a JSON array with at least two option keys, for example ["A","B"]. '
            "Do not create a single-answer question. At least two correct options must be directly supported by the source."
        ),
        "true_false": "correctAnswer must be true or false.",
        "fill_blank": 'correctAnswer must be a JSON array of accepted blank answers, for example ["10mm"].',
        "ordering": (
            "options must be ordered steps with keys. correctAnswer must be an array containing every option key "
            'in the correct order, for example ["A","B","C"].'
        ),
    }
    return f"""
Strict JSON requirements:
- questionType must be exactly "{question_type}".
- options must be an array of objects like {{"key":"A","text":"option text"}}.
- {type_rules[question_type]}
- sourceQuote must be an exact consecutive quote copied from the supplied source text.
- sourcePage must be the page number shown in the source marker.
"""


async def _generate_one(config: QuestionTypeConfig, chunks: list[DocumentChunk], index: int) -> dict[str, Any]:
    chunk = chunks[index % len(chunks)]
    if gateway.is_mock:
        return validate_generated_question(_mock_from_source(config, chunk, index), config.question_type, chunks)
    sources = "\n\n".join(
        f"[资料ID={item.document_id};页码={item.page_number}]\n{item.content}" for item in chunks[:8]
    )
    prompt = f"""只能依据以下资料生成一道 {config.question_type} 题，不得使用外部知识。
难度：{config.difficulty}。分值：{config.score}。
返回单个 JSON 对象，字段必须为 questionType, content, options, correctAnswer,
acceptedAnswers, explanation, difficulty, score, sourceQuote, sourcePage。
sourceQuote 必须逐字摘录资料，sourcePage 必须准确。不要返回 Markdown。

资料：
{sources}
"""
    prompt += _strict_prompt_suffix(config.question_type)
    last_error: Exception | None = None
    for _ in range(3):
        response = await gateway.chat(
            [
                {"role": "system", "content": "你是生产培训考试命题器，只能根据给定资料命题。"},
                {"role": "user", "content": prompt},
            ]
        )
        try:
            return validate_generated_question(_parse_ai_json(response.content), config.question_type, chunks)
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = exc
            prompt += f"\n上次输出校验失败：{exc}。请只修正这一道题。"
    raise ValueError(f"单题生成失败: {last_error}")


def question_snapshot(question: Question, version: QuestionVersion, options: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "question_id": question.id,
        "question_version_id": version.id,
        "question_type": question.question_type,
        "stem": question.stem,
        "options": options,
        "answer": _json_value(question.answer),
        "accepted_answers": _json_value(question.accepted_answers),
        "analysis": question.analysis,
        "difficulty": question.difficulty,
        "score": question.score,
        "source_document_id": question.source_document_id,
        "source_document_version_id": question.source_document_version_id,
        "source_page": question.source_page,
        "source_quote": question.source_quote,
        "source_image_asset_id": question.source_image_asset_id,
        "source_image_object_key": question.source_image_object_key,
        "source_context_image_object_key": question.source_context_image_object_key,
        "source_section_title": question.source_section_title,
    }


async def generate_document_paper(
    db: AsyncSession, user: User, request: DocumentQuestionGeneration
) -> tuple[Paper, PaperVersion, QuestionGenerationTask, list[Question]]:
    from app.services.ai_config_service import configure_gateway_from_db

    await configure_gateway_from_db(db)
    documents = (
        await db.execute(
            select(Document).where(
                Document.id.in_(request.document_ids),
                Document.tenant_id == user.tenant_id,
                Document.workshop_id == request.workshop_id,
                Document.status == "PARSED",
                Document.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    if len(documents) != len(set(request.document_ids)):
        raise HTTPException(status_code=400, detail="所选资料不存在、未解析完成或不属于当前车间")
    chunks = (
        await db.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id.in_(request.document_ids),
                DocumentChunk.tenant_id == user.tenant_id,
                DocumentChunk.deleted_at.is_(None),
            )
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        )
    ).scalars().all()
    if any(item.source == "text" for item in request.question_types) and not chunks:
        raise HTTPException(status_code=409, detail="资料没有可用于出题的内容切块")

    total_score = sum(item.count * item.score for item in request.question_types)
    if request.passing_score > total_score:
        raise HTTPException(status_code=422, detail="合格分数不能高于试卷总分")
    paper = Paper(
        tenant_id=user.tenant_id,
        workshop_id=request.workshop_id,
        name=request.paper_name,
        total_score=total_score,
        passing_score=request.passing_score,
        status="DRAFT",
        is_generated=True,
        config=json.dumps(
            {
                "document_ids": request.document_ids,
                "shuffle_questions": request.shuffle_questions,
                "shuffle_options": request.shuffle_options,
            },
            ensure_ascii=False,
        ),
        created_by=user.id,
    )
    db.add(paper)
    await db.flush()
    paper_version = PaperVersion(
        tenant_id=user.tenant_id,
        paper_id=paper.id,
        workshop_id=request.workshop_id,
        version_number=1,
        status="DRAFT",
        total_score=total_score,
        passing_score=request.passing_score,
        config=paper.config,
        created_by=user.id,
    )
    db.add(paper_version)
    await db.flush()
    task = QuestionGenerationTask(
        tenant_id=user.tenant_id,
        workshop_id=request.workshop_id,
        document_ids=json.dumps(request.document_ids),
        paper_id=paper.id,
        paper_version_id=paper_version.id,
        question_type="mixed",
        count=sum(item.count for item in request.question_types),
        status="PROCESSING",
        stage="generating",
        config=request.model_dump_json(),
        created_by=user.id,
    )
    db.add(task)
    await db.flush()

    generated: list[Question] = []
    seen: set[str] = set()
    sort_order = 0
    try:
        for type_config in request.question_types:
            if type_config.source == "image":
                image_query_type = "single_choice"
                image_questions = (
                    await db.execute(
                        select(Question)
                        .where(
                            Question.tenant_id == user.tenant_id,
                            Question.workshop_id == request.workshop_id,
                            Question.question_type == image_query_type,
                            Question.source_image_asset_id.is_not(None),
                            Question.source_document_id.in_(request.document_ids),
                            Question.status == "published",
                            Question.deleted_at.is_(None),
                        )
                        .order_by(Question.created_at.desc())
                        .limit(type_config.count)
                    )
                ).scalars().all()
                if len(image_questions) < type_config.count:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"已发布图片题数量不足：需要 {type_config.count} 道，当前 {len(image_questions)} 道。"
                            "请先在图片审核页通过图片、生成图片题并发布到题库，或减少图片题数量。"
                        ),
                    )
                for question in image_questions:
                    current = await db.scalar(
                        select(QuestionVersion).where(
                            QuestionVersion.question_id == question.id,
                            QuestionVersion.version_number == question.current_version,
                        )
                    )
                    if current is None:
                        raise HTTPException(status_code=409, detail=f"图片题 {question.id} 缺少版本记录")
                    options = await _current_options(db, question, current)
                    db.add(
                        PaperQuestion(
                            tenant_id=user.tenant_id,
                            paper_version_id=paper_version.id,
                            question_id=question.id,
                            question_version_id=current.id,
                            section_name="image_single_choice",
                            sort_order=sort_order,
                            score=type_config.score,
                            question_snapshot=json.dumps(
                                question_snapshot(question, current, options), ensure_ascii=False
                            ),
                            manually_modified=question.manually_modified,
                            created_by=user.id,
                        )
                    )
                    generated.append(question)
                    sort_order += 1
                    task.generated_count = len(generated)
                    task.progress = int(len(generated) / task.count * 100)
                    await db.flush()
                continue
            for index in range(type_config.count):
                item = await _generate_one(type_config, chunks, sort_order + index)
                normalized_stem = re.sub(r"\s+", "", item["stem"]).lower()
                if normalized_stem in seen:
                    item = await _generate_one(type_config, chunks, sort_order + index + len(chunks))
                    normalized_stem = re.sub(r"\s+", "", item["stem"]).lower()
                if normalized_stem in seen:
                    raise ValueError("生成了重复题目")
                seen.add(normalized_stem)
                question = Question(
                    tenant_id=user.tenant_id,
                    workshop_id=request.workshop_id,
                    question_type=item["question_type"],
                    stem=item["stem"],
                    answer=json.dumps(item["answer"], ensure_ascii=False),
                    accepted_answers=json.dumps(item["accepted_answers"], ensure_ascii=False),
                    analysis=item["analysis"] if request.generate_explanation else None,
                    difficulty=DIFFICULTY.get(str(item["difficulty"]).lower(), 0.5),
                    score=type_config.score,
                    status="draft",
                    source="LEGACY_AI",
                    source_task_id=task.id,
                    source_document_id=item["source_document_id"],
                    source_document_version_id=item["source_document_version_id"],
                    source_page=item["source_page"],
                    source_quote=item["source_quote"],
                    is_ai_generated=True,
                    created_by=user.id,
                )
                db.add(question)
                await db.flush()
                version = QuestionVersion(
                    tenant_id=user.tenant_id,
                    question_id=question.id,
                    version_number=1,
                    question_type=question.question_type,
                    stem=question.stem,
                    options=json.dumps(item["options"], ensure_ascii=False),
                    answer=question.answer,
                    accepted_answers=question.accepted_answers,
                    analysis=question.analysis,
                    difficulty=question.difficulty,
                    score=question.score,
                    created_by_model="mock-source" if gateway.is_mock else "model-gateway",
                    source_document_id=question.source_document_id,
                    source_document_version_id=question.source_document_version_id,
                    source_page=question.source_page,
                    source_quote=question.source_quote,
                    created_by=user.id,
                )
                db.add(version)
                await db.flush()
                for option_index, option in enumerate(item["options"]):
                    db.add(
                        QuestionOption(
                            tenant_id=user.tenant_id,
                            question_id=question.id,
                            question_version_id=version.id,
                            option_key=option["key"],
                            content=option["text"],
                            sort_order=option_index,
                            created_by=user.id,
                        )
                    )
                for accepted in item["accepted_answers"]:
                    db.add(
                        QuestionAcceptedAnswer(
                            tenant_id=user.tenant_id,
                            question_id=question.id,
                            question_version_id=version.id,
                            blank_index=0,
                            answer_text=accepted,
                            normalized_text=accepted.strip().casefold(),
                            created_by=user.id,
                        )
                    )
                db.add(
                    PaperQuestion(
                        tenant_id=user.tenant_id,
                        paper_version_id=paper_version.id,
                        question_id=question.id,
                        question_version_id=version.id,
                        section_name=type_config.question_type,
                        sort_order=sort_order,
                        score=type_config.score,
                        question_snapshot=json.dumps(
                            question_snapshot(question, version, item["options"]), ensure_ascii=False
                        ),
                        created_by=user.id,
                    )
                )
                generated.append(question)
                sort_order += 1
                task.generated_count = len(generated)
                task.progress = int(len(generated) / task.count * 100)
                await db.flush()
        task.status = "COMPLETED"
        task.stage = "completed"
        task.accepted_count = len(generated)
        task.total_candidate_count = len(generated)
        task.passed_candidate_count = len(generated)
        task.failed_candidate_count = 0
        task.progress = 100
    except HTTPException as exc:
        task.status = "FAILED"
        task.stage = "validation_failed"
        task.error_message = str(exc.detail)
        raise
    except Exception as exc:
        task.status = "FAILED"
        task.stage = "validation_failed"
        task.error_message = str(exc)
        raise HTTPException(status_code=422, detail=f"AI 出题失败: {exc}") from exc
    return paper, paper_version, task, generated
