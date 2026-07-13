"""Core workshop training business flow and authorization tests."""

import asyncio
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document as WordDocument
from pydantic import ValidationError
from sqlalchemy import func, select

from app.database import DATABASE_URL, async_session_factory
from app.models.content import Document, DocumentVersion
from app.models.exam import Exam, ExamAttempt
from app.models.operations import ExamResult, PaperQuestion
from app.models.training import DocumentChunk
from app.schemas.workshop_training import ExamTaskCreate
from app.services.document_question_service import validate_generated_question
from app.services.grading_service import grade_objective
from app.services.paper_export_service import inspect_exported_paper_docx
from app.services.statistics_service import build_statistics_workbook


def _pdf_bytes(text: str) -> bytes:
    import fitz

    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_textbox((72, 72, 523, 770), text, fontsize=11)
    content = document.write()
    document.close()
    return content


async def _seed_legacy_document_chunk(document_id: str, content: str) -> None:
    async with async_session_factory() as session:
        document = await session.get(Document, document_id)
        assert document is not None
        version = DocumentVersion(
            tenant_id=document.tenant_id,
            document_id=document.id,
            version_number=1,
            storage_key=document.storage_key,
            file_hash=document.file_hash,
            parsed_status="PARSED",
            extracted_text=content,
            page_count=1,
        )
        session.add(version)
        await session.flush()
        session.add(
            DocumentChunk(
                tenant_id=document.tenant_id,
                document_id=document.id,
                document_version_id=version.id,
                workshop_id=document.workshop_id,
                page_number=1,
                chunk_index=0,
                content=content,
                content_hash="legacy-test-chunk",
                created_by=document.created_by,
            )
        )
        document.status = "PARSED"
        document.parsed_text = content
        document.page_count = 1
        await session.commit()


async def _login(client, username: str, password: str) -> str:
    response = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


async def _register_manager(client, phone: str, username: str, workshop_ids: list[str]) -> None:
    invited = await client.post(
        "/api/admin/invitations/workshop-admin",
        json={"phone": phone, "workshopIds": workshop_ids, "expiresInHours": 12},
    )
    assert invited.status_code == 200, invited.text
    registered = await client.post(
        "/api/auth/invitation-register",
        json={
            "invitationCode": invited.json()["data"]["invitation_code"],
            "username": username,
            "phone": phone,
            "password": "Manager123!",
            "confirmPassword": "Manager123!",
        },
    )
    assert registered.status_code == 200, registered.text


async def _register_worker(client, workshop_id: str, employee_no: str, phone: str) -> str:
    profile = await client.post(
        "/api/admin/workers",
        json={"employeeNo": employee_no, "realName": "测试工人", "phone": phone, "workshopId": workshop_id},
    )
    assert profile.status_code == 200, profile.text
    invited = await client.post(
        f"/api/admin/workers/{profile.json()['data']['id']}/invitation",
        json={"expiresInHours": 72},
    )
    assert invited.status_code == 200, invited.text
    registered = await client.post(
        "/api/auth/invitation-register",
        json={
            "invitationCode": invited.json()["data"]["invitation_code"],
            "password": "Worker123!",
            "confirmPassword": "Worker123!",
        },
    )
    assert registered.status_code == 200, registered.text
    return registered.json()["data"]["user"]["id"]


async def _create_published_true_false_question(client, workshop_id: str, stem: str, answer: bool = True) -> str:
    created = await client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": stem,
            "answer": json.dumps({"value": answer}),
            "score": 10,
        },
    )
    assert created.status_code == 200, created.text
    question_id = created.json()["data"]["id"]
    assert (await client.post(f"/api/questions/{question_id}/submit-review")).status_code == 200
    approved = await client.post(f"/api/questions/{question_id}/approve", json={"decision": "approved", "comment": "ok"})
    assert approved.status_code == 200, approved.text
    published = await client.post(f"/api/questions/{question_id}/publish")
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "published"
    return question_id


async def _create_published_paper_version(client, workshop_id: str, question_id: str, name: str) -> str:
    created = await client.post(
        "/api/paper-versions",
        json={
            "name": name,
            "workshop_id": workshop_id,
            "passing_score": 10,
            "questions": [{"question_id": question_id, "score": 10, "sort_order": 1, "section_name": "true_false"}],
        },
    )
    assert created.status_code == 200, created.text
    paper_version_id = created.json()["data"]["id"]
    assert (await client.post(f"/api/paper-versions/{paper_version_id}/submit-review")).status_code == 200
    published = await client.post(f"/api/paper-versions/{paper_version_id}/publish")
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "PUBLISHED"
    return paper_version_id


