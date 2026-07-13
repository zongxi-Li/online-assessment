"""Immutable publication and editable draft paper version API."""

import json
import logging
from datetime import datetime, timezone
from io import BytesIO
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, apply_workshop_scope, ensure_workshop_access, require_permission, require_roles
from app.core.errors import business_error
from app.database import get_db
from app.models.content import Document
from app.models.exam import Exam
from app.models.identity import User
from app.models.operations import ExportRecord, PaperQuestion, PaperVersion
from app.models.paper import Paper
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask, QuestionVersion
from app.schemas.common import success
from app.schemas.workshop_training import (
    PaperQuestionEdit,
    PaperQuestionInput,
    PaperQuestionsAdd,
    PaperVersionCopy,
    PaperVersionCreate,
    PaperVersionUpdate,
    QuestionRegenerateRequest,
)
from app.services.audit_service import add_audit_log
from app.services.document_question_service import question_snapshot_with_image
from app.services.paper_export_service import build_paper_docx
from app.services.paper_version_service import current_options, parse_json, regenerate_paper_question
from app.services.question_image_evidence_service import question_image_evidence_service
from app.services.storage_service import get_object

router = APIRouter(tags=["试卷版本"])
logger = logging.getLogger(__name__)


def _legacy_paper_regeneration_disabled():
    raise business_error(
        "LEGACY_PAPER_REGENERATION_DISABLED",
        "旧试卷重新生成链路已停用。题目重新生成必须进入候选题生成、审核和发布流程。",
        410,
    )


