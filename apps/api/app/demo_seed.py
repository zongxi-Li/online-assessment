"""Idempotent demo data for the workshop training and examination flow."""

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select

from app.core.security import hash_password
from app.database import async_session_factory
from app.models.access import WorkerProfile
from app.models.content import Document, DocumentVersion
from app.models.exam import Exam, ExamAnswer, ExamAttempt
from app.models.identity import Role, Tenant, User
from app.models.operations import (
    ExamParticipant,
    ExamResult,
    ExamTarget,
    PaperQuestion,
    PaperVersion,
    QuestionResult,
)
from app.models.paper import Paper
from app.models.question import Question, QuestionVersion
from app.models.question_detail import QuestionAcceptedAnswer, QuestionOption
from app.models.training import DocumentChunk
from app.models.workforce import Position, Team, Workshop
from app.seed import seed as bootstrap_seed
from app.services.document_question_service import question_snapshot
from app.services.grading_service import grade_snapshot_attempt
from app.services.storage_service import put_object

TENANT_ID = "default-tenant"
DEMO_PASSWORD = "demo123456"


async def _create_once(db, model, object_id: str, **values):
    obj = await db.get(model, object_id)
    if obj is None:
        obj = model(id=object_id, **values)
        db.add(obj)
        await db.flush()
        return obj, True
    return obj, False


async def _upsert_demo_user(
    db,
    *,
    user_id: str,
    username: str,
    display_name: str,
    role: Role,
    workshop_id: str,
    team_id: str | None = None,
    position_id: str | None = None,
    employee_no: str | None = None,
    phone: str | None = None,
) -> User:
    user = await db.scalar(select(User).where(or_(User.id == user_id, User.username == username)))
    if user is None:
        user = User(id=user_id, tenant_id=TENANT_ID, username=username, display_name=display_name)
        db.add(user)
    user.display_name = display_name
    user.hashed_password = hash_password(DEMO_PASSWORD)
    user.status = "ACTIVE"
    user.role_id = role.id
    user.role_code = role.code
    user.user_type = "workshop_admin" if role.code == "WORKSHOP_ADMIN" else "worker"
    user.permissions = role.permissions
    user.workshop_id = workshop_id
    user.team_id = team_id
    user.position_id = position_id
    user.employee_no = employee_no
    user.phone = phone
    await db.flush()
    return user


async def _upsert_demo_worker_profile(
    db,
    *,
    profile_id: str,
    user: User,
    real_name: str,
    phone: str,
) -> WorkerProfile:
    profile = await db.get(WorkerProfile, profile_id)
    if profile is None:
        profile = WorkerProfile(id=profile_id, tenant_id=TENANT_ID, employee_no=user.username)
        db.add(profile)
    profile.employee_no = user.username
    profile.real_name = real_name
    profile.phone = phone
    profile.workshop_id = user.workshop_id
    profile.team_id = user.team_id
    profile.position_id = user.position_id
    profile.user_id = user.id
    profile.employment_status = "ACTIVE"
    profile.activation_status = "ACTIVE"
    profile.created_by = user.created_by
    profile.updated_by = user.id
    await db.flush()
    return profile


