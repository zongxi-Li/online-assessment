"""Question snapshot helpers retained after legacy document generation removal."""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text_generation_modes import resolve_required_selection_count
from app.models.question import Question, QuestionVersion


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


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
        "required_selection_count": resolve_required_selection_count(
            question.question_type, question.required_selection_count
        ),
        "source_document_id": question.source_document_id,
        "source_document_version_id": question.source_document_version_id,
        "source_page": question.source_page,
        "source_quote": question.source_quote,
        "source_section_title": question.source_section_title,
    }


async def question_snapshot_with_image(
    db: AsyncSession, question: Question, version: QuestionVersion, options: list[dict[str, str]]
) -> dict[str, Any]:
    from app.services.question_image_evidence_service import question_image_evidence_service

    snapshot = question_snapshot(question, version, options)
    image_evidence = await question_image_evidence_service.image_evidence_for_question(
        db,
        question.id,
        question_version_id=version.id,
        tenant_id=question.tenant_id,
    )
    snapshot.update(question_image_evidence_service.snapshot_image_fields(image_evidence))
    return snapshot