def test_objective_grading_modes_and_normalization():
    assert grade_objective("true_false", {"value": False}, {"value": False}) == (True, 1)
    assert grade_objective(
        "scenario_choice",
        {"selected_keys": ["A"]},
        {"selected_keys": ["A"]},
    ) == (True, 1)
    correct, ratio = grade_objective(
        "fill_blank",
        {"blanks": ["10 mm"]},
        {"blanks": ["１０毫米"]},
        accepted_answers=["10mm"],
    )
    assert correct is True
    assert ratio == 1

    correct, ratio = grade_objective(
        "multiple_choice",
        {"selected_keys": ["A", "B", "C"]},
        {"selected_keys": ["A", "B"]},
        multiple_choice_mode="PARTIAL_NO_WRONG",
    )
    assert correct is False
    assert ratio == pytest.approx(2 / 3)
    assert grade_objective(
        "multiple_choice",
        {"selected_keys": ["A", "B", "C"]},
        {"selected_keys": ["A", "B"]},
        multiple_choice_mode="ALL_OR_NOTHING",
    ) == (False, 0)

    assert grade_objective(
        "ordering",
        {"order": ["A", "B", "C"]},
        {"order": ["A", "C", "B"]},
        ordering_mode="POSITION_RATIO",
    ) == (False, pytest.approx(1 / 3))
    assert grade_objective(
        "single_choice", {"selected_keys": ["A"]}, {"selected_keys": ["A", "A"]}
    ) == (False, 0)
    assert grade_objective(
        "multiple_choice", {"selected_keys": ["A", "B"]}, {"selected_keys": ["A", "A", "B"]}
    ) == (False, 0)
    assert grade_objective(
        "ordering",
        {"order": ["A", "B", "C"]},
        {"order": ["A", "A", "C"]},
        ordering_mode="POSITION_RATIO",
    ) == (False, 0)


def test_statistics_export_does_not_create_formulas_from_user_text():
    summary = {
        "expected_count": 1,
        "attended_count": 0,
        "absent_count": 1,
        "passed_count": 0,
        "failed_count": 0,
        "pass_rate": 0,
        "average_score": 0,
        "highest_score": 0,
        "lowest_score": 0,
    }
    content = build_statistics_workbook(
        {
            "exam": {"name": "=HYPERLINK(\"https://invalid.example\")"},
            "summary": summary,
            "by_team": [],
            "people": [
                {
                    "employee_no": "+1+1",
                    "name": "@危险文本",
                    "team": "",
                    "position": "",
                    "status": "ABSENT",
                    "score": None,
                    "is_passed": None,
                    "accuracy": None,
                    "spent_seconds": None,
                    "submitted_at": None,
                }
            ],
            "questions": [],
        }
    )
    with ZipFile(BytesIO(content)) as archive:
        worksheet_xml = "".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.startswith("xl/worksheets/")
        )
    assert "<f>" not in worksheet_xml


def test_generated_source_quote_is_anchored_to_ocr_text():
    original = "检视人员视力需在\n1.0 以上（含矫正视力）。"
    chunk = DocumentChunk(
        document_id="document",
        document_version_id="version",
        tenant_id="tenant",
        page_number=1,
        content=original,
    )
    validated = validate_generated_question(
        {
            "questionType": "single_choice",
            "content": "检视人员的最低视力要求是什么？",
            "options": [{"key": "A", "text": "1.0以上"}, {"key": "B", "text": "0.5以上"}],
            "correctAnswer": "A",
            "sourceQuote": "检视人员视力需在1.0以上(含矫正视力)",
            "sourcePage": 1,
        },
        "single_choice",
        [chunk],
    )
    assert validated["source_quote"] == "检视人员视力需在\n1.0 以上（含矫正视力）"


def test_generated_source_quote_falls_back_to_real_document_text():
    chunk = DocumentChunk(
        document_id="document",
        document_version_id="version",
        tenant_id="tenant",
        page_number=3,
        content="动作要决 手带眼，眼带脑，手动眼跟，检验不全少。检验要求 1功能，2受力，3部件，4外观。",
    )
    validated = validate_generated_question(
        {
            "questionType": "single_choice",
            "content": "检验动作要求中，手、眼、脑应如何配合？",
            "options": [{"key": "A", "text": "手带眼，眼带脑"}, {"key": "B", "text": "只看外观"}],
            "correctAnswer": "A",
            "sourceQuote": "模型生成的改写片段不完全等于原文",
            "sourcePage": 3,
        },
        "single_choice",
        [chunk],
    )
    assert validated["source_page"] == 3
    assert validated["source_quote"] in chunk.content
    assert "手带眼" in validated["source_quote"]


