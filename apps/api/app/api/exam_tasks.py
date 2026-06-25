"""Targeted workshop exam delivery, autosave, submission and snapshot grading."""

import hashlib
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, apply_workshop_scope, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.exam import Exam, ExamAnswer, ExamAttempt
from app.models.identity import User
from app.models.operations import ExamParticipant, ExamResult, ExamTarget, PaperQuestion, PaperVersion, QuestionResult
from app.models.paper import Paper
from app.models.workforce import Position, Team
from app.schemas.common import success
from app.schemas.workshop_training import ExamTaskCreate, SnapshotAnswerBatch, SnapshotSubmit
from app.services.audit_service import add_audit_log
from app.services.grading_service import grade_snapshot_attempt
from app.services.storage_service import presigned_get_object

router = APIRouter(tags=["考试任务"])
WORKER_ROLES = ["WORKER", "worker"]


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _task_out(exam: Exam, participant: ExamParticipant | None = None, result: ExamResult | None = None) -> dict:
    now = datetime.now(timezone.utc)
    status = exam.status
    if status not in {"CLOSED", "CANCELLED", "FINISHED"}:
        if exam.start_time and now < _aware(exam.start_time):
            status = "NOT_STARTED"
        elif exam.end_time and now > _aware(exam.end_time):
            status = "FINISHED"
        else:
            status = "IN_PROGRESS"
    return {
        "id": exam.id,
        "name": exam.name,
        "description": exam.description,
        "workshop_id": exam.workshop_id,
        "paper_version_id": exam.paper_version_id,
        "status": status,
        "participant_status": participant.status if participant else None,
        "start_time": exam.start_time,
        "end_time": exam.end_time,
        "duration_minutes": exam.duration_minutes,
        "max_attempts": exam.max_attempts,
        "passing_score": exam.passing_score,
        "total_participants": exam.total_participants,
        "submitted_count": exam.submitted_count,
        "show_result_immediately": exam.show_result_immediately,
        "result": None
        if result is None
        else {
            "attempt_id": result.attempt_id,
            "score": result.total_score,
            "max_score": result.max_score,
            "is_passed": result.is_passed,
        },
    }


async def _get_task(db: AsyncSession, user: User, exam_id: str) -> Exam:
    exam = await db.scalar(
        select(Exam).where(Exam.id == exam_id, Exam.tenant_id == user.tenant_id, Exam.deleted_at.is_(None))
    )
    if exam is None:
        raise HTTPException(status_code=404, detail="考试任务不存在")
    return exam


