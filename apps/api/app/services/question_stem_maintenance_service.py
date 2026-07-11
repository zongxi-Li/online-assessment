"""Scoped maintenance for removing internal model wording from question stems."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import User
from app.models.operations import PaperQuestion
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask, QuestionVersion
from app.services.audit_service import add_audit_log
from app.services.candidate_review_publish_service import compute_candidate_content_hash
from app.services.question_text_normalization import normalize_public_question_stem


def _json_loads(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


class QuestionStemMaintenanceService:
    async def normalize_task_stems(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user: User,
    ) -> dict[str, int]:
        candidates = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.tenant_id == task.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                    GeneratedQuestionCandidate.deleted_at.is_(None),
                )
            )
        ).all()
        question_stems: dict[str, str] = {}
        normalized_candidates = 0
        for candidate in candidates:
            normalized = normalize_public_question_stem(candidate.stem)
            if normalized == candidate.stem:
                continue
            candidate.stem = normalized
            candidate.content_hash = compute_candidate_content_hash(candidate)
            if candidate.validation_status == "PASSED":
                candidate.validated_content_hash = candidate.content_hash
            if candidate.status in {"APPROVED", "PUBLISHED"}:
                candidate.reviewed_content_hash = candidate.content_hash
            candidate.duplicate_check_result = "{}"
            candidate.updated_by = user.id
            normalized_candidates += 1
            if candidate.published_question_id:
                question_stems[candidate.published_question_id] = normalized

        normalized_questions = 0
        normalized_versions = 0
        normalized_paper_snapshots = 0
        if question_stems:
            questions = (
                await db.scalars(
                    select(Question).where(
                        Question.tenant_id == task.tenant_id,
                        Question.id.in_(question_stems),
                        Question.deleted_at.is_(None),
                    )
                )
            ).all()
            for question in questions:
                normalized = question_stems[question.id]
                if question.stem != normalized:
                    question.stem = normalized
                    question.updated_by = user.id
                    normalized_questions += 1

            versions = (
                await db.scalars(
                    select(QuestionVersion).where(
                        QuestionVersion.tenant_id == task.tenant_id,
                        QuestionVersion.question_id.in_(question_stems),
                        QuestionVersion.deleted_at.is_(None),
                    )
                )
            ).all()
            for version in versions:
                normalized = question_stems[version.question_id]
                if version.stem != normalized:
                    version.stem = normalized
                    version.updated_by = user.id
                    normalized_versions += 1

            paper_questions = (
                await db.scalars(
                    select(PaperQuestion).where(
                        PaperQuestion.tenant_id == task.tenant_id,
                        PaperQuestion.question_id.in_(question_stems),
                        PaperQuestion.deleted_at.is_(None),
                    )
                )
            ).all()
            for paper_question in paper_questions:
                snapshot = _json_loads(paper_question.question_snapshot, {})
                normalized = question_stems[paper_question.question_id]
                if snapshot.get("stem") == normalized:
                    continue
                snapshot["stem"] = normalized
                paper_question.question_snapshot = json.dumps(snapshot, ensure_ascii=False)
                paper_question.updated_by = user.id
                normalized_paper_snapshots += 1

        result = {
            "normalizedCandidateCount": normalized_candidates,
            "normalizedQuestionCount": normalized_questions,
            "normalizedVersionCount": normalized_versions,
            "normalizedPaperSnapshotCount": normalized_paper_snapshots,
        }
        add_audit_log(db, user, "normalize_question_stems", "question_generation_task", task.id, after=result)
        await db.flush()
        return result