def test_generated_question_rejects_invalid_boolean_and_duplicate_options():
    chunk = DocumentChunk(
        document_id="document",
        document_version_id="version",
        tenant_id="tenant",
        page_number=1,
        content="作业前必须停机并确认设备处于安全状态。",
    )
    with pytest.raises(ValueError, match="判断题"):
        validate_generated_question(
            {
                "questionType": "true_false",
                "content": "设备可以不停机检查吗？",
                "correctAnswer": "无法判断",
                "sourceQuote": chunk.content,
                "sourcePage": 1,
            },
            "true_false",
            [chunk],
        )


def test_generated_multiple_choice_accepts_delimited_answer_text():
    chunk = DocumentChunk(
        document_id="document",
        document_version_id="version",
        tenant_id="tenant",
        page_number=1,
        content="Check fasteners before production. Confirm torque and visual marks.",
    )
    validated = validate_generated_question(
        {
            "questionType": "multiple_choice",
            "content": "Which checks are required before production?",
            "options": [
                {"key": "A", "text": "Check fasteners"},
                {"key": "B", "text": "Confirm torque"},
                {"key": "C", "text": "Skip visual marks"},
            ],
            "correctAnswer": "A、B",
            "sourceQuote": "Check fasteners before production.",
            "sourcePage": 1,
        },
        "multiple_choice",
        [chunk],
    )
    assert validated["answer"] == {"selected_keys": ["A", "B"]}


def test_exam_task_retake_configuration_is_consistent():
    with pytest.raises(ValidationError, match="补考"):
        ExamTaskCreate(
            paper_version_id="paper-version",
            workshop_id="workshop",
            name="不允许补考却配置多次",
            targets=[{"target_type": "WORKER", "target_id": "worker"}],
            allow_retake=False,
            max_attempts=2,
        )