async def _target_users(db: AsyncSession, user: User, data: ExamTaskCreate) -> list[User]:
    user_ids: set[str] = set()
    for target in data.targets:
        query = select(User).where(
            User.tenant_id == user.tenant_id,
            User.workshop_id == data.workshop_id,
            User.role_code.in_(WORKER_ROLES),
            User.status == "ACTIVE",
            User.deleted_at.is_(None),
        )
        if target.target_type == "WORKSHOP":
            if target.target_id != data.workshop_id:
                raise HTTPException(status_code=400, detail="目标车间与考试归属车间不一致")
        elif target.target_type == "TEAM":
            team = await db.scalar(
                select(Team).where(
                    Team.id == target.target_id,
                    Team.tenant_id == user.tenant_id,
                    Team.workshop_id == data.workshop_id,
                    Team.status == "ACTIVE",
                    Team.deleted_at.is_(None),
                )
            )
            if team is None:
                raise HTTPException(status_code=422, detail="目标班组不存在、已停用或不属于考试车间")
            query = query.where(User.team_id == target.target_id)
        elif target.target_type == "POSITION":
            position = await db.scalar(
                select(Position).where(
                    Position.id == target.target_id,
                    Position.tenant_id == user.tenant_id,
                    Position.status == "ACTIVE",
                    Position.deleted_at.is_(None),
                )
            )
            if position is None:
                raise HTTPException(status_code=422, detail="目标岗位不存在或已停用")
            query = query.where(User.position_id == target.target_id)
        else:
            query = query.where(User.id == target.target_id)
        rows = (await db.execute(query)).scalars().all()
        user_ids.update(row.id for row in rows)
    if not user_ids:
        raise HTTPException(status_code=422, detail="所选目标没有可参加考试的启用工人")
    return (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()


@router.post("/exam-tasks")
async def create_exam_task(
    data: ExamTaskCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    ensure_workshop_access(user, data.workshop_id)
    version = await db.scalar(
        select(PaperVersion).where(
            PaperVersion.id == data.paper_version_id,
            PaperVersion.tenant_id == user.tenant_id,
            PaperVersion.workshop_id == data.workshop_id,
            PaperVersion.status == "PUBLISHED",
            PaperVersion.deleted_at.is_(None),
        )
    )
    if version is None:
        raise HTTPException(status_code=400, detail="只能下发本车间已发布的试卷版本")
    if data.passing_score > version.total_score:
        raise HTTPException(status_code=422, detail="合格分数不能超过试卷总分")
    paper = await db.get(Paper, version.paper_id)
    rows = (
        await db.execute(
            select(PaperQuestion)
            .where(PaperQuestion.paper_version_id == version.id, PaperQuestion.deleted_at.is_(None))
            .order_by(PaperQuestion.sort_order)
        )
    ).scalars().all()
    if not rows:
        raise HTTPException(status_code=409, detail="试卷版本没有题目")
    participants = await _target_users(db, user, data)
    snapshot_items = []
    for row in rows:
        question = json.loads(row.question_snapshot or "{}")
        question["score"] = row.score
        snapshot_items.append(
            {
                "paper_question_id": row.id,
                "question_id": row.question_id,
                "sort_order": row.sort_order,
                "section_name": row.section_name,
                "score": row.score,
                "question": question,
            }
        )
    exam = Exam(
        tenant_id=user.tenant_id,
        paper_id=version.paper_id,
        paper_version_id=version.id,
        workshop_id=data.workshop_id,
        name=data.name,
        description=data.description,
        exam_type="formal",
        status="NOT_STARTED",
        start_time=data.start_time,
        end_time=data.end_time,
        duration_minutes=data.duration_minutes,
        max_attempts=data.max_attempts,
        allow_retake=data.allow_retake,
        passing_score=data.passing_score,
        is_timed=True,
        show_result_immediately=data.show_result_immediately,
        allow_review=data.show_answers,
        show_answers=data.show_answers,
        shuffle_questions=data.shuffle_questions,
        shuffle_options=data.shuffle_options,
        multiple_choice_scoring=data.multiple_choice_scoring,
        ordering_scoring=data.ordering_scoring,
        exam_snapshot=json.dumps(
            {
                "paper_id": version.paper_id,
                "paper_version_id": version.id,
                "paper_name": paper.name if paper else data.name,
                "version_number": version.version_number,
                "total_score": version.total_score,
                "items": snapshot_items,
            },
            ensure_ascii=False,
        ),
        total_participants=len(participants),
        created_by=user.id,
    )
    db.add(exam)
    await db.flush()
    unique_targets = {(target.target_type, target.target_id) for target in data.targets}
    for target_type, target_id in unique_targets:
        db.add(
            ExamTarget(
                tenant_id=user.tenant_id,
                exam_id=exam.id,
                target_type=target_type,
                target_id=target_id,
                created_by=user.id,
            )
        )
    assigned_at = datetime.now(timezone.utc)
    for worker in participants:
        db.add(
            ExamParticipant(
                tenant_id=user.tenant_id,
                exam_id=exam.id,
                user_id=worker.id,
                workshop_id=worker.workshop_id,
                team_id=worker.team_id,
                position_id=worker.position_id,
                status="NOT_STARTED",
                allowed_attempts=data.max_attempts,
                assigned_at=assigned_at,
                created_by=user.id,
            )
        )
    add_audit_log(
        db,
        user,
        "dispatch",
        "exam_task",
        exam.id,
        after={"participant_count": len(participants), "targets": [item.model_dump() for item in data.targets]},
    )
    return success({**_task_out(exam), "participant_count": len(participants)})


@router.get("/exam-tasks")
async def list_exam_tasks(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    query = select(Exam).where(
        Exam.tenant_id == user.tenant_id, Exam.paper_version_id.is_not(None), Exam.deleted_at.is_(None)
    )
    query = apply_workshop_scope(query, Exam.workshop_id, user)
    rows = (await db.execute(query.order_by(Exam.created_at.desc()))).scalars().all()
    return success([_task_out(row) for row in rows])


@router.post("/exam-tasks/{exam_id}/close")
async def close_exam_task(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    exam = await _get_task(db, user, exam_id)
    ensure_workshop_access(user, exam.workshop_id)
    if exam.status in {"CANCELLED", "CLOSED"}:
        return success({"id": exam.id, "status": exam.status})
    exam.status = "CLOSED"
    exam.updated_by = user.id
    add_audit_log(db, user, "close", "exam_task", exam.id)
    return success({"id": exam.id, "status": exam.status})


@router.delete("/exam-tasks/{exam_id}")
async def delete_exam_task(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    exam = await _get_task(db, user, exam_id)
    ensure_workshop_access(user, exam.workshop_id)
    attempt_count = await db.scalar(
        select(func.count()).select_from(ExamAttempt).where(
            ExamAttempt.exam_id == exam.id,
            ExamAttempt.deleted_at.is_(None),
        )
    ) or 0
    result_count = await db.scalar(
        select(func.count()).select_from(ExamResult).where(
            ExamResult.exam_id == exam.id,
            ExamResult.deleted_at.is_(None),
        )
    ) or 0
    if attempt_count or result_count or exam.submitted_count:
        raise HTTPException(status_code=409, detail="考试任务已有作答或成绩记录，不能删除，请关闭后保留历史数据")
    now = datetime.now(timezone.utc)
    targets = (
        await db.scalars(
            select(ExamTarget).where(ExamTarget.exam_id == exam.id, ExamTarget.deleted_at.is_(None))
        )
    ).all()
    participants = (
        await db.scalars(
            select(ExamParticipant).where(ExamParticipant.exam_id == exam.id, ExamParticipant.deleted_at.is_(None))
        )
    ).all()
    before = {"status": exam.status, "participant_count": len(participants), "target_count": len(targets)}
    for row in [*targets, *participants]:
        row.deleted_at = now
        row.updated_by = user.id
    exam.status = "CANCELLED"
    exam.deleted_at = now
    exam.updated_by = user.id
    add_audit_log(
        db,
        user,
        "delete",
        "exam_task",
        exam.id,
        before=before,
    )
    return success({"deleted": True, "id": exam.id})


@router.get("/worker/exams")
async def worker_exam_list(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    rows = (
        await db.execute(
            select(ExamParticipant, Exam)
            .join(Exam, Exam.id == ExamParticipant.exam_id)
            .where(
                ExamParticipant.tenant_id == user.tenant_id,
                ExamParticipant.user_id == user.id,
                ExamParticipant.deleted_at.is_(None),
                Exam.deleted_at.is_(None),
                Exam.status != "CANCELLED",
            )
            .order_by(Exam.start_time, Exam.created_at.desc())
        )
    ).all()
    output = []
    for participant, exam in rows:
        result = await db.scalar(
            select(ExamResult)
            .where(ExamResult.exam_id == exam.id, ExamResult.user_id == user.id)
            .order_by(ExamResult.submitted_at.desc())
            .limit(1)
        )
        output.append(_task_out(exam, participant, result if exam.show_result_immediately else None))
    return success(output)


async def _attempt_paper(exam: Exam, attempt: ExamAttempt, include_answers: bool = False) -> list[dict]:
    items = list(json.loads(exam.exam_snapshot or "{}").get("items", []))
    seed = int(hashlib.sha256(attempt.id.encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    if exam.shuffle_questions:
        rng.shuffle(items)
    output = []
    for item in items:
        copied = json.loads(json.dumps(item, ensure_ascii=False))
        question = copied["question"]
        if exam.shuffle_options and isinstance(question.get("options"), list):
            rng.shuffle(question["options"])
        if not include_answers:
            question.pop("answer", None)
            question.pop("accepted_answers", None)
            question.pop("analysis", None)
        if question.get("source_image_object_key"):
            question["source_image_url"] = await presigned_get_object(question["source_image_object_key"])
        if question.get("source_context_image_object_key"):
            question["source_context_image_url"] = await presigned_get_object(question["source_context_image_object_key"])
        question.pop("source_image_object_key", None)
        question.pop("source_context_image_object_key", None)
        output.append(copied)
    return output


@router.post("/worker/exams/{exam_id}/start")
async def start_worker_exam(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    exam = await _get_task(db, user, exam_id)
    participant = await db.scalar(
        select(ExamParticipant).where(
            ExamParticipant.exam_id == exam.id,
            ExamParticipant.user_id == user.id,
            ExamParticipant.deleted_at.is_(None),
        ).with_for_update()
    )
    if participant is None:
        raise HTTPException(status_code=403, detail="该考试未下发给当前用户")
    now = datetime.now(timezone.utc)
    if exam.status in {"CLOSED", "CANCELLED", "FINISHED"}:
        raise HTTPException(status_code=409, detail="考试已关闭")
    if exam.start_time and now < _aware(exam.start_time):
        raise HTTPException(status_code=409, detail="考试尚未开始")
    if exam.end_time and now >= _aware(exam.end_time):
        participant.status = "ABSENT" if participant.status == "NOT_STARTED" else participant.status
        raise HTTPException(status_code=409, detail="考试已截止")
    attempt = await db.scalar(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == exam.id,
            ExamAttempt.user_id == user.id,
            ExamAttempt.status == "in_progress",
            ExamAttempt.deleted_at.is_(None),
        ).with_for_update()
    )
    if attempt is None:
        attempt_count = await db.scalar(
            select(func.count()).select_from(ExamAttempt).where(
                ExamAttempt.exam_id == exam.id,
                ExamAttempt.user_id == user.id,
                ExamAttempt.deleted_at.is_(None),
            )
        ) or 0
        if attempt_count >= participant.allowed_attempts:
            raise HTTPException(status_code=409, detail="已达到最大考试次数")
        deadline = now + timedelta(minutes=exam.duration_minutes)
        if exam.end_time:
            deadline = min(deadline, _aware(exam.end_time))
        attempt = ExamAttempt(
            tenant_id=user.tenant_id,
            exam_id=exam.id,
            participant_id=participant.id,
            user_id=user.id,
            attempt_number=attempt_count + 1,
            status="in_progress",
            started_at=now,
            deadline=deadline,
            created_by=user.id,
        )
        db.add(attempt)
        await db.flush()
        for item in json.loads(exam.exam_snapshot or "{}").get("items", []):
            db.add(
                ExamAnswer(
                    tenant_id=user.tenant_id,
                    attempt_id=attempt.id,
                    paper_question_id=item["paper_question_id"],
                    question_id=item["question_id"],
                    answer="{}",
                    created_by=user.id,
                )
            )
        participant.status = "ANSWERING"
        exam.status = "IN_PROGRESS"
    await db.flush()
    answers = (
        await db.execute(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id))
    ).scalars().all()
    return success(
        {
            "attempt_id": attempt.id,
            "attempt_number": attempt.attempt_number,
            "deadline": attempt.deadline,
            "questions": await _attempt_paper(exam, attempt),
            "saved_answers": {
                row.paper_question_id: json.loads(row.answer or "{}") for row in answers if row.paper_question_id
            },
        }
    )


async def _finalize_attempt(
    db: AsyncSession, user: User, attempt: ExamAttempt, exam: Exam, idempotency_key: str, auto: bool = False
) -> ExamResult:
    if attempt.status in {"submitted", "auto_submitted"}:
        existing = await db.scalar(select(ExamResult).where(ExamResult.attempt_id == attempt.id))
        if existing is None:
            existing = await grade_snapshot_attempt(db, attempt, exam)
        return existing
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="考试不在作答状态")
    now = datetime.now(timezone.utc)
    attempt.status = "auto_submitted" if auto or (attempt.deadline and now >= _aware(attempt.deadline)) else "submitted"
    attempt.submitted_at = now
    if attempt.started_at:
        attempt.spent_seconds = max(0, int((now - _aware(attempt.started_at)).total_seconds()))
    attempt.idempotency_key = idempotency_key
    await db.execute(
        update(Exam)
        .where(Exam.id == exam.id)
        .values(submitted_count=Exam.submitted_count + 1)
    )
    return await grade_snapshot_attempt(db, attempt, exam)


@router.put("/worker/attempts/{attempt_id}/answers")
async def save_worker_answers(
    attempt_id: str,
    data: SnapshotAnswerBatch,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    attempt = await db.scalar(
        select(ExamAttempt)
        .where(ExamAttempt.id == attempt_id, ExamAttempt.tenant_id == user.tenant_id)
        .with_for_update()
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="考试记录不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权保存该考试答案")
    exam = await db.get(Exam, attempt.exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="考试不存在")
    now = datetime.now(timezone.utc)
    if attempt.deadline and now >= _aware(attempt.deadline):
        await _finalize_attempt(db, user, attempt, exam, f"timeout:{attempt.id}", auto=True)
        raise HTTPException(status_code=409, detail="考试已超时，系统已自动交卷")
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="考试已提交，不能继续保存")
    valid_ids = {
        item["paper_question_id"] for item in json.loads(exam.exam_snapshot or "{}").get("items", [])
    }
    saved = 0
    for incoming in data.answers:
        if incoming.paper_question_id not in valid_ids:
            raise HTTPException(status_code=400, detail="答案中包含不属于本次考试的题目")
        answer = await db.scalar(
            select(ExamAnswer).where(
                ExamAnswer.attempt_id == attempt.id,
                ExamAnswer.paper_question_id == incoming.paper_question_id,
                ExamAnswer.deleted_at.is_(None),
            )
        )
        if answer is None:
            continue
        if incoming.client_seq < answer.client_seq or (
            incoming.client_seq == answer.client_seq and answer.saved_at is not None
        ):
            continue
        answer.answer = json.dumps(incoming.answer, ensure_ascii=False)
        answer.client_seq = incoming.client_seq
        answer.saved_at = now
        answer.updated_by = user.id
        saved += 1
    if saved:
        attempt.answer_version += 1
    return success({"saved": saved, "answer_version": attempt.answer_version, "saved_at": now})


@router.post("/worker/attempts/{attempt_id}/submit")
async def submit_worker_exam(
    attempt_id: str,
    data: SnapshotSubmit,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    attempt = await db.scalar(
        select(ExamAttempt)
        .where(ExamAttempt.id == attempt_id, ExamAttempt.tenant_id == user.tenant_id)
        .with_for_update()
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="考试记录不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权提交该考试")
    exam = await db.get(Exam, attempt.exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="考试不存在")
    result = await _finalize_attempt(db, user, attempt, exam, data.idempotency_key)
    payload = {
        "attempt_id": attempt.id,
        "status": attempt.status,
        "already_submitted": attempt.idempotency_key != data.idempotency_key,
        "graded": True,
    }
    if exam.show_result_immediately:
        payload.update(
            {
                "score": result.total_score,
                "max_score": result.max_score,
                "is_passed": result.is_passed,
                "correct_count": result.correct_count,
                "wrong_count": result.wrong_count,
                "unanswered_count": result.unanswered_count,
                "accuracy": result.accuracy,
            }
        )
    add_audit_log(db, user, "submit", "exam_attempt", attempt.id, after={"score": result.total_score})
    return success(payload)


@router.get("/worker/attempts/{attempt_id}/result")
async def get_worker_result(
    attempt_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    attempt = await db.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="考试记录不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权查看该成绩")
    exam = await db.get(Exam, attempt.exam_id)
    result = await db.scalar(select(ExamResult).where(ExamResult.attempt_id == attempt.id))
    if exam is None or result is None:
        raise HTTPException(status_code=409, detail="考试尚未完成判分")
    if not exam.show_result_immediately and exam.status not in {"FINISHED", "CLOSED"}:
        return success({"graded": True, "result_visible": False})
    payload = {
        "graded": True,
        "result_visible": True,
        "score": result.total_score,
        "max_score": result.max_score,
        "is_passed": result.is_passed,
        "correct_count": result.correct_count,
        "wrong_count": result.wrong_count,
        "unanswered_count": result.unanswered_count,
        "accuracy": result.accuracy,
        "spent_seconds": result.spent_seconds,
        "submitted_at": result.submitted_at,
    }
    if exam.show_answers:
        rows = (
            await db.execute(
                select(QuestionResult).where(QuestionResult.attempt_id == attempt.id).order_by(QuestionResult.created_at)
            )
        ).scalars().all()
        snapshot = {
            item["paper_question_id"]: item["question"]
            for item in json.loads(exam.exam_snapshot or "{}").get("items", [])
        }
        questions = []
        for row in rows:
            question_snapshot = snapshot.get(row.paper_question_id, {})
            if question_snapshot.get("source_image_object_key"):
                question_snapshot["source_image_url"] = await presigned_get_object(
                    question_snapshot["source_image_object_key"]
                )
            if question_snapshot.get("source_context_image_object_key"):
                question_snapshot["source_context_image_url"] = await presigned_get_object(
                    question_snapshot["source_context_image_object_key"]
                )
            question_snapshot.pop("source_image_object_key", None)
            question_snapshot.pop("source_context_image_object_key", None)
            questions.append(
                {
                "paper_question_id": row.paper_question_id,
                "student_answer": json.loads(row.student_answer or "{}"),
                "correct_answer": json.loads(row.correct_answer_snapshot or "{}"),
                "score": row.score,
                "max_score": row.max_score,
                "is_correct": row.is_correct,
                "analysis": question_snapshot.get("analysis"),
                "question": question_snapshot,
            }
            )
        payload["questions"] = questions
    return success(payload)