QUESTION_DEFINITIONS = [
    {
        "key": "single",
        "type": "single_choice",
        "stem": "进行紧固件检查前，首先应确认什么？",
        "options": [
            {"key": "A", "text": "设备已停机并处于安全状态"},
            {"key": "B", "text": "下一工序已经开工"},
            {"key": "C", "text": "包装材料已经到位"},
        ],
        "answer": {"selected_keys": ["A"]},
        "accepted": [],
        "score": 15.0,
        "difficulty": 0.3,
        "quote": "作业前必须停机并确认设备处于安全状态。",
        "analysis": "资料明确要求作业前先停机并确认安全状态。",
    },
    {
        "key": "multiple",
        "type": "multiple_choice",
        "stem": "紧固件检查应包含哪些项目？",
        "options": [
            {"key": "A", "text": "数量齐全"},
            {"key": "B", "text": "无松动"},
            {"key": "C", "text": "防松标记清晰完整"},
            {"key": "D", "text": "异常后直接流转"},
        ],
        "answer": {"selected_keys": ["A", "B", "C"]},
        "accepted": [],
        "score": 20.0,
        "difficulty": 0.5,
        "quote": "紧固件检查应确认数量齐全、无松动，防松标记清晰完整。",
        "analysis": "数量、松动状态和防松标记均属于资料规定的检查项目。",
    },
    {
        "key": "boolean",
        "type": "true_false",
        "stem": "发现紧固件松动后，可以先流转到下一工序再处理。",
        "options": [],
        "answer": {"value": False},
        "accepted": [],
        "score": 10.0,
        "difficulty": 0.3,
        "quote": "发现紧固件松动、缺失或防松标记断裂时，必须停止流转并上报负责人。",
        "analysis": "发现异常必须停止流转并上报，题干表述错误。",
    },
    {
        "key": "blank",
        "type": "fill_blank",
        "stem": "扭矩扳手使用前，应确认其______在有效期内。",
        "options": [],
        "answer": {"blanks": ["校准"]},
        "accepted": ["计量校准", "校验"],
        "score": 15.0,
        "difficulty": 0.5,
        "quote": "扭矩扳手使用前必须确认校准在有效期内，并核对作业图纸规定的扭矩参数。",
        "analysis": "资料要求确认扭矩扳手的校准有效期。",
    },
    {
        "key": "ordering",
        "type": "ordering",
        "stem": "请按资料规定排列装配检验步骤。",
        "options": [
            {"key": "A", "text": "停机隔离"},
            {"key": "B", "text": "确认图纸和扭矩参数"},
            {"key": "C", "text": "执行紧固件检查"},
            {"key": "D", "text": "记录检查结果"},
            {"key": "E", "text": "合格后流转"},
        ],
        "answer": {"order": ["A", "B", "C", "D", "E"]},
        "accepted": [],
        "score": 20.0,
        "difficulty": 0.8,
        "quote": "标准检查顺序为：停机隔离、确认图纸和扭矩参数、执行紧固件检查、记录检查结果、合格后流转。",
        "analysis": "按照资料给出的标准检查顺序排列。",
    },
    {
        "key": "scenario",
        "type": "scenario_choice",
        "stem": "检查中发现防松标记断裂，正确的处理方式是什么？",
        "options": [
            {"key": "A", "text": "停止流转并上报负责人"},
            {"key": "B", "text": "擦除标记后继续流转"},
            {"key": "C", "text": "等待下一班组处理"},
        ],
        "answer": {"selected_keys": ["A"]},
        "accepted": [],
        "score": 20.0,
        "difficulty": 0.5,
        "quote": "发现紧固件松动、缺失或防松标记断裂时，必须停止流转并上报负责人。",
        "analysis": "防松标记断裂属于必须停止流转并上报的异常。",
    },
]


async def _seed_question(db, definition: dict, document: Document, version: DocumentVersion, admin: User):
    question_id = f"demo-question-{definition['key']}"
    question, created = await _create_once(
        db,
        Question,
        question_id,
        tenant_id=TENANT_ID,
        workshop_id=document.workshop_id,
        question_type=definition["type"],
        stem=definition["stem"],
        answer=json.dumps(definition["answer"], ensure_ascii=False),
        accepted_answers=json.dumps(definition["accepted"], ensure_ascii=False),
        analysis=definition["analysis"],
        difficulty=definition["difficulty"],
        score=definition["score"],
        status="published",
        source="manual",
        source_document_id=document.id,
        source_document_version_id=version.id,
        source_page=1,
        source_quote=definition["quote"],
        is_ai_generated=False,
        created_by=admin.id,
    )
    version_id = f"demo-qv-{definition['key']}"
    question_version, _ = await _create_once(
        db,
        QuestionVersion,
        version_id,
        tenant_id=TENANT_ID,
        question_id=question.id,
        version_number=1,
        question_type=definition["type"],
        stem=definition["stem"],
        options=json.dumps(definition["options"], ensure_ascii=False),
        answer=json.dumps(definition["answer"], ensure_ascii=False),
        accepted_answers=json.dumps(definition["accepted"], ensure_ascii=False),
        analysis=definition["analysis"],
        difficulty=definition["difficulty"],
        score=definition["score"],
        change_note="初始化演示题目",
        source_document_id=document.id,
        source_document_version_id=version.id,
        source_page=1,
        source_quote=definition["quote"],
        created_by=admin.id,
    )
    if created:
        for index, option in enumerate(definition["options"]):
            db.add(
                QuestionOption(
                    id=f"demo-option-{definition['key']}-{option['key'].lower()}",
                    tenant_id=TENANT_ID,
                    question_id=question.id,
                    question_version_id=question_version.id,
                    option_key=option["key"],
                    content=option["text"],
                    sort_order=index,
                    created_by=admin.id,
                )
            )
        for index, accepted in enumerate(definition["accepted"]):
            db.add(
                QuestionAcceptedAnswer(
                    id=f"demo-accepted-{definition['key']}-{index}",
                    tenant_id=TENANT_ID,
                    question_id=question.id,
                    question_version_id=question_version.id,
                    blank_index=0,
                    answer_text=accepted,
                    normalized_text=accepted.strip().casefold(),
                    created_by=admin.id,
                )
            )
        await db.flush()
    return question, question_version, definition["options"]