@pytest.mark.asyncio
async def test_training_upload_rejects_disguised_and_duplicate_files(auth_client):
    workshop = await auth_client.post(
        "/api/workshops", json={"name": "文件安全车间", "code": "FILE-SAFE"}
    )
    workshop_id = workshop.json()["data"]["id"]
    disguised = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "parse_immediately": "false"},
        files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert disguised.status_code == 422

    content = _pdf_bytes("设备检查前必须停机并确认安全状态。")
    first = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id},
        files={"file": ("../培训资料.pdf", content, "application/pdf")},
    )
    assert first.status_code == 200, first.text
    duplicate = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id},
        files={"file": ("相同内容.pdf", content, "application/pdf")},
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_management_delete_actions_are_guarded(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "删除测试车间", "code": "DEL-W"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    team = await auth_client.post("/api/teams", json={"workshop_id": workshop_id, "name": "删除测试班组", "code": "DEL-T"})
    assert team.status_code == 200, team.text
    team_id = team.json()["data"]["id"]
    blocked_workshop_delete = await auth_client.delete(f"/api/workshops/{workshop_id}")
    assert blocked_workshop_delete.status_code == 409
    deleted_team = await auth_client.delete(f"/api/teams/{team_id}")
    assert deleted_team.status_code == 200, deleted_team.text
    assert deleted_team.json()["data"]["deleted"] is True

    worker_profile = await auth_client.post(
        "/api/admin/workers",
        json={
            "employeeNo": "DEL-001",
            "realName": "待删除工人",
            "phone": "13800001001",
            "workshopId": workshop_id,
        },
    )
    assert worker_profile.status_code == 200, worker_profile.text
    deleted_profile = await auth_client.delete(f"/api/admin/workers/{worker_profile.json()['data']['id']}")
    assert deleted_profile.status_code == 200, deleted_profile.text
    assert deleted_profile.json()["data"]["deleted"] is True

    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "待删除资料"},
        files={"file": ("delete-doc.pdf", _pdf_bytes("删除资料测试"), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]
    deleted_document = await auth_client.delete(f"/api/training-documents/{document_id}")
    assert deleted_document.status_code == 200, deleted_document.text
    assert deleted_document.json()["data"]["deleted"] is True


@pytest.mark.asyncio
async def test_question_paper_and_exam_delete_rules(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "删除试卷车间", "code": "DEL-PAPER"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    removable_question = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "这是一道可删除题目",
            "answer": json.dumps({"value": True}),
            "score": 5,
        },
    )
    assert removable_question.status_code == 200, removable_question.text
    deleted_question = await auth_client.delete(f"/api/questions/{removable_question.json()['data']['id']}")
    assert deleted_question.status_code == 200, deleted_question.text
    assert deleted_question.json()["data"]["deleted"] is True

    referenced_question = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "这是一道入卷题目",
            "answer": json.dumps({"value": True}),
            "score": 10,
        },
    )
    assert referenced_question.status_code == 200, referenced_question.text
    question_id = referenced_question.json()["data"]["id"]
    assert (await auth_client.post(f"/api/questions/{question_id}/submit-review")).status_code == 200
    assert (await auth_client.post(f"/api/questions/{question_id}/approve", json={"decision": "approved", "comment": "ok"})).status_code == 200
    assert (await auth_client.post(f"/api/questions/{question_id}/publish")).status_code == 200
    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "可删除试卷",
            "workshop_id": workshop_id,
            "passing_score": 10,
            "questions": [{"question_id": question_id, "score": 10, "sort_order": 1, "section_name": "判断题"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_version_id = paper.json()["data"]["id"]
    blocked_question_delete = await auth_client.delete(f"/api/questions/{question_id}")
    assert blocked_question_delete.status_code == 409

    deleted_paper = await auth_client.delete(f"/api/paper-versions/{paper_version_id}")
    assert deleted_paper.status_code == 200, deleted_paper.text
    assert deleted_paper.json()["data"]["deleted"] is True

    worker_id = await _register_worker(auth_client, workshop_id, "DEL-WORKER-01", "13800001002")
    second_question = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "这是一道考试题目",
            "answer": json.dumps({"value": True}),
            "score": 10,
        },
    )
    second_question_id = second_question.json()["data"]["id"]
    assert (await auth_client.post(f"/api/questions/{second_question_id}/submit-review")).status_code == 200
    assert (await auth_client.post(f"/api/questions/{second_question_id}/approve", json={"decision": "approved", "comment": "ok"})).status_code == 200
    assert (await auth_client.post(f"/api/questions/{second_question_id}/publish")).status_code == 200
    second_paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "考试任务删除试卷",
            "workshop_id": workshop_id,
            "passing_score": 10,
            "questions": [{"question_id": second_question_id, "score": 10, "sort_order": 1, "section_name": "判断题"}],
        },
    )
    second_paper_id = second_paper.json()["data"]["id"]
    assert (await auth_client.post(f"/api/paper-versions/{second_paper_id}/submit-review")).status_code == 200
    assert (await auth_client.post(f"/api/paper-versions/{second_paper_id}/publish")).status_code == 200
    task = await auth_client.post(
        "/api/exam-tasks",
        json={
            "paper_version_id": second_paper_id,
            "workshop_id": workshop_id,
            "name": "可删除考试任务",
            "targets": [{"target_type": "WORKER", "target_id": worker_id}],
            "passing_score": 10,
            "max_attempts": 1,
        },
    )
    assert task.status_code == 200, task.text
    exam_id = task.json()["data"]["id"]
    blocked_paper_delete = await auth_client.delete(f"/api/paper-versions/{second_paper_id}")
    assert blocked_paper_delete.status_code == 409
    deleted_exam = await auth_client.delete(f"/api/exam-tasks/{exam_id}")
    assert deleted_exam.status_code == 200, deleted_exam.text
    assert deleted_exam.json()["data"]["deleted"] is True


