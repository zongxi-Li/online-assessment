"""Deterministic grading for the current exam snapshot workflow."""

import json
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exam import Exam, ExamAnswer, ExamAttempt
from app.models.operations import ExamParticipant, ExamResult, QuestionResult


def _normalized_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().casefold()
    replacements = {"毫米": "mm", "厘米": "cm", "摄氏度": "°c", "度": "°"}
    for source, target in replacements.items():
        text = text.replace(source, target)
    return re.sub(r"\s+", "", text)


def grade_objective(
    question_type: str,
    correct_answer: str | dict,
    student_answer: str | dict,
    *,
    accepted_answers: list | None = None,
    multiple_choice_mode: str = "PARTIAL_NO_WRONG",
    ordering_mode: str = "EXACT",
) -> tuple[bool, float]:
    """客观题评分 - 确定性规则"""
    try:
        correct = json.loads(correct_answer) if isinstance(correct_answer, str) else correct_answer
        student = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
    except (json.JSONDecodeError, TypeError):
        return False, 0.0

    if question_type in {"single_choice", "scenario_choice"}:
        correct_keys = correct.get("selected_keys", [])
        student_keys = student.get("selected_keys", []) if isinstance(student, dict) else student
        if not isinstance(student_keys, list) or len(student_keys) != 1:
            return False, 0.0
        is_correct = len(correct_keys) == 1 and correct_keys == student_keys
        return is_correct, 1.0 if is_correct else 0.0

    elif question_type == "multiple_choice":
        correct_keys = set(correct.get("selected_keys", []))
        raw_student_keys = student.get("selected_keys", []) if isinstance(student, dict) else student
        if not isinstance(raw_student_keys, list) or len(raw_student_keys) != len(set(raw_student_keys)):
            return False, 0.0
        student_keys = set(raw_student_keys)
        if correct_keys == student_keys:
            return True, 1.0
        elif (
            multiple_choice_mode == "PARTIAL_NO_WRONG"
            and student_keys
            and student_keys.issubset(correct_keys)
            and correct_keys
        ):
            return False, len(student_keys) / len(correct_keys)
        return False, 0.0

    elif question_type == "true_false":
        correct_val = correct.get("value", None)
        student_val = student.get("value", None) if isinstance(student, dict) else student
        if not isinstance(student_val, bool) or not isinstance(correct_val, bool):
            return False, 0.0
        is_correct = correct_val == student_val
        return is_correct, 1.0 if is_correct else 0.0

    elif question_type == "fill_blank":
        correct_blanks = correct.get("blanks", [])
        student_blanks = student.get("blanks", []) if isinstance(student, dict) else student
        if len(correct_blanks) == 0:
            return False, 0.0
        accepted_answers = accepted_answers or []
        correct_count = 0
        for i, correct_blank in enumerate(correct_blanks):
            if i >= len(student_blanks):
                continue
            alternatives = [correct_blank]
            if accepted_answers:
                if len(correct_blanks) == 1:
                    alternatives.extend(accepted_answers)
                elif i < len(accepted_answers):
                    item = accepted_answers[i]
                    alternatives.extend(item if isinstance(item, list) else [item])
            if _normalized_text(student_blanks[i]) in {_normalized_text(item) for item in alternatives}:
                correct_count += 1
        ratio = correct_count / len(correct_blanks)
        return ratio == 1.0, ratio

    elif question_type == "ordering":
        correct_order = correct.get("order", correct.get("selected_keys", []))
        student_order = student.get("order", student.get("selected_keys", [])) if isinstance(student, dict) else student
        if not correct_order or not isinstance(student_order, list):
            return False, 0.0
        if len(student_order) != len(set(student_order)) or not set(student_order).issubset(set(correct_order)):
            return False, 0.0
        is_correct = correct_order == student_order
        if is_correct:
            return True, 1.0
        if ordering_mode == "POSITION_RATIO":
            positioned = sum(
                1 for index, value in enumerate(correct_order) if index < len(student_order) and student_order[index] == value
            )
            return False, positioned / len(correct_order)
        return False, 0.0

    return False, 0.0