async def seed_demo() -> None:
    await bootstrap_seed()
    now = datetime.now(timezone.utc)
    source_text = """装配检验作业指导书（演示资料）
1. 作业前必须停机并确认设备处于安全状态。
2. 紧固件检查应确认数量齐全、无松动，防松标记清晰完整。
3. 扭矩扳手使用前必须确认校准在有效期内，并核对作业图纸规定的扭矩参数。
4. 标准检查顺序为：停机隔离、确认图纸和扭矩参数、执行紧固件检查、记录检查结果、合格后流转。
5. 发现紧固件松动、缺失或防松标记断裂时，必须停止流转并上报负责人。
6. 所有检查结果必须真实记录，检验合格后方可流转到下一工序。"""
    source_bytes = source_text.encode("utf-8")
    storage_key = "demo/training/assembly-inspection-v1.txt"
    await put_object(storage_key, source_bytes, "text/plain; charset=utf-8")

    async with async_session_factory() as db:
        tenant = await db.get(Tenant, TENANT_ID)
        admin = await db.scalar(select(User).where(User.tenant_id == TENANT_ID, User.role_code == "SYSTEM_ADMIN"))
        manager_role = await db.scalar(
            select(Role).where(Role.tenant_id == TENANT_ID, Role.code == "WORKSHOP_ADMIN")
        )
        worker_role = await db.scalar(select(Role).where(Role.tenant_id == TENANT_ID, Role.code == "WORKER"))
        if not all((tenant, admin, manager_role, worker_role)):
            raise RuntimeError("基础租户、管理员或角色未初始化")

        workshop, _ = await _create_once(
            db,
            Workshop,
            "demo-workshop-assembly",
            tenant_id=TENANT_ID,
            name="装配测试车间",
            code="DEMO-ASSEMBLY",
            description="用于初步功能验证的演示车间",
            status="ACTIVE",
            created_by=admin.id,
        )
        assembler, _ = await _create_once(
            db,
            Position,
            "demo-position-assembler",
            tenant_id=TENANT_ID,
            name="装配操作员",
            code="DEMO-ASSEMBLER",
            description="演示装配岗位",
            status="ACTIVE",
            created_by=admin.id,
        )
        inspector, _ = await _create_once(
            db,
            Position,
            "demo-position-inspector",
            tenant_id=TENANT_ID,
            name="质量检验员",
            code="DEMO-INSPECTOR",
            description="演示检验岗位",
            status="ACTIVE",
            created_by=admin.id,
        )
        team, _ = await _create_once(
            db,
            Team,
            "demo-team-assembly-a",
            tenant_id=TENANT_ID,
            workshop_id=workshop.id,
            name="装配一班",
            code="DEMO-A",
            description="用于演示考试下发的班组",
            status="ACTIVE",
            created_by=admin.id,
        )
        manager = await _upsert_demo_user(
            db,
            user_id="demo-manager-assembly",
            username="demo_manager",
            display_name="装配车间负责人",
            role=manager_role,
            workshop_id=workshop.id,
        )
        worker_one = await _upsert_demo_user(
            db,
            user_id="demo-worker-001",
            username="DEMO001",
            display_name="演示工人一",
            role=worker_role,
            workshop_id=workshop.id,
            team_id=team.id,
            position_id=assembler.id,
            employee_no="DEMO001",
            phone="13800008001",
        )
        worker_two = await _upsert_demo_user(
            db,
            user_id="demo-worker-002",
            username="DEMO002",
            display_name="演示工人二",
            role=worker_role,
            workshop_id=workshop.id,
            team_id=team.id,
            position_id=inspector.id,
            employee_no="DEMO002",
            phone="13800008002",
        )
        await _upsert_demo_worker_profile(
            db,
            profile_id="demo-worker-profile-001",
            user=worker_one,
            real_name="演示工人一",
            phone="13800008001",
        )
        await _upsert_demo_worker_profile(
            db,
            profile_id="demo-worker-profile-002",
            user=worker_two,
            real_name="演示工人二",
            phone="13800008002",
        )
        workshop.manager_id = manager.id
        team.manager_id = manager.id

        document, _ = await _create_once(
            db,
            Document,
            "demo-document-assembly-v1",
            tenant_id=TENANT_ID,
            workshop_id=workshop.id,
            position_ids=json.dumps([assembler.id, inspector.id]),
            product_models=json.dumps(["演示通用型号"], ensure_ascii=False),
            file_version="1.0",
            title="装配检验作业指导书（演示）",
            file_type="txt",
            file_size=len(source_bytes),
            file_hash=hashlib.sha256(source_bytes).hexdigest(),
            original_filename="装配检验作业指导书-演示.txt",
            storage_key=storage_key,
            status="PARSED",
            parsed_text=source_text,
            enabled=True,
            page_count=1,
            created_by=admin.id,
        )
        document_version, _ = await _create_once(
            db,
            DocumentVersion,
            "demo-document-version-v1",
            tenant_id=TENANT_ID,
            document_id=document.id,
            version_number=1,
            storage_key=storage_key,
            file_hash=document.file_hash,
            extracted_text=source_text,
            page_count=1,
            parsed_status="PARSED",
        )
        await _create_once(
            db,
            DocumentChunk,
            "demo-document-chunk-v1",
            tenant_id=TENANT_ID,
            document_id=document.id,
            document_version_id=document_version.id,
            workshop_id=workshop.id,
            chunk_index=0,
            page_number=1,
            content=source_text,
            content_hash=hashlib.sha256(source_bytes).hexdigest(),
            created_by=admin.id,
        )

        seeded_questions = []
        for definition in QUESTION_DEFINITIONS:
            seeded_questions.append(await _seed_question(db, definition, document, document_version, admin))

        total_score = sum(definition["score"] for definition in QUESTION_DEFINITIONS)
        paper, _ = await _create_once(
            db,
            Paper,
            "demo-paper-assembly-v1",
            tenant_id=TENANT_ID,
            workshop_id=workshop.id,
            name="装配检验基础考试（演示）",
            description="覆盖六种客观题型的演示试卷",
            total_score=total_score,
            passing_score=60,
            duration_minutes=30,
            status="PUBLISHED",
            current_version=1,
            version=1,
            is_generated=False,
            config=json.dumps({"document_ids": [document.id]}, ensure_ascii=False),
            created_by=admin.id,
        )
        paper_version, _ = await _create_once(
            db,
            PaperVersion,
            "demo-paper-version-v1",
            tenant_id=TENANT_ID,
            paper_id=paper.id,
            workshop_id=workshop.id,
            version_number=1,
            status="PUBLISHED",
            total_score=total_score,
            passing_score=60,
            config=paper.config,
            change_note="初始化演示版本",
            published_by=admin.id,
            published_at=now,
            created_by=admin.id,
        )
        paper_questions = []
        for index, (question, question_version, options) in enumerate(seeded_questions):
            paper_question, _ = await _create_once(
                db,
                PaperQuestion,
                f"demo-paper-question-{QUESTION_DEFINITIONS[index]['key']}",
                tenant_id=TENANT_ID,
                paper_version_id=paper_version.id,
                question_id=question.id,
                question_version_id=question_version.id,
                section_name=question.question_type,
                sort_order=index,
                score=question.score,
                question_snapshot=json.dumps(question_snapshot(question, question_version, options), ensure_ascii=False),
                manually_modified=False,
                created_by=admin.id,
            )
            paper_questions.append(paper_question)
        await db.flush()

        snapshot_items = [
            {
                "paper_question_id": item.id,
                "question_id": item.question_id,
                "sort_order": item.sort_order,
                "section_name": item.section_name,
                "score": item.score,
                "question": json.loads(item.question_snapshot),
            }
            for item in paper_questions
        ]
        exam, exam_created = await _create_once(
            db,
            Exam,
            "demo-exam-task-v1",
            tenant_id=TENANT_ID,
            paper_id=paper.id,
            paper_version_id=paper_version.id,
            workshop_id=workshop.id,
            name="装配一班月度检验考试（演示）",
            description="工人一待作答，工人二已完成，可同时测试答题和统计功能",
            exam_type="formal",
            status="IN_PROGRESS",
            start_time=now - timedelta(days=1),
            end_time=now + timedelta(days=30),
            duration_minutes=30,
            max_attempts=2,
            allow_retake=True,
            passing_score=60,
            is_timed=True,
            show_result_immediately=True,
            allow_review=True,
            show_answers=True,
            shuffle_questions=False,
            shuffle_options=False,
            multiple_choice_scoring="PARTIAL_NO_WRONG",
            ordering_scoring="POSITION_RATIO",
            exam_snapshot=json.dumps(
                {
                    "paper_id": paper.id,
                    "paper_version_id": paper_version.id,
                    "paper_name": paper.name,
                    "version_number": 1,
                    "total_score": total_score,
                    "items": snapshot_items,
                },
                ensure_ascii=False,
            ),
            total_participants=2,
            submitted_count=0,
            created_by=admin.id,
        )
        if not exam_created and exam.status not in {"CLOSED", "CANCELLED", "FINISHED"}:
            exam.end_time = now + timedelta(days=30)
        await _create_once(
            db,
            ExamTarget,
            "demo-exam-target-team",
            tenant_id=TENANT_ID,
            exam_id=exam.id,
            target_type="TEAM",
            target_id=team.id,
            created_by=admin.id,
        )
        participants = []
        for worker in (worker_one, worker_two):
            participant, _ = await _create_once(
                db,
                ExamParticipant,
                f"demo-participant-{worker.username}",
                tenant_id=TENANT_ID,
                exam_id=exam.id,
                user_id=worker.id,
                workshop_id=workshop.id,
                team_id=team.id,
                position_id=worker.position_id,
                status="NOT_STARTED",
                allowed_attempts=2,
                assigned_at=now - timedelta(days=1),
                created_by=admin.id,
            )
            participants.append(participant)

        completed_participant = participants[1]
        attempt, _ = await _create_once(
            db,
            ExamAttempt,
            "demo-attempt-worker02-v1",
            tenant_id=TENANT_ID,
            exam_id=exam.id,
            user_id=worker_two.id,
            participant_id=completed_participant.id,
            attempt_number=1,
            status="submitted",
            started_at=now - timedelta(hours=1),
            deadline=now - timedelta(minutes=30),
            submitted_at=now - timedelta(minutes=53),
            spent_seconds=420,
            answer_version=1,
            grading_status="pending",
            idempotency_key="demo-seed-submission",
            created_by=worker_two.id,
        )
        for index, item in enumerate(snapshot_items):
            await _create_once(
                db,
                ExamAnswer,
                f"demo-answer-worker02-{index}",
                tenant_id=TENANT_ID,
                attempt_id=attempt.id,
                paper_question_id=item["paper_question_id"],
                question_id=item["question_id"],
                answer=json.dumps(item["question"]["answer"], ensure_ascii=False),
                client_seq=1,
                saved_at=attempt.submitted_at,
                created_by=worker_two.id,
            )
        await db.flush()
        result = await db.scalar(select(ExamResult).where(ExamResult.attempt_id == attempt.id))
        if result is not None and result.total_score < total_score:
            await db.execute(delete(QuestionResult).where(QuestionResult.attempt_id == attempt.id))
            await db.delete(result)
            await db.flush()
            result = None
        if result is None:
            await grade_snapshot_attempt(db, attempt, exam)
        exam.submitted_count = max(exam.submitted_count, 1)
        await db.commit()

    print("演示数据初始化完成")
    print("车间负责人: demo_manager / demo123456")
    print("待考试工人: DEMO001 / demo123456")
    print("已有成绩工人: DEMO002 / demo123456")


if __name__ == "__main__":
    asyncio.run(seed_demo())