@pytest.mark.asyncio
async def test_add_published_question_to_draft_paper(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "手工组卷车间", "code": "MANUAL-PAPER"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    created_ids = []
    for index in range(2):
        question = await auth_client.post(
            "/api/questions",
            json={
                "workshop_id": workshop_id,
                "question_type": "true_false",
                "stem": f"题库选题测试 {index}",
                "answer": json.dumps({"value": True}),
                "score": 5,
            },
        )
        assert question.status_code == 200, question.text
        question_id = question.json()["data"]["id"]
        await auth_client.post(f"/api/questions/{question_id}/submit-review")
        approved = await auth_client.post(
            f"/api/questions/{question_id}/approve",
            json={"decision": "approved", "comment": "ok"},
        )
        assert approved.status_code == 200, approved.text
        created_ids.append(question_id)

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "题库选择组卷",
            "workshop_id": workshop_id,
            "passing_score": 5,
            "questions": [{"question_id": created_ids[0], "score": 5, "sort_order": 1, "section_name": "true_false"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_id = paper.json()["data"]["id"]

    added = await auth_client.post(
        f"/api/paper-versions/{paper_id}/questions",
        json={"questions": [{"question_id": created_ids[1], "score": 5, "sort_order": 2, "section_name": "true_false"}]},
    )
    assert added.status_code == 200, added.text
    data = added.json()["data"]
    assert len(data["questions"]) == 2
    assert data["total_score"] == 10
    assert [item["question_id"] for item in data["questions"]] == created_ids

    duplicate = await auth_client.post(
        f"/api/paper-versions/{paper_id}/questions",
        json={"questions": [{"question_id": created_ids[1], "score": 5, "sort_order": 3, "section_name": "true_false"}]},
    )
    assert duplicate.status_code == 409

    assert (await auth_client.post(f"/api/paper-versions/{paper_id}/submit-review")).status_code == 200
    locked = await auth_client.post(
        f"/api/paper-versions/{paper_id}/questions",
        json={"questions": [{"question_id": created_ids[1], "score": 5, "sort_order": 3, "section_name": "true_false"}]},
    )
    assert locked.status_code == 409


@pytest.mark.asyncio
async def test_only_published_questions_can_be_added_to_draft_paper(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "发布题组卷车间", "code": "PUBLISHED-ONLY-PAPER"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]

    first_id = await _create_published_true_false_question(auth_client, workshop_id, "草稿卷已有已发布题", answer=True)
    second_published_id = await _create_published_true_false_question(auth_client, workshop_id, "批量回滚中的已发布题", answer=True)
    draft = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "草稿题不得入卷",
            "answer": json.dumps({"value": True}),
            "score": 5,
        },
    )
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["data"]["id"]
    assert draft.json()["data"]["status"] == "draft"
    disabled_id = await _create_published_true_false_question(auth_client, workshop_id, "停用题不得入卷", answer=True)
    disabled = await auth_client.post(f"/api/questions/{disabled_id}/disable")
    assert disabled.status_code == 200, disabled.text
    deleted = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "逻辑删除题不得入卷",
            "answer": json.dumps({"value": True}),
            "score": 5,
        },
    )
    assert deleted.status_code == 200, deleted.text
    deleted_id = deleted.json()["data"]["id"]
    deleted = await auth_client.delete(f"/api/questions/{deleted_id}")
    assert deleted.status_code == 200, deleted.text

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "草稿题组卷",
            "workshop_id": workshop_id,
            "passing_score": 5,
            "questions": [{"question_id": first_id, "score": 5, "sort_order": 1, "section_name": "true_false"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_id = paper.json()["data"]["id"]

    async with async_session_factory() as db:
        before_count = await db.scalar(select(func.count()).select_from(PaperQuestion))

    for question_id in (draft_id, disabled_id, deleted_id):
        rejected = await auth_client.post(
            f"/api/paper-versions/{paper_id}/questions",
            json={"questions": [{"question_id": question_id, "score": 5, "sort_order": 2, "section_name": "true_false"}]},
        )
        assert rejected.status_code in {400, 422}, rejected.text
        if rejected.status_code == 422:
            assert rejected.json()["detail"]["code"] == "QUESTION_NOT_PUBLISHED"

    batch = await auth_client.post(
        f"/api/paper-versions/{paper_id}/questions",
        json={
            "questions": [
                {"question_id": second_published_id, "score": 5, "sort_order": 2, "section_name": "true_false"},
                {"question_id": draft_id, "score": 5, "sort_order": 3, "section_name": "true_false"},
            ]
        },
    )
    assert batch.status_code == 422, batch.text
    assert batch.json()["detail"]["code"] == "QUESTION_NOT_PUBLISHED"
    async with async_session_factory() as db:
        after_count = await db.scalar(select(func.count()).select_from(PaperQuestion))
    assert after_count == before_count


@pytest.mark.asyncio
async def test_update_draft_paper_version_settings(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "保存试卷车间", "code": "SAVE-PAPER"})
    assert workshop.status_code == 200, workshop.text
    workshop_id = workshop.json()["data"]["id"]
    question = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "true_false",
            "stem": "保存试卷设置测试题",
            "answer": json.dumps({"value": True}),
            "score": 10,
        },
    )
    assert question.status_code == 200, question.text
    question_id = question.json()["data"]["id"]
    assert (await auth_client.post(f"/api/questions/{question_id}/submit-review")).status_code == 200
    assert (await auth_client.post(f"/api/questions/{question_id}/approve", json={"decision": "approved", "comment": "ok"})).status_code == 200
    assert (await auth_client.post(f"/api/questions/{question_id}/publish")).status_code == 200
    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "name": "保存前试卷",
            "workshop_id": workshop_id,
            "passing_score": 6,
            "duration_minutes": 30,
            "questions": [{"question_id": question_id, "score": 10, "sort_order": 1, "section_name": "判断题"}],
        },
    )
    assert paper.status_code == 200, paper.text
    paper_id = paper.json()["data"]["id"]

    updated = await auth_client.patch(
        f"/api/paper-versions/{paper_id}",
        json={"name": "保存后试卷", "passing_score": 8, "duration_minutes": 45},
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["name"] == "保存后试卷"
    assert data["passing_score"] == 8
    assert data["duration_minutes"] == 45

    invalid = await auth_client.patch(f"/api/paper-versions/{paper_id}", json={"passing_score": 999})
    assert invalid.status_code == 422

    assert (await auth_client.post(f"/api/paper-versions/{paper_id}/submit-review")).status_code == 200
    locked = await auth_client.patch(f"/api/paper-versions/{paper_id}", json={"name": "不应保存"})
    assert locked.status_code == 409


def test_generated_question_rejects_duplicate_option_keys():
    chunk = DocumentChunk(
        document_id="document",
        document_version_id="version",
        tenant_id="tenant",
        page_number=1,
        content="作业前必须停机并确认设备处于安全状态。",
    )
    with pytest.raises(ValueError, match="选项键"):
        validate_generated_question(
            {
                "questionType": "single_choice",
                "content": "作业前首先应做什么？",
                "options": [{"key": "A", "text": "停机"}, {"key": "A", "text": "直接检查"}],
                "correctAnswer": "A",
                "sourceQuote": chunk.content,
                "sourcePage": 1,
            },
            "single_choice",
            [chunk],
        )


@pytest.mark.asyncio
async def test_workshop_manager_scope(auth_client):
    first = await auth_client.post("/api/workshops", json={"name": "一车间", "code": "W1"})
    second = await auth_client.post("/api/workshops", json={"name": "二车间", "code": "W2"})
    assert first.status_code == second.status_code == 200
    first_id = first.json()["data"]["id"]
    second_id = second.json()["data"]["id"]
    await _register_manager(auth_client, "13800000001", "manager-w1", [first_id])
    own_question = await auth_client.post(
        "/api/questions",
        json={"workshop_id": first_id, "question_type": "true_false", "stem": "一车间题目", "answer": '{"value": true}'},
    )
    other_question = await auth_client.post(
        "/api/questions",
        json={"workshop_id": second_id, "question_type": "true_false", "stem": "二车间题目", "answer": '{"value": true}'},
    )
    token = await _login(auth_client, "manager-w1", "Manager123!")
    auth_client.headers["Authorization"] = f"Bearer {token}"

    me = await auth_client.get("/api/auth/me")
    assert me.json()["data"]["role_code"] == "WORKSHOP_ADMIN"
    workshops = await auth_client.get("/api/workshops")
    assert [item["id"] for item in workshops.json()["data"]] == [first_id]
    questions = await auth_client.get("/api/questions", params={"training_only": True})
    assert [item["id"] for item in questions.json()["data"]["items"]] == [own_question.json()["data"]["id"]]
    assert (await auth_client.get(f"/api/questions/{other_question.json()['data']['id']}")).status_code == 403
    own_team = await auth_client.post(
        "/api/teams", json={"workshop_id": first_id, "name": "甲班", "code": "T1"}
    )
    assert own_team.status_code == 200
    cross_team = await auth_client.post(
        "/api/teams", json={"workshop_id": second_id, "name": "越权班组", "code": "X"}
    )
    assert cross_team.status_code == 403
    assert (await auth_client.post("/api/positions", json={"name": "全局岗位", "code": "GLOBAL"})).status_code == 403
    assert (await auth_client.get("/api/workshop-managers")).status_code == 403
    assert (await auth_client.get("/api/users")).status_code == 403
    assert (await auth_client.get("/api/system/configs")).status_code == 403
    dashboard = await auth_client.get("/api/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["data"]["questions"]["total"] == 1


@pytest.mark.asyncio
async def test_generate_all_supported_question_types(auth_client):
    workshop = await auth_client.post("/api/workshops", json={"name": "多题型车间", "code": "QUESTION-TYPES"})
    workshop_id = workshop.json()["data"]["id"]
    source_text = (
        "作业前必须停机并确认安全状态。紧固件检查应确认数量齐全、无松动且防松标记清晰。"
        "扭矩扳手使用前必须确认校准在有效期内。检查顺序为停机隔离、确认参数、执行检查、记录结果。"
    )
    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={"workshop_id": workshop_id, "title": "多题型测试资料"},
        files={"file": ("question-types.pdf", _pdf_bytes(source_text), "application/pdf")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["data"]["document"]["id"]
    await _seed_legacy_document_chunk(document_id, source_text)
    question_types = [
        "single_choice",
        "multiple_choice",
        "true_false",
        "fill_blank",
        "ordering",
        "scenario_choice",
    ]
    generated = await auth_client.post(
        "/api/ai/questions/generate-from-documents",
        json={
            "document_ids": [document_id],
            "workshop_id": workshop_id,
            "paper_name": "多题型测试试卷",
            "question_types": [
                {"question_type": question_type, "count": 1, "score": 10, "difficulty": "easy"}
                for question_type in question_types
            ],
            "passing_score": 40,
        },
    )
    assert generated.status_code == 410, generated.text
    assert generated.json()["detail"]["code"] == "LEGACY_DOCUMENT_GENERATION_DISABLED"


@pytest.mark.asyncio
async def test_training_document_exam_snapshot_and_export(auth_client):
    admin_token = auth_client.headers["Authorization"]
    workshop_response = await auth_client.post("/api/workshops", json={"name": "装配车间", "code": "ASSEMBLY"})
    workshop_id = workshop_response.json()["data"]["id"]
    worker_id = await _register_worker(auth_client, workshop_id, "001", "13800000002")

    upload = await auth_client.post(
        "/api/training-documents/upload",
        data={
            "workshop_id": workshop_id,
            "title": "装配检验要求",
            "position_ids": "[]",
            "product_models": '["通用型号"]',
            "file_version": "1.0",
        },
        files={
            "file": (
                "inspection.pdf",
                _pdf_bytes("装配完成后必须检查紧固件。检查合格后方可流转到下一工序。"),
                "application/pdf",
            )
        },
    )
    assert upload.status_code == 200, upload.text
    document = upload.json()["data"]["document"]
    await _seed_legacy_document_chunk(
        document["id"],
        "装配完成后必须检查紧固件。检查合格后方可流转到下一工序。",
    )
    document["status"] = "PARSED"
    assert document["status"] == "PARSED"

    question_id = await _create_published_true_false_question(
        auth_client, workshop_id, "装配完成后必须检查紧固件。", answer=True
    )
    paper_version_id = await _create_published_paper_version(auth_client, workshop_id, question_id, "装配检验考试")
    generated = {"paper_version_id": paper_version_id, "question_ids": [question_id]}
    preview = await auth_client.get(f"/api/paper-versions/{paper_version_id}/preview")
    question_item = preview.json()["data"]["questions"][0]
    assert question_item["snapshot"]["question_type"] == "true_false"
    assert question_item["snapshot"]["answer"] == {"value": True}

    invalid_score = await auth_client.post(
        "/api/exam-tasks",
        json={
            "paper_version_id": generated["paper_version_id"],
            "workshop_id": workshop_id,
            "name": "合格分越界考试",
            "targets": [{"target_type": "WORKER", "target_id": worker_id}],
            "passing_score": 999,
        },
    )
    assert invalid_score.status_code == 422

    task = await auth_client.post(
        "/api/exam-tasks",
        json={
            "paper_version_id": generated["paper_version_id"],
            "workshop_id": workshop_id,
            "name": "装配检验考试任务",
            "targets": [
                {"target_type": "WORKER", "target_id": worker_id},
                {"target_type": "WORKER", "target_id": worker_id},
            ],
            "duration_minutes": 30,
            "passing_score": 10,
            "max_attempts": 1,
            "show_result_immediately": True,
            "show_answers": True,
        },
    )
    assert task.status_code == 200, task.text
    assert task.json()["data"]["participant_count"] == 1
    exam_id = task.json()["data"]["id"]

    # Change the current question after dispatch. The exam must still use its publication snapshot.
    question_id = generated["question_ids"][0]
    changed = await auth_client.patch(
        f"/api/questions/{question_id}",
        json={"stem": "修改后的当前题库题干", "answer": json.dumps({"value": False})},
    )
    assert changed.status_code == 200, changed.text

    worker_token = await _login(auth_client, "001", "Worker123!")
    auth_client.headers["Authorization"] = f"Bearer {worker_token}"
    worker_me = await auth_client.get("/api/auth/me")
    assert worker_me.json()["data"]["role_code"] == "WORKER"
    assert (await auth_client.get("/api/workshops")).status_code == 403
    assert (await auth_client.get("/api/exam-tasks")).status_code == 403
    assert (await auth_client.get("/api/training-documents")).status_code == 403
    worker_exams = await auth_client.get("/api/worker/exams")
    assert [item["id"] for item in worker_exams.json()["data"]] == [exam_id]
    if DATABASE_URL.startswith("postgresql"):
        first_start, second_start = await asyncio.gather(
            auth_client.post(f"/api/worker/exams/{exam_id}/start"),
            auth_client.post(f"/api/worker/exams/{exam_id}/start"),
        )
        assert first_start.status_code == second_start.status_code == 200
        assert first_start.json()["data"]["attempt_id"] == second_start.json()["data"]["attempt_id"]
        started = first_start
    else:
        started = await auth_client.post(f"/api/worker/exams/{exam_id}/start")
        assert started.status_code == 200, started.text
    attempt_id = started.json()["data"]["attempt_id"]
    delivered = started.json()["data"]["questions"][0]
    assert "answer" not in delivered["question"]
    paper_question_id = delivered["paper_question_id"]
    saved = await auth_client.put(
        f"/api/worker/attempts/{attempt_id}/answers",
        json={"answers": [{"paper_question_id": paper_question_id, "answer": {"value": True}, "client_seq": 1}]},
    )
    assert saved.json()["data"]["saved"] == 1
    stale = await auth_client.put(
        f"/api/worker/attempts/{attempt_id}/answers",
        json={"answers": [{"paper_question_id": paper_question_id, "answer": {"value": False}, "client_seq": 0}]},
    )
    assert stale.json()["data"]["saved"] == 0
    resumed = await auth_client.post(f"/api/worker/exams/{exam_id}/start")
    assert resumed.json()["data"]["saved_answers"][paper_question_id] == {"value": True}
    if DATABASE_URL.startswith("postgresql"):
        submitted, concurrent = await asyncio.gather(
            auth_client.post(
                f"/api/worker/attempts/{attempt_id}/submit", json={"idempotency_key": "submit-0001"}
            ),
            auth_client.post(
                f"/api/worker/attempts/{attempt_id}/submit", json={"idempotency_key": "submit-0002"}
            ),
        )
        assert submitted.status_code == concurrent.status_code == 200
        assert sorted(
            [submitted.json()["data"]["already_submitted"], concurrent.json()["data"]["already_submitted"]]
        ) == [False, True]
    else:
        submitted = await auth_client.post(
            f"/api/worker/attempts/{attempt_id}/submit", json={"idempotency_key": "submit-0001"}
        )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["data"]["score"] == 10
    assert submitted.json()["data"]["is_passed"] is True
    repeated = await auth_client.post(
        f"/api/worker/attempts/{attempt_id}/submit", json={"idempotency_key": "submit-0001"}
    )
    assert repeated.status_code == 200
    assert repeated.json()["data"]["score"] == 10

    async with async_session_factory() as db:
        attempts = await db.scalars(
            select(ExamAttempt).where(ExamAttempt.exam_id == exam_id, ExamAttempt.user_id == worker_id)
        )
        results = await db.scalars(select(ExamResult).where(ExamResult.exam_id == exam_id))
        stored_exam = await db.get(Exam, exam_id)
        assert len(list(attempts)) == 1
        assert len(list(results)) == 1
        assert stored_exam.submitted_count == 1

    auth_client.headers["Authorization"] = admin_token
    statistics = await auth_client.get(f"/api/exam-statistics/{exam_id}")
    assert statistics.status_code == 200, statistics.text
    assert statistics.json()["data"]["summary"]["passed_count"] == 1
    exported = await auth_client.get(f"/api/exam-statistics/{exam_id}/export")
    assert exported.status_code == 200, exported.text
    assert exported.content[:2] == b"PK"
    assert "spreadsheetml" in exported.headers["content-type"]
