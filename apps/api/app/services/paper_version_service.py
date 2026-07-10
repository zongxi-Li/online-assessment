"""Paper version snapshot helpers and controlled AI regeneration."""

import json
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import User
from app.models.operations import PaperQuestion, PaperVersion
from app.models.question import Question, QuestionVersion
from app.models.question_detail import QuestionOption
from app.models.training import DocumentChunk
from app.schemas.workshop_training import QuestionTypeConfig
from app.services.document_question_service import DIFFICULTY, _generate_one, question_snapshot_with_image


def parse_json(value, default):
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value or "")
    except (json.JSONDecodeError, TypeError):
        return default


async def current_options(db: AsyncSession, question: Question, version: QuestionVersion | None) -> list[dict]:
    rows = (
        await db.execute(
            select(QuestionOption)
            .where(QuestionOption.question_id == question.id, QuestionOption.deleted_at.is_(None))
            .order_by(QuestionOption.sort_order)
        )
    ).scalars().all()
    if rows:
        return [{"key": row.option_key, "text": row.content} for row in rows]
    return parse_json(version.options if version else "[]", [])


async def regenerate_paper_question(
    db: AsyncSession,
    user: User,
    paper_question: PaperQuestion,
    *,
    preserve_manual_changes: bool = True,
) -> bool:
    paper_version = await db.get(PaperVersion, paper_question.paper_version_id)
    if paper_version is None or paper_version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="只有草稿版本可以重新生成")
    question = await db.get(Question, paper_question.question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    if preserve_manual_changes and (question.manually_modified or paper_question.manually_modified):
        return False
    if not question.source_document_id:
        raise HTTPException(status_code=409, detail="该题没有来源资料，不能使用 AI 重新生成")
    chunks = (
        await db.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == question.source_document_id,
                DocumentChunk.tenant_id == user.tenant_id,
                DocumentChunk.deleted_at.is_(None),
            )
            .order_by(DocumentChunk.chunk_index)
        )
    ).scalars().all()
    if not chunks:
        raise HTTPException(status_code=409, detail="来源资料内容不可用")
    difficulty = min(DIFFICULTY, key=lambda key: abs(DIFFICULTY[key] - question.difficulty))
    generated = await _generate_one(
        QuestionTypeConfig(
            question_type=question.question_type,
            count=1,
            score=paper_question.score,
            difficulty=difficulty,
        ),
        chunks,
        question.current_version,
    )
    question.current_version += 1
    question.stem = generated["stem"]
    question.answer = json.dumps(generated["answer"], ensure_ascii=False)
    question.accepted_answers = json.dumps(generated["accepted_answers"], ensure_ascii=False)
    question.analysis = generated["analysis"]
    question.difficulty = DIFFICULTY.get(str(generated["difficulty"]).lower(), question.difficulty)
    question.source_document_id = generated["source_document_id"]
    question.source_document_version_id = generated["source_document_version_id"]
    question.source_page = generated["source_page"]
    question.source_quote = generated["source_quote"]
    question.manually_modified = False
    question.updated_by = user.id
    version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=question.id,
        version_number=question.current_version,
        question_type=question.question_type,
        stem=question.stem,
        options=json.dumps(generated["options"], ensure_ascii=False),
        answer=question.answer,
        accepted_answers=question.accepted_answers,
        analysis=question.analysis,
        difficulty=question.difficulty,
        score=paper_question.score,
        change_note="AI 单题重新生成",
        created_by_model="mock-source" if generated else "model-gateway",
        source_document_id=question.source_document_id,
        source_document_version_id=question.source_document_version_id,
        source_page=question.source_page,
        source_quote=question.source_quote,
        created_by=user.id,
    )
    db.add(version)
    await db.flush()
    now = datetime.now(timezone.utc)
    old_options = (
        await db.execute(
            select(QuestionOption).where(
                QuestionOption.question_id == question.id, QuestionOption.deleted_at.is_(None)
            )
        )
    ).scalars().all()
    for option in old_options:
        option.deleted_at = now
        option.updated_by = user.id
    correct_keys = set(generated["answer"].get("selected_keys", generated["answer"].get("order", [])))
    for index, option in enumerate(generated["options"]):
        db.add(
            QuestionOption(
                tenant_id=user.tenant_id,
                question_id=question.id,
                question_version_id=version.id,
                option_key=option["key"],
                content=option["text"],
                sort_order=index,
                is_correct=option["key"] in correct_keys,
                created_by=user.id,
            )
        )
    paper_question.question_version_id = version.id
    paper_question.question_snapshot = json.dumps(
        await question_snapshot_with_image(db, question, version, generated["options"]), ensure_ascii=False
    )
    paper_question.manually_modified = False
    paper_question.updated_by = user.id
    await db.flush()
    return True
