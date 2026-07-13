"""Shared paper version helpers."""

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.question import Question, QuestionVersion
from app.models.question_detail import QuestionOption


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