def _answer_is_empty(question_type: str, answer: object) -> bool:
    if answer in ({}, [], "", None):
        return True
    if not isinstance(answer, dict):
        return not bool(answer)
    if question_type == "true_false":
        return "value" not in answer or answer["value"] is None
    if question_type in {"single_choice", "multiple_choice", "scenario_choice"}:
        return not answer.get("selected_keys")
    if question_type == "fill_blank":
        return not any(str(value).strip() for value in answer.get("blanks", []))
    if question_type == "ordering":
        return not answer.get("order", answer.get("selected_keys", []))
    return not any(value is not None and value != "" for value in answer.values())


async def grade_snapshot_attempt(db: AsyncSession, attempt: ExamAttempt, exam: Exam) -> ExamResult:
    """Grade from the immutable exam snapshot; repeated calls return the persisted result."""
    existing = await db.scalar(select(ExamResult).where(ExamResult.attempt_id == attempt.id))
    if existing:
        return existing
    snapshot = json.loads(exam.exam_snapshot or "{}")
    items = snapshot.get("items", [])
    answers = (
        await db.execute(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id, ExamAnswer.deleted_at.is_(None)))
    ).scalars().all()
    answer_map = {answer.paper_question_id: answer for answer in answers}
    participant = await db.get(ExamParticipant, attempt.participant_id) if attempt.participant_id else None
    total_score = 0.0
    max_score = 0.0
    correct_count = 0
    wrong_count = 0
    unanswered_count = 0
    for item in items:
        paper_question_id = item["paper_question_id"]
        question = item["question"]
        score = float(item.get("score", question.get("score", 0)))
        max_score += score
        answer_row = answer_map.get(paper_question_id)
        raw_student = answer_row.answer if answer_row else "{}"
        try:
            parsed_student = json.loads(raw_student) if isinstance(raw_student, str) else raw_student
        except json.JSONDecodeError:
            parsed_student = {}
        is_unanswered = _answer_is_empty(question["question_type"], parsed_student)
        if is_unanswered:
            is_correct, ratio = False, 0.0
            unanswered_count += 1
        else:
            is_correct, ratio = grade_objective(
                question["question_type"],
                question.get("answer", {}),
                parsed_student,
                accepted_answers=question.get("accepted_answers", []),
                multiple_choice_mode=exam.multiple_choice_scoring,
                ordering_mode=exam.ordering_scoring,
            )
            if is_correct:
                correct_count += 1
            else:
                wrong_count += 1
        earned = round(score * ratio, 2)
        total_score += earned
        if answer_row:
            answer_row.is_correct = is_correct
            answer_row.score = earned
        db.add(
            QuestionResult(
                tenant_id=attempt.tenant_id,
                exam_id=exam.id,
                attempt_id=attempt.id,
                paper_question_id=paper_question_id,
                question_id=question["question_id"],
                question_type=question["question_type"],
                student_answer=json.dumps(parsed_student, ensure_ascii=False),
                correct_answer_snapshot=json.dumps(question.get("answer", {}), ensure_ascii=False),
                max_score=score,
                score=earned,
                is_correct=is_correct,
                created_by=attempt.user_id,
            )
        )
    total_score = round(total_score, 2)
    result = ExamResult(
        tenant_id=attempt.tenant_id,
        exam_id=exam.id,
        participant_id=attempt.participant_id,
        attempt_id=attempt.id,
        user_id=attempt.user_id,
        workshop_id=participant.workshop_id if participant else exam.workshop_id,
        team_id=participant.team_id if participant else None,
        position_id=participant.position_id if participant else None,
        total_score=total_score,
        max_score=max_score,
        is_passed=total_score >= exam.passing_score,
        correct_count=correct_count,
        wrong_count=wrong_count,
        unanswered_count=unanswered_count,
        accuracy=round(correct_count / len(items) * 100, 2) if items else 0,
        spent_seconds=attempt.spent_seconds,
        submitted_at=attempt.submitted_at,
        created_by=attempt.user_id,
    )
    db.add(result)
    attempt.total_score = total_score
    attempt.objective_score = total_score
    attempt.subjective_score = 0
    attempt.grading_status = "completed"
    if participant:
        participant.status = "PASSED" if result.is_passed else "FAILED"
        participant.completed_at = attempt.submitted_at
    await db.flush()
    return result