async def _get_version(db: AsyncSession, user: User, version_id: str) -> PaperVersion:
    version = await db.scalar(
        select(PaperVersion).where(
            PaperVersion.id == version_id,
            PaperVersion.tenant_id == user.tenant_id,
            PaperVersion.deleted_at.is_(None),
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="试卷版本不存在")
    ensure_workshop_access(user, version.workshop_id)
    return version


async def _version_detail(db: AsyncSession, version: PaperVersion, *, include_image_preview: bool = True) -> dict:
    paper = await db.get(Paper, version.paper_id)
    rows = (
        await db.execute(
            select(PaperQuestion)
            .where(PaperQuestion.paper_version_id == version.id, PaperQuestion.deleted_at.is_(None))
            .order_by(PaperQuestion.sort_order)
        )
    ).scalars().all()
    questions = []
    for row in rows:
        snapshot = parse_json(row.question_snapshot, {})
        if include_image_preview:
            await question_image_evidence_service.add_preview_to_snapshot(snapshot)
        questions.append(
            {
                "id": row.id,
                "question_id": row.question_id,
                "question_version_id": row.question_version_id,
                "section_name": row.section_name,
                "sort_order": row.sort_order,
                "score": row.score,
                "manually_modified": row.manually_modified,
                "snapshot": snapshot,
            }
        )
    return {
        "id": version.id,
        "paper_id": version.paper_id,
        "name": paper.name if paper else "",
        "description": paper.description if paper else None,
        "workshop_id": version.workshop_id,
        "version_number": version.version_number,
        "status": version.status,
        "total_score": version.total_score,
        "passing_score": version.passing_score,
        "duration_minutes": paper.duration_minutes if paper else None,
        "config": parse_json(version.config, {}),
        "published_at": version.published_at,
        "questions": questions,
    }


async def _load_questions_for_paper_items(
    db: AsyncSession,
    user: User,
    items: list[PaperQuestionInput],
) -> dict[str, Question]:
    question_ids = {item.question_id for item in items}
    if not question_ids:
        raise HTTPException(status_code=422, detail="请选择至少一道题目")
    questions = (
        await db.execute(
            select(Question).where(
                Question.id.in_(question_ids),
                Question.tenant_id == user.tenant_id,
                Question.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    by_id = {row.id: row for row in questions}
    if len(by_id) != len(question_ids):
        raise HTTPException(status_code=400, detail="部分题目不存在")
    for question in by_id.values():
        ensure_workshop_access(user, question.workshop_id)
    return by_id


def _snapshot_image_storage_key(snapshot: dict) -> str | None:
    image = snapshot.get("question_image") or snapshot.get("questionImage") or {}
    if not isinstance(image, dict):
        return None
    key = image.get("storage_key") or image.get("storageKey")
    text = str(key or "").strip()
    return text or None


async def _load_export_question_images(detail: dict) -> dict[str, bytes]:
    keys = {
        key
        for item in detail.get("questions", [])
        if (key := _snapshot_image_storage_key(item.get("snapshot") or {}))
    }
    images: dict[str, bytes] = {}
    for key in keys:
        try:
            images[key] = await get_object(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("failed to load question image for paper export key=%s: %s", key, exc)
    return images


async def _add_questions_to_version(
    db: AsyncSession,
    user: User,
    version: PaperVersion,
    items: list[PaperQuestionInput],
    questions_by_id: dict[str, Question] | None = None,
) -> list[PaperQuestion]:
    if len({item.sort_order for item in items}) != len(items):
        raise HTTPException(status_code=422, detail="题目顺序不能重复")
    existing_orders = set(
        (
            await db.scalars(
                select(PaperQuestion.sort_order).where(
                    PaperQuestion.paper_version_id == version.id,
                    PaperQuestion.deleted_at.is_(None),
                )
            )
        ).all()
    )
    duplicated_orders = existing_orders.intersection({item.sort_order for item in items})
    if duplicated_orders:
        raise HTTPException(status_code=422, detail="题目顺序不能与已有题目重复")
    existing_question_ids = set(
        (
            await db.scalars(
                select(PaperQuestion.question_id).where(
                    PaperQuestion.paper_version_id == version.id,
                    PaperQuestion.deleted_at.is_(None),
                )
            )
        ).all()
    )
    duplicated_questions = existing_question_ids.intersection({item.question_id for item in items})
    if duplicated_questions:
        raise HTTPException(status_code=409, detail="试卷中已包含所选题目")

    by_id = questions_by_id or await _load_questions_for_paper_items(db, user, items)
    rows: list[PaperQuestion] = []
    for item in items:
        question = by_id[item.question_id]
        if question.workshop_id and question.workshop_id != version.workshop_id:
            raise HTTPException(status_code=422, detail="题目车间必须与试卷车间一致")
        current = await db.scalar(
            select(QuestionVersion).where(
                QuestionVersion.question_id == question.id,
                QuestionVersion.version_number == question.current_version,
            )
        )
        if current is None:
            raise HTTPException(status_code=409, detail=f"题目 {question.id} 缺少版本记录")
        options = await current_options(db, question, current)
        row = PaperQuestion(
            tenant_id=user.tenant_id,
            paper_version_id=version.id,
            question_id=question.id,
            question_version_id=current.id,
            section_name=item.section_name,
            sort_order=item.sort_order,
            score=item.score,
            question_snapshot=json.dumps(
                await question_snapshot_with_image(db, question, current, options), ensure_ascii=False
            ),
            manually_modified=question.manually_modified,
            created_by=user.id,
        )
        db.add(row)
        rows.append(row)
    return rows


def _paper_generation_task_id(config: dict | None) -> str | None:
    if not config:
        return None
    raw = config.get("generation_task_id") or config.get("generationTaskId")
    task_id = str(raw or "").strip()
    return task_id or None


async def _validate_generation_task_paper_source(
    db: AsyncSession,
    user: User,
    data: PaperVersionCreate,
    question_ids: set[str],
) -> QuestionGenerationTask | None:
    task_id = _paper_generation_task_id(data.config)
    if not task_id:
        return None
    task = await db.scalar(
        select(QuestionGenerationTask).where(
            QuestionGenerationTask.id == task_id,
            QuestionGenerationTask.tenant_id == user.tenant_id,
            QuestionGenerationTask.deleted_at.is_(None),
        )
    )
    if task is None:
        raise HTTPException(status_code=422, detail="AI 出题任务不存在或已删除")
    ensure_workshop_access(user, task.workshop_id)
    if task.workshop_id and task.workshop_id != data.workshop_id:
        raise HTTPException(status_code=422, detail="试卷车间必须与 AI 出题任务车间一致")
    if task.paper_version_id:
        existing_version = await db.scalar(
            select(PaperVersion).where(
                PaperVersion.id == task.paper_version_id,
                PaperVersion.tenant_id == user.tenant_id,
                PaperVersion.deleted_at.is_(None),
            )
        )
        if existing_version is not None:
            raise HTTPException(status_code=409, detail="该 AI 出题任务已生成试卷，请在试卷管理中继续处理")
    candidate_rows = (
        await db.scalars(
            select(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task.id,
                GeneratedQuestionCandidate.tenant_id == user.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
                GeneratedQuestionCandidate.status == "PUBLISHED",
                GeneratedQuestionCandidate.published_question_id.in_(question_ids),
            )
        )
    ).all()
    covered_question_ids = {row.published_question_id for row in candidate_rows if row.published_question_id}
    if covered_question_ids != question_ids:
        raise HTTPException(status_code=422, detail="试卷题目必须全部来自当前 AI 出题任务已入库候选题")
    return task


def _bind_generation_task_to_paper_version(
    task: QuestionGenerationTask | None,
    paper: Paper,
    version: PaperVersion,
    user: User,
) -> None:
    if task is None:
        return
    task.paper_id = paper.id
    task.paper_version_id = version.id
    task.stage = "paper_created"
    task.progress = max(int(task.progress or 0), 100)
    task.updated_by = user.id


async def _clear_generation_task_paper_binding(
    db: AsyncSession,
    version: PaperVersion,
    user: User,
) -> None:
    rows = (
        await db.scalars(
            select(QuestionGenerationTask).where(
                QuestionGenerationTask.tenant_id == user.tenant_id,
                QuestionGenerationTask.paper_version_id == version.id,
                QuestionGenerationTask.deleted_at.is_(None),
            )
        )
    ).all()
    for task in rows:
        task.paper_id = None
        task.paper_version_id = None
        if task.stage == "paper_created":
            task.stage = "ready_to_create_paper"
            task.progress = min(int(task.progress or 0), 95)
        task.updated_by = user.id


def _config_for_copied_paper(source_config: str) -> str:
    config = parse_json(source_config, {})
    task_id = _paper_generation_task_id(config)
    if task_id:
        config.pop("generation_task_id", None)
        config.pop("generationTaskId", None)
        config["copied_from_generation_task_id"] = task_id
        config["source"] = "paper-version-copy"
    return json.dumps(config, ensure_ascii=False)


@router.get("/paper-versions")
async def list_paper_versions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    query = select(PaperVersion).where(
        PaperVersion.tenant_id == user.tenant_id, PaperVersion.deleted_at.is_(None)
    )
    query = apply_workshop_scope(query, PaperVersion.workshop_id, user)
    rows = (await db.execute(query.order_by(PaperVersion.created_at.desc()))).scalars().all()
    return success([await _version_detail(db, row) for row in rows])


@router.post("/paper-versions")
async def create_paper_version(
    data: PaperVersionCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    ensure_workshop_access(user, data.workshop_id)
    question_ids = {item.question_id for item in data.questions}
    questions = (
        await db.execute(
            select(Question).where(
                Question.id.in_(question_ids),
                Question.tenant_id == user.tenant_id,
                Question.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    by_id = {row.id: row for row in questions}
    if len(by_id) != len(question_ids):
        raise HTTPException(status_code=400, detail="部分题目不存在")
    source_task = await _validate_generation_task_paper_source(db, user, data, question_ids)
    total_score = sum(item.score for item in data.questions)
    if data.passing_score > total_score:
        raise HTTPException(status_code=422, detail="合格分数不能高于总分")
    if len({item.sort_order for item in data.questions}) != len(data.questions):
        raise HTTPException(status_code=422, detail="题目顺序不能重复")
    paper = Paper(
        tenant_id=user.tenant_id,
        workshop_id=data.workshop_id,
        name=data.name,
        description=data.description,
        total_score=total_score,
        passing_score=data.passing_score,
        duration_minutes=data.duration_minutes,
        config=json.dumps(data.config, ensure_ascii=False),
        status="DRAFT",
        is_generated=source_task is not None,
        created_by=user.id,
    )
    db.add(paper)
    await db.flush()
    version = PaperVersion(
        tenant_id=user.tenant_id,
        paper_id=paper.id,
        workshop_id=data.workshop_id,
        version_number=1,
        status="DRAFT",
        total_score=total_score,
        passing_score=data.passing_score,
        config=paper.config,
        created_by=user.id,
    )
    db.add(version)
    await db.flush()
    for item in data.questions:
        question = by_id[item.question_id]
        current = await db.scalar(
            select(QuestionVersion).where(
                QuestionVersion.question_id == question.id,
                QuestionVersion.version_number == question.current_version,
            )
        )
        if current is None:
            raise HTTPException(status_code=409, detail=f"题目 {question.id} 缺少版本记录")
        options = await current_options(db, question, current)
        db.add(
            PaperQuestion(
                tenant_id=user.tenant_id,
                paper_version_id=version.id,
                question_id=question.id,
                question_version_id=current.id,
                section_name=item.section_name,
                sort_order=item.sort_order,
                score=item.score,
                question_snapshot=json.dumps(await question_snapshot_with_image(db, question, current, options), ensure_ascii=False),
                manually_modified=question.manually_modified,
                created_by=user.id,
            )
        )
    _bind_generation_task_to_paper_version(source_task, paper, version, user)
    add_audit_log(
        db,
        user,
        "create",
        "paper_version",
        version.id,
        after={
            "question_count": len(data.questions),
            "generation_task_id": source_task.id if source_task else None,
            "paper_id": paper.id,
            "paper_version_id": version.id,
        },
    )
    await db.flush()
    return success(await _version_detail(db, version))


@router.post("/paper-versions/{version_id}/questions")
async def add_paper_questions(
    version_id: str,
    data: PaperQuestionsAdd,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="只有草稿试卷可以添加题目")
    rows = await _add_questions_to_version(db, user, version, data.questions)
    added_score = sum(row.score for row in rows)
    version.total_score = (version.total_score or 0) + added_score
    version.updated_by = user.id
    paper = await db.get(Paper, version.paper_id)
    if paper:
        paper.total_score = version.total_score
        paper.updated_by = user.id
    add_audit_log(
        db,
        user,
        "add_questions",
        "paper_version",
        version.id,
        after={"question_ids": [row.question_id for row in rows], "added_count": len(rows), "added_score": added_score},
    )
    await db.flush()
    return success(await _version_detail(db, version))


@router.get("/paper-versions/{version_id}")
async def get_paper_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    return success(await _version_detail(db, await _get_version(db, user, version_id)))


@router.patch("/paper-versions/{version_id}")
async def update_paper_version(
    version_id: str,
    data: PaperVersionUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="已进入审核或发布的试卷不可直接修改")
    paper = await db.get(Paper, version.paper_id)
    if paper is None or paper.deleted_at is not None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    before = await _version_detail(db, version)
    fields = data.model_fields_set
    total_score = await db.scalar(
        select(func.coalesce(func.sum(PaperQuestion.score), 0)).where(
            PaperQuestion.paper_version_id == version.id,
            PaperQuestion.deleted_at.is_(None),
        )
    ) or 0
    passing_score = data.passing_score if "passing_score" in fields else version.passing_score
    if passing_score > total_score:
        raise HTTPException(status_code=422, detail="合格分数不能高于试卷总分")
    if "name" in fields and data.name is not None:
        name = data.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="试卷名称不能为空")
        paper.name = name
    if "description" in fields:
        paper.description = data.description
    if "duration_minutes" in fields and data.duration_minutes is not None:
        paper.duration_minutes = data.duration_minutes
    if "passing_score" in fields and data.passing_score is not None:
        paper.passing_score = data.passing_score
        version.passing_score = data.passing_score
    paper.total_score = total_score
    version.total_score = total_score
    paper.updated_by = user.id
    version.updated_by = user.id
    await db.flush()
    after = await _version_detail(db, version)
    add_audit_log(
        db,
        user,
        "update",
        "paper_version",
        version.id,
        before={
            "name": before["name"],
            "description": before["description"],
            "passing_score": before["passing_score"],
            "total_score": before["total_score"],
            "duration_minutes": before["duration_minutes"],
            "config": before["config"],
        },
        after={
            "name": after["name"],
            "description": after["description"],
            "passing_score": after["passing_score"],
            "total_score": after["total_score"],
            "duration_minutes": paper.duration_minutes,
        },
    )
    return success(after)


@router.delete("/paper-versions/{version_id}")
async def delete_paper_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if await db.scalar(
        select(Exam.id).where(
            Exam.paper_version_id == version.id,
            Exam.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="试卷版本已被考试任务引用，不能删除")
    now = datetime.now(timezone.utc)
    detail = await _version_detail(db, version)
    rows = (
        await db.execute(
            select(PaperQuestion).where(
                PaperQuestion.paper_version_id == version.id,
                PaperQuestion.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    for row in rows:
        row.deleted_at = now
        row.updated_by = user.id
    version.status = "DISABLED"
    version.deleted_at = now
    version.updated_by = user.id
    remaining = await db.scalar(
        select(func.count()).select_from(PaperVersion).where(
            PaperVersion.paper_id == version.paper_id,
            PaperVersion.id != version.id,
            PaperVersion.deleted_at.is_(None),
        )
    ) or 0
    if remaining == 0:
        paper = await db.get(Paper, version.paper_id)
        if paper and paper.deleted_at is None:
            paper.status = "archived"
            paper.deleted_at = now
            paper.updated_by = user.id
    await _clear_generation_task_paper_binding(db, version, user)
    add_audit_log(db, user, "delete", "paper_version", version.id, before=detail)
    return success({"deleted": True, "id": version.id, "paper_deleted": remaining == 0})


@router.get("/paper-versions/{version_id}/preview")
async def preview_paper_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    return success(await _version_detail(db, await _get_version(db, user, version_id)))


@router.get("/paper-versions/{version_id}/export")
async def export_paper_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("paper.export"))],
):
    version = await _get_version(db, user, version_id)
    detail = await _version_detail(db, version, include_image_preview=False)
    source_ids = {
        item["snapshot"].get("source_document_id")
        for item in detail["questions"]
        if item["snapshot"].get("source_document_id")
    }
    documents = (
        await db.execute(
            select(Document).where(Document.id.in_(source_ids), Document.tenant_id == user.tenant_id)
        )
    ).scalars().all() if source_ids else []
    image_bytes_by_key = await _load_export_question_images(detail)
    content = build_paper_docx(detail, {item.id: item.title for item in documents}, image_bytes_by_key)
    safe_name = "".join(char if char not in '\\/:*?\"<>|' else "_" for char in detail["name"]).strip() or "生产培训试卷"
    file_name = f"{safe_name}-V{version.version_number}.docx"
    record = ExportRecord(
        tenant_id=user.tenant_id,
        workshop_id=version.workshop_id,
        export_type="PAPER_VERSION_WORD",
        status="COMPLETED",
        file_name=file_name,
        row_count=len(detail["questions"]),
        created_by=user.id,
    )
    db.add(record)
    await db.flush()
    add_audit_log(
        db,
        user,
        "export",
        "paper_version",
        version.id,
        after={"export_record_id": record.id, "question_count": len(detail["questions"]), "format": "docx"},
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}"},
    )


@router.patch("/paper-versions/{version_id}/questions/{paper_question_id}")
async def edit_paper_question(
    version_id: str,
    paper_question_id: str,
    data: PaperQuestionEdit,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="已进入审核或发布的试卷不可直接修改")
    item = await db.scalar(
        select(PaperQuestion).where(
            PaperQuestion.id == paper_question_id,
            PaperQuestion.paper_version_id == version.id,
            PaperQuestion.deleted_at.is_(None),
        )
    )
    if item is None:
        raise HTTPException(status_code=404, detail="试卷题目不存在")
    question = await db.get(Question, item.question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    snapshot = parse_json(item.question_snapshot, {})
    fields = data.model_fields_set
    options = data.options if "options" in fields else snapshot.get("options", [])
    question.current_version += 1
    question.stem = data.stem if "stem" in fields else question.stem
    question.answer = (
        json.dumps(data.answer, ensure_ascii=False) if "answer" in fields else question.answer
    )
    question.accepted_answers = (
        json.dumps(data.accepted_answers or [], ensure_ascii=False)
        if "accepted_answers" in fields
        else question.accepted_answers
    )
    question.analysis = data.analysis if "analysis" in fields else question.analysis
    question.score = data.score if data.score is not None else question.score
    question.manually_modified = True
    question.updated_by = user.id
    new_version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=question.id,
        version_number=question.current_version,
        question_type=question.question_type,
        stem=question.stem,
        options=json.dumps(options, ensure_ascii=False),
        answer=question.answer,
        accepted_answers=question.accepted_answers,
        analysis=question.analysis,
        difficulty=question.difficulty,
        score=question.score,
        change_note="试卷编辑器手工修改",
        source_document_id=question.source_document_id,
        source_document_version_id=question.source_document_version_id,
        source_page=question.source_page,
        source_quote=question.source_quote,
        created_by=user.id,
    )
    db.add(new_version)
    await db.flush()
    if data.score is not None:
        item.score = data.score
    if data.sort_order is not None:
        item.sort_order = data.sort_order
    item.question_version_id = new_version.id
    item.question_snapshot = json.dumps(await question_snapshot_with_image(db, question, new_version, options), ensure_ascii=False)
    item.manually_modified = True
    item.updated_by = user.id
    version.total_score = await db.scalar(
        select(func.coalesce(func.sum(PaperQuestion.score), 0)).where(
            PaperQuestion.paper_version_id == version.id, PaperQuestion.deleted_at.is_(None)
        )
    )
    add_audit_log(db, user, "edit", "paper_question", item.id, before=snapshot, after=parse_json(item.question_snapshot, {}))
    return success(await _version_detail(db, version))


@router.delete("/paper-versions/{version_id}/questions/{paper_question_id}")
async def delete_paper_question(
    version_id: str,
    paper_question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="只有草稿试卷可以删除题目")
    item = await db.get(PaperQuestion, paper_question_id)
    if item is None or item.paper_version_id != version.id or item.deleted_at is not None:
        raise HTTPException(status_code=404, detail="试卷题目不存在")
    item.deleted_at = datetime.now(timezone.utc)
    item.updated_by = user.id
    version.total_score = max(0, version.total_score - item.score)
    add_audit_log(db, user, "delete", "paper_question", item.id)
    return success({"deleted": True, "total_score": version.total_score})


@router.post("/paper-versions/{version_id}/submit-review")
async def submit_paper_review(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "DRAFT":
        raise HTTPException(status_code=409, detail="只有草稿可以提交审核")
    count = await db.scalar(
        select(func.count()).select_from(PaperQuestion).where(
            PaperQuestion.paper_version_id == version.id, PaperQuestion.deleted_at.is_(None)
        )
    )
    if not count:
        raise HTTPException(status_code=409, detail="空试卷不能提交审核")
    version.status = "REVIEWING"
    version.updated_by = user.id
    add_audit_log(db, user, "submit_review", "paper_version", version.id)
    return success({"id": version.id, "status": version.status})


@router.post("/paper-versions/{version_id}/publish")
async def publish_paper_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    version = await _get_version(db, user, version_id)
    if version.status != "REVIEWING":
        raise HTTPException(status_code=409, detail="试卷必须先提交审核")
    version.status = "PUBLISHED"
    version.published_by = user.id
    version.published_at = datetime.now(timezone.utc)
    version.updated_by = user.id
    paper = await db.get(Paper, version.paper_id)
    if paper:
        paper.status = "PUBLISHED"
        paper.current_version = version.version_number
        paper.updated_by = user.id
    add_audit_log(db, user, "publish", "paper_version", version.id)
    return success({"id": version.id, "status": version.status, "published_at": version.published_at})


@router.post("/paper-versions/{version_id}/copy")
async def copy_paper_version(
    version_id: str,
    data: PaperVersionCopy,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    source = await _get_version(db, user, version_id)
    number = (
        await db.scalar(select(func.max(PaperVersion.version_number)).where(PaperVersion.paper_id == source.paper_id))
        or 0
    ) + 1
    target_config = _config_for_copied_paper(source.config)
    target = PaperVersion(
        tenant_id=user.tenant_id,
        paper_id=source.paper_id,
        workshop_id=source.workshop_id,
        version_number=number,
        status="DRAFT",
        total_score=source.total_score,
        passing_score=source.passing_score,
        config=target_config,
        change_note=data.change_note,
        created_by=user.id,
    )
    db.add(target)
    await db.flush()
    rows = (
        await db.execute(
            select(PaperQuestion).where(
                PaperQuestion.paper_version_id == source.id, PaperQuestion.deleted_at.is_(None)
            )
        )
    ).scalars().all()
    for row in rows:
        db.add(
            PaperQuestion(
                tenant_id=user.tenant_id,
                paper_version_id=target.id,
                question_id=row.question_id,
                question_version_id=row.question_version_id,
                section_name=row.section_name,
                sort_order=row.sort_order,
                score=row.score,
                question_snapshot=row.question_snapshot,
                manually_modified=row.manually_modified,
                created_by=user.id,
            )
        )
    paper = await db.get(Paper, source.paper_id)
    if paper:
        paper.current_version = number
        paper.status = "DRAFT"
    add_audit_log(db, user, "copy", "paper_version", target.id, after={"source_version_id": source.id})
    await db.flush()
    return success(await _version_detail(db, target))


async def _regenerate(
    db: AsyncSession,
    user: User,
    version: PaperVersion,
    request: QuestionRegenerateRequest,
    *,
    question_type: str | None = None,
    paper_question_id: str | None = None,
) -> dict:
    query = select(PaperQuestion).where(
        PaperQuestion.paper_version_id == version.id, PaperQuestion.deleted_at.is_(None)
    )
    if question_type:
        query = query.where(PaperQuestion.section_name == question_type)
    if paper_question_id:
        query = query.where(PaperQuestion.id == paper_question_id)
    rows = (await db.execute(query.order_by(PaperQuestion.sort_order))).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="没有符合条件的题目")
    regenerated, skipped = [], []
    for row in rows:
        changed = await regenerate_paper_question(
            db, user, row, preserve_manual_changes=request.preserve_manual_changes
        )
        (regenerated if changed else skipped).append(row.id)
    add_audit_log(
        db,
        user,
        "regenerate",
        "paper_version",
        version.id,
        after={"regenerated": regenerated, "skipped_manual": skipped},
        reason=request.instruction,
    )
    return {"regenerated": regenerated, "skipped_manual": skipped}


@router.post("/paper-versions/{version_id}/questions/{paper_question_id}/regenerate")
async def regenerate_single_question(
    version_id: str,
    paper_question_id: str,
    data: QuestionRegenerateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    _legacy_paper_regeneration_disabled()
    return success(
        await _regenerate(
            db, user, await _get_version(db, user, version_id), data, paper_question_id=paper_question_id
        )
    )


@router.post("/paper-versions/{version_id}/question-types/{question_type}/regenerate")
async def regenerate_question_type(
    version_id: str,
    question_type: str,
    data: QuestionRegenerateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    _legacy_paper_regeneration_disabled()
    return success(
        await _regenerate(
            db, user, await _get_version(db, user, version_id), data, question_type=question_type
        )
    )


@router.post("/paper-versions/{version_id}/regenerate")
async def regenerate_whole_paper(
    version_id: str,
    data: QuestionRegenerateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    _legacy_paper_regeneration_disabled()
    return success(await _regenerate(db, user, await _get_version(db, user, version_id), data))
