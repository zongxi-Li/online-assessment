import json
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgePoint, DocumentPage, DocumentRegion, SourceDocument
from app.models.question import GeneratedQuestionCandidate, Question
from app.services.candidate_generation_service import (
    CandidateValidationContext,
    QuestionCandidateModelGenerator,
    QuestionCandidateRepairService,
    QuestionHardValidationService,
    QuestionSemanticReviewService,
    make_distractor,
    option_content_from_point,
)


async def _create_task(auth_client) -> dict:
    suffix = uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"Phase3 {suffix}", "code": f"P3-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return task.json()["data"]


async def _add_source_point(
    task_id: str,
    *,
    status: str = "CONFIRMED",
    category: str = "Front lining",
    obj: str = "Zipper",
    action: str = "switch",
    standard: str = "5 times",
) -> str:
    async with async_session_factory() as session:
        task = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task_id)
        document_id = str(uuid4())
        page_id = str(uuid4())
        region_id = str(uuid4())
        session.add(
            SourceDocument(
                id=document_id,
                tenant_id=task.tenant_id,
                generation_task_id=task.id,
                original_filename=f"{document_id}.pdf",
                storage_key=f"question-generation/{task.tenant_id}/{task.id}/{document_id}.pdf",
                mime_type="application/pdf",
                file_size=100,
                checksum=uuid4().hex,
                document_type="PDF",
                status="PARSED",
                page_count=1,
            )
        )
        session.add(
            DocumentPage(
                id=page_id,
                tenant_id=task.tenant_id,
                document_id=document_id,
                page_number=1,
                raw_text=f"{obj} {action} {standard}",
                normalized_text=f"{obj} {action} {standard}",
                parse_status="PARSED",
                parse_channel="DIRECT",
            )
        )
        session.add(
            DocumentRegion(
                id=region_id,
                tenant_id=task.tenant_id,
                document_id=document_id,
                page_id=page_id,
                region_type="TEXT",
                extracted_text=f"{obj} {action} {standard}",
            )
        )
        point = DocumentKnowledgePoint(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            document_id=document_id,
            page_id=page_id,
            region_id=region_id,
            category=category,
            inspection_object=obj,
            inspection_action=action,
            standard=standard,
            knowledge_text=f"{category} {obj} {action} {standard}",
            source_text=f"{obj} {action} {standard}",
            source_locator=json.dumps({"pageNumber": 1, "regionId": region_id}),
            status=status,
            confidence=0.95,
        )
        session.add(point)
        await session.commit()
        return point.id


def _correct_options(candidate: dict) -> list[dict]:
    return [option for option in candidate["options"] if option["correct"]]


def _correct_contents(candidate: dict) -> set[str]:
    return {option["content"] for option in _correct_options(candidate)}


def _correct_keys(candidate: dict) -> set[str]:
    return {option["key"] for option in _correct_options(candidate)}


def _issue_codes(result: dict) -> set[str]:
    return {issue["code"] for issue in result["issues"]}


@pytest.mark.asyncio
async def test_phase3_real_model_alias_payload_is_normalized(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], standard="5 times")
    async with async_session_factory() as session:
        point = await session.get(DocumentKnowledgePoint, point_id)
        raw = json.dumps(
            {
                "questionType": "single_choice",
                "stem": "拉链来回开关要求是什么？",
                "options": [
                    {"label": "A", "text": "5 times"},
                    {"label": "B", "text": "2 times"},
                ],
                "answer": "A",
                "evidence": [{"knowledgePointId": point_id, "quote": point.source_text}],
            },
            ensure_ascii=False,
        )
        payload = QuestionCandidateModelGenerator()._parse_payload(raw, [point])

    normalized = payload.normalized()
    assert normalized["correctAnswers"] == ["A"]
    assert normalized["knowledgePointIds"] == [point_id]
    assert normalized["options"][0] == {
        "key": "A",
        "content": "5 times",
        "correct": True,
        "knowledgePointId": point_id,
    }
    assert normalized["sourceEvidence"][0]["documentId"]


@pytest.mark.asyncio
async def test_phase3_hard_validation_rejects_raw_standard_clause_options(auth_client):
    task_data = await _create_task(auth_client)
    point_id = await _add_source_point(
        task_data["id"],
        category="外观检验",
        obj="A28D3外观",
        action="目视外观",
        standard="无脏污",
    )
    async with async_session_factory() as session:
        task_model = __import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask
        task = await session.get(task_model, task_data["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task, [point])
        base = {
            "question_type": "single_choice",
            "stem": "A28D3产品的外观部位，目视外观应满足什么要求？",
            "correct_answers": ["A"],
            "knowledge_point_ids": [point_id],
            "source_evidence": [
                {
                    "knowledgePointId": point_id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        long_candidate = {
            **base,
            "options": [
                {"key": "A", "content": "目视外观无脏污里布无暗纹手顶内袋边位不爆边目视内观无脏污无线头", "correct": True, "knowledgePointId": point_id},
                {"key": "B", "content": "相邻缝位外观平整", "correct": False},
            ],
        }
        numbered_candidate = {
            **base,
            "options": [
                {"key": "A", "content": "1.外观无脏污", "correct": True, "knowledgePointId": point_id},
                {"key": "B", "content": "相邻缝位外观平整", "correct": False},
            ],
        }
        comma_candidate = {
            **base,
            "options": [
                {"key": "A", "content": "外观无脏污，里布无暗纹，无线头，不跳针", "correct": True, "knowledgePointId": point_id},
                {"key": "B", "content": "相邻缝位外观平整", "correct": False},
            ],
        }
        ocr_candidate = {
            **base,
            "options": [
                {"key": "A", "content": "目视外观无 脏污", "correct": True, "knowledgePointId": point_id},
                {"key": "B", "content": "相邻缝位外观平整", "correct": False},
            ],
        }
        valid_candidate = {
            **base,
            "options": [
                {"key": "A", "content": "外观无脏污", "correct": True, "knowledgePointId": point_id},
                {"key": "B", "content": "相邻缝位平整", "correct": False},
                {"key": "C", "content": "线迹均匀", "correct": False},
                {"key": "D", "content": "表面平整", "correct": False},
            ],
        }

        assert "REJECTED_OPTION_TOO_LONG" in _issue_codes(QuestionHardValidationService().validate(long_candidate, context))
        assert "REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE" in _issue_codes(QuestionHardValidationService().validate(numbered_candidate, context))
        assert "REJECTED_OPTION_TOO_MANY_CLAUSES" in _issue_codes(QuestionHardValidationService().validate(comma_candidate, context))
        assert "REJECTED_OPTION_OCR_NOISE" in _issue_codes(QuestionHardValidationService().validate(ocr_candidate, context))
        assert QuestionHardValidationService().validate(valid_candidate, context)["passed"] is True


def test_phase3_real_model_semantic_review_alias_payload_is_normalized():
    raw = """```json
    {
      "status": "passed",
      "findings": [
        {
          "type": "SOURCE_OK",
          "target": "options.A",
          "description": "correct option is grounded",
          "repairable": false
        }
      ]
    }
    ```"""

    result = QuestionSemanticReviewService()._parse_review_response(raw)

    assert result["passed"] is True
    assert result["issues"] == [
        {
            "code": "SOURCE_OK",
            "field": "options.A",
            "reason": "correct option is grounded",
            "repairable": False,
        }
    ]


@pytest.mark.asyncio
async def test_phase3_generates_four_option_candidate_from_confirmed_points_only(auth_client):
    task = await _create_task(auth_client)
    confirmed_id = await _add_source_point(task["id"], standard="5 times")
    await _add_source_point(task["id"], status="AUTO_EXTRACTED", standard="auto point")
    await _add_source_point(task["id"], status="DISABLED", standard="disabled point")
    before_questions = (await auth_client.get("/api/questions")).json()["data"]["total"]

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [], "optionCount": 4},
    )
    assert response.status_code == 200, response.text
    generated = response.json()["data"]["created"]
    assert len(generated) == 1
    candidate = generated[0]
    assert candidate["question_type"] == "single_choice"
    assert candidate["status"] == "PENDING_REVIEW"
    assert candidate["validation_status"] == "PASSED"
    assert candidate["knowledge_point_ids"] == [confirmed_id]
    assert len(candidate["options"]) == 4
    assert sum(1 for item in candidate["options"] if item["correct"]) == 1
    assert sum(1 for item in candidate["options"] if not item["correct"]) == 3
    assert candidate["source_evidence"][0]["knowledgePointId"] == confirmed_id
    assert candidate["validation_result"]["hardValidation"]["passed"] is True
    after_questions = (await auth_client.get("/api/questions")).json()["data"]["total"]
    assert after_questions == before_questions


@pytest.mark.asyncio
async def test_phase3_generated_single_choice_answers_are_not_all_a(auth_client):
    task = await _create_task(auth_client)
    for index in range(8):
        await _add_source_point(task["id"], obj=f"Part {index}", standard=f"{index + 3} times")

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    generated = response.json()["data"]["created"]
    single_choice = [candidate for candidate in generated if candidate["question_type"] == "single_choice"]
    assert len(single_choice) >= 4
    answer_keys = [candidate["correct_answers"][0] for candidate in single_choice]
    assert set(answer_keys) <= {"A", "B", "C", "D"}
    assert len(set(answer_keys)) > 1
    for candidate in single_choice:
        assert set(candidate["correct_answers"]) == _correct_keys(candidate)


@pytest.mark.asyncio
async def test_phase3_mock_stem_uses_product_and_part_not_page_prefix(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="外观检验",
        obj="A28D3外观",
        action="目视外观",
        standard="无脏污、无暗纹、无抽纱",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    stem = response.json()["data"]["created"][0]["stem"]
    assert stem == "A28D3产品的外观部位，目视外观应满足什么要求？"
    assert "第1页" not in stem


@pytest.mark.asyncio
async def test_phase3_mock_stem_strips_meaningless_list_marker(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="外观检验",
        obj="3.拉链",
        action="2、手拉拉链来回开关",
        standard="拉链顺畅无卡顿",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["stem"] == "该产品的拉链部位，手拉拉链来回开关应满足什么要求？"
    assert not candidate["stem"].startswith("3.")
    assert _correct_contents(candidate) == {"顺畅无卡顿"}


@pytest.mark.asyncio
async def test_phase3_mock_stem_strips_double_dot_list_marker(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="外观检验",
        obj="1..手拉拉链来回",
        action="开关",
        standard="顺畅",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["stem"] == "该产品的手拉拉链来回部位，开关应满足什么要求？"
    assert _correct_contents(candidate) == {"顺畅"}


@pytest.mark.asyncio
async def test_phase3_mock_stem_uses_dimension_location_for_numeric_labels(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="尺寸检验",
        obj="135mm±2mm 15mm±1mm",
        action="检验",
        standard="135mm",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["stem"] == "该产品的135mm尺寸测量位置，检验应满足什么要求？"
    assert _correct_contents(candidate) == {"135mm"}


@pytest.mark.asyncio
async def test_phase3_mock_stem_infers_part_from_source_for_requirement_fragments(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        obj="线，无松线，无断线",
        action=None,
        standard="无",
        category="目视刺绣线路均匀，无弯曲，无接线，无松线，无断线",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["stem"] == "该产品的刺绣线路部位，检验应满足什么要求？"
    assert candidate["question_type"] == "multiple_choice"
    assert _correct_contents(candidate) <= {"均匀", "无弯曲", "无接线", "无松线", "无断线"}
    assert all("，" not in content and len(content) <= 30 for content in _correct_contents(candidate))


@pytest.mark.asyncio
async def test_phase3_rejects_unconfirmed_or_cross_task_points(auth_client):
    task = await _create_task(auth_client)
    other_task = await _create_task(auth_client)
    disabled_id = await _add_source_point(task["id"], status="DISABLED")
    cross_id = await _add_source_point(other_task["id"], status="CONFIRMED")

    disabled = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [disabled_id], "optionCount": 4},
    )
    assert disabled.status_code == 422

    cross = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [cross_id], "optionCount": 4},
    )
    assert cross.status_code == 422


@pytest.mark.asyncio
async def test_phase3_generates_four_option_candidate_only_for_related_points(auth_client):
    task = await _create_task(auth_client)
    first_id = await _add_source_point(task["id"], standard="5 times")
    second_id = await _add_source_point(task["id"], standard="no wave")

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [first_id, second_id], "optionCount": 4},
    )
    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["question_type"] == "multiple_choice"
    assert len(candidate["options"]) == 4
    assert sum(1 for item in candidate["options"] if item["correct"]) == 2
    assert sum(1 for item in candidate["options"] if not item["correct"]) == 2
    assert set(candidate["correct_answers"]) == _correct_keys(candidate)


@pytest.mark.asyncio
async def test_phase3_splits_unrelated_points_into_single_choice_candidates(auth_client):
    task = await _create_task(auth_client)
    first_id = await _add_source_point(task["id"], category="Front", obj="Zipper", standard="5 times")
    second_id = await _add_source_point(task["id"], category="Back", obj="Logo", action="position", standard="correct")

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [first_id, second_id], "optionCount": 4},
    )
    assert response.status_code == 200, response.text
    candidates = response.json()["data"]["created"]
    assert len(candidates) == 2
    assert all(item["question_type"] == "single_choice" for item in candidates)


@pytest.mark.asyncio
async def test_phase3_manual_candidate_create_cannot_bypass_validation(auth_client):
    task = await _create_task(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates",
        json={
            "question_type": "single_choice",
            "stem": "manual bypass",
            "options": [{"key": "A", "content": "ok", "correct": True}],
            "correct_answers": ["A"],
            "status": "PENDING_REVIEW",
            "validation_status": "PASSED",
        },
    )
    assert response.status_code == 200, response.text
    candidate = response.json()["data"]
    assert candidate["status"] == "DRAFT"
    assert candidate["validation_status"] == "PENDING"
    detail = (await auth_client.get(f"/api/question-generation-tasks/{task['id']}")).json()["data"]
    assert detail["total_candidate_count"] == 1
    assert detail["passed_candidate_count"] == 0
    assert detail["failed_candidate_count"] == 0


@pytest.mark.asyncio
async def test_phase3_hard_validation_error_codes(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"])
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        invalid = {
            "question_type": "true_false",
            "stem": "答案是5 times",
            "options": [
                {"key": "A", "content": "5 times", "correct": True, "knowledgePointId": point.id},
                {"key": "A", "content": "5 times", "correct": True, "knowledgePointId": point.id},
                {"key": "C", "content": "6 times", "correct": False, "knowledgePointId": "fake"},
            ],
            "correct_answers": ["A", "A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [],
        }
        result = QuestionHardValidationService().validate(invalid, context)
        codes = {issue["code"] for issue in result["issues"]}
        assert {
            "QUESTION_TYPE_INVALID",
            "OPTION_COUNT_INVALID",
            "ANSWER_CONSISTENCY_INVALID",
            "OPTION_DUPLICATED",
            "KNOWLEDGE_POINT_BINDING_INVALID",
            "SOURCE_EVIDENCE_MISSING",
            "STEM_FORMAT_INVALID",
        }.issubset(codes)


@pytest.mark.asyncio
async def test_phase3_hard_validation_rejects_document_locator_stems(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"])
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "第1页无断线应满足什么要求？",
            "options": [
                {"key": "A", "content": "5 times", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "只目视外观，不执行该项操作检查", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert "STEM_FORMAT_INVALID" in {issue["code"] for issue in result["issues"]}


@pytest.mark.asyncio
async def test_phase3_hard_validation_rejects_list_marker_stems(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], obj="拉链", action="手拉拉链来回开关", standard="顺畅无卡顿")
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "3.拉链手拉拉链来回开关应满足什么要求？",
            "options": [
                {"key": "A", "content": "拉链 手拉拉链来回开关 顺畅无卡顿", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "仅记录该项目，不按资料要求执行", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert "STEM_FORMAT_INVALID" in {issue["code"] for issue in result["issues"]}


@pytest.mark.asyncio
async def test_phase3_hard_validation_rejects_multi_clause_correct_option_and_accepts_atomic_label(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="外观检验",
        obj="A28D3外观",
        action="目视外观",
        standard="无脏污、无暗纹、无抽纱",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        multi_clause_candidate = {
            "question_type": "single_choice",
            "stem": "A28D3产品的外观部位，目视外观应满足什么要求？",
            "options": [
                {"key": "A", "content": "无脏污、无暗纹、无抽纱", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "线迹均匀、无跳针", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }
        atomic_candidate = {
            **multi_clause_candidate,
            "options": [
                {"key": "A", "content": "无脏污", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "线迹均匀", "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "边位平整", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "表面平整", "correct": False, "knowledgePointId": None},
            ],
        }

        rejected = QuestionHardValidationService().validate(multi_clause_candidate, context)
        accepted = QuestionHardValidationService().validate(atomic_candidate, context)

    assert "REJECTED_OPTION_NOT_ATOMIC" in _issue_codes(rejected)
    assert accepted["passed"] is True


@pytest.mark.asyncio
async def test_phase3_semantic_review_accepts_grounded_option_with_spacing_difference(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        obj="拉链来回",
        action="开关",
        standard="顺畅",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        point.source_text = "拉链来回开关5次很顺畅，拉头方向不错误。"
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "该产品的拉链来回部位，开关应满足什么要求？",
            "options": [
                {"key": "A", "content": "拉链来回 开关 顺畅", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "不符合拉链来回 开关 顺畅", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        review = await QuestionSemanticReviewService().review(candidate, context)

    assert "CORRECT_OPTION_UNGROUNDED" not in {issue["code"] for issue in review["issues"]}


@pytest.mark.asyncio
async def test_phase3_hard_validation_rejects_boolean_options_for_choice_candidate(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="检视作业",
        obj="A28检视人员视力",
        action="检视作业前",
        standard="检视人员视力应达到资料规定要求",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品检视作业前，检视人员视力应达到什么要求？",
            "options": [
                {"key": "A", "content": "正确", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "错误", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert "OPTION_CONTENT_INVALID" in {issue["code"] for issue in result["issues"]}


@pytest.mark.asyncio
async def test_phase3_semantic_review_and_repair_are_structured(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], standard="cold white fluorescent lamp")
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "When inspecting production line finished products, what should workers choose to ensure quality?",
            "options": [
                {"key": "A", "content": "cold white fluorescent lamp", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "candle", "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "neutral inspection lamp", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "standard light booth", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }
        review = await QuestionSemanticReviewService().review(candidate, context)
        codes = {issue["code"] for issue in review["issues"]}
        assert "DISTRACTOR_TOO_CHILDISH" in codes
        assert "STEM_NOT_CONCISE" in codes
        repaired = QuestionCandidateRepairService().repair(
            candidate,
            [issue for issue in review["issues"] if issue["code"] == "DISTRACTOR_TOO_CHILDISH"],
            context,
        )
        assert repaired["stem"] == candidate["stem"]
        assert repaired["options"][0]["content"] == "cold white fluorescent lamp"
        assert repaired["options"][1]["content"] != "candle"


@pytest.mark.asyncio
async def test_phase3_repair_endpoint_limits_attempts_and_updates_counts(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], standard="5 times")
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )
    candidate = generated.json()["data"]["created"][0]
    async with async_session_factory() as session:
        stored = await session.get(GeneratedQuestionCandidate, candidate["id"])
        stored.status = "FAILED"
        stored.validation_status = "FAILED"
        stored.generation_attempts = 3
        stored.validation_result = json.dumps(
            {
                "hardValidation": {"passed": False, "issues": [{"code": "DISTRACTOR_TOO_SIMILAR", "field": "options.B", "reason": "too similar", "repairable": True}]},
                "semanticValidation": {"passed": False, "issues": []},
                "repairHistory": [{"attempt": 1}, {"attempt": 2}],
            }
        )
        await session.commit()
    repair = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/repair")
    assert repair.status_code == 409

    detail = (await auth_client.get(f"/api/question-generation-tasks/{task['id']}")).json()["data"]
    assert detail["total_candidate_count"] == 1
    assert detail["passed_candidate_count"] in {0, 1}
    async with async_session_factory() as session:
        formal_count = await session.scalar(select(__import__("sqlalchemy").func.count()).select_from(Question))
        assert formal_count == 0


@pytest.mark.asyncio
async def test_phase3_repair_history_contains_candidate_snapshots(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], standard="5 times")
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )
    candidate = generated.json()["data"]["created"][0]
    wrong_key = next(option["key"] for option in candidate["options"] if not option["correct"])
    async with async_session_factory() as session:
        stored = await session.get(GeneratedQuestionCandidate, candidate["id"])
        stored.status = "FAILED"
        stored.validation_status = "FAILED"
        stored.generation_attempts = 1
        stored.validation_result = json.dumps(
            {
                "hardValidation": {"passed": True, "issues": []},
                "semanticValidation": {
                    "passed": False,
                    "issues": [
                        {
                            "code": "DISTRACTOR_TOO_CHILDISH",
                            "field": f"options.{wrong_key}",
                            "reason": "too childish",
                            "repairable": True,
                        }
                    ],
                },
                "repairHistory": [],
            }
        )
        await session.commit()

    repair = await auth_client.post(f"/api/question-generation-tasks/{task['id']}/candidates/{candidate['id']}/repair")
    assert repair.status_code == 200, repair.text
    repaired = repair.json()["data"]
    history = repaired["validation_result"]["repairHistory"]
    assert len(history) == 1
    assert history[0]["changes"][0]["field"] == f"options.{wrong_key}"
    assert history[0]["beforeCandidate"]["stem"] == candidate["stem"]
    assert history[0]["afterCandidate"]["stem"] == repaired["stem"]
    before_wrong = next(option for option in history[0]["beforeCandidate"]["options"] if option["key"] == wrong_key)
    after_wrong = next(option for option in history[0]["afterCandidate"]["options"] if option["key"] == wrong_key)
    assert before_wrong["content"] != after_wrong["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("correct", "wrong", "expected_code"),
    [
        ("无松线，无断线", "允许松线和断线", "DISTRACTOR_DIRECT_OPPOSITE"),
        ("无脏污，无线头", "允许脏污", "DISTRACTOR_DIRECT_OPPOSITE"),
        ("不爆边", "允许爆边", "DISTRACTOR_DIRECT_OPPOSITE"),
    ],
)
async def test_phase3_semantic_review_rejects_direct_opposite_childish_distractors(auth_client, correct, wrong, expected_code):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="线迹完整性",
        obj="A28产品暗线接驳部位",
        action="完整性检查",
        standard=correct,
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品的暗线接驳部位，线迹完整性应满足什么要求？",
            "options": [
                {"key": "A", "content": correct, "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": wrong, "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "无污渍，无色差", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "边位位置正确", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        review = await QuestionSemanticReviewService().review(candidate, context)

    codes = {issue["code"] for issue in review["issues"]}
    assert expected_code in codes
    assert review["passed"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("option_text", "expected_code"),
    [
        ("A28产品剪口部位 散口复核 剪口无散口", "OPTION_CONTEXT_LEAKED"),
        ("A28产品剪口部位散口复核要求剪口无散口", "OPTION_NOT_ATOMIC"),
    ],
)
async def test_phase3_hard_validation_rejects_option_context_leakage(auth_client, option_text, expected_code):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="A28生产线标准检验",
        obj="A28产品剪口部位",
        action="散口复核",
        standard="剪口无散口",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品的剪口部位成品检视时，散口复核应满足什么要求？",
            "options": [
                {"key": "A", "content": option_text, "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "剪口边位平整", "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "线迹均匀", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "表面平整", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert expected_code in {issue["code"] for issue in result["issues"]}
    assert result["passed"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("option_text", ["剪口无散口", "无散口"])
async def test_phase3_hard_validation_accepts_atomic_correct_option(auth_client, option_text):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="A28生产线标准检验",
        obj="A28产品剪口部位",
        action="散口复核",
        standard="剪口无散口",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品的剪口部位成品检视时，散口复核应满足什么要求？",
            "options": [
                {"key": "A", "content": option_text, "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "剪口边位平整", "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "线迹均匀", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "表面平整", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert {issue["code"] for issue in result["issues"]}.isdisjoint({"OPTION_CONTEXT_LEAKED", "OPTION_NOT_ATOMIC"})
    assert result["passed"] is True


@pytest.mark.asyncio
async def test_phase3_option_content_prefers_clean_standard_phrase(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="A28生产线标准检验",
        obj="A28产品剪口部位",
        action="散口复核",
        standard="A28产品剪口部位散口复核要求剪口无散口",
    )
    async with async_session_factory() as session:
        point = await session.get(DocumentKnowledgePoint, point_id)

    assert option_content_from_point(point) == "剪口无散口"


@pytest.mark.asyncio
async def test_phase3_semantic_review_accepts_professional_adjacent_distractor(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="线迹完整性",
        obj="A28产品暗线接驳部位",
        action="完整性检查",
        standard="无松线，无断线",
    )
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品的暗线接驳部位，线迹完整性应满足什么要求？",
            "options": [
                {"key": "A", "content": "无松线，无断线", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "无污渍，无色差", "correct": False, "knowledgePointId": None},
                {"key": "C", "content": "边位位置正确", "correct": False, "knowledgePointId": None},
                {"key": "D", "content": "表面平整", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        review = await QuestionSemanticReviewService().review(candidate, context)

    codes = {issue["code"] for issue in review["issues"]}
    assert "DISTRACTOR_DIRECT_OPPOSITE" not in codes
    assert "DISTRACTOR_TOO_CHILDISH" not in codes
    assert review["passed"] is True


def test_phase3_contextual_distractor_type_mapping():
    numeric = make_distractor("拉链来回开关5次")
    position = make_distractor("边位位置")
    stitch = make_distractor("无松线，无断线")

    assert "10次" in numeric
    assert position == "中间位置"
    assert stitch in {"无污渍、无色差", "尺寸在公差范围内", "表面平整，无明显起伏"}
    assert "允许" not in stitch


@pytest.mark.asyncio
async def test_phase3_hard_validation_keeps_trivial_numeric_change_blocked(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(task["id"], standard="5次")
    async with async_session_factory() as session:
        task_model = await session.get(__import__("app.models.question", fromlist=["QuestionGenerationTask"]).QuestionGenerationTask, task["id"])
        point = await session.get(DocumentKnowledgePoint, point_id)
        context = CandidateValidationContext(task_model, [point])
        candidate = {
            "question_type": "single_choice",
            "stem": "A28产品的拉链部位，开关次数应满足什么要求？",
            "options": [
                {"key": "A", "content": "5次", "correct": True, "knowledgePointId": point.id},
                {"key": "B", "content": "6次", "correct": False, "knowledgePointId": None},
            ],
            "correct_answers": ["A"],
            "knowledge_point_ids": [point.id],
            "source_evidence": [
                {
                    "knowledgePointId": point.id,
                    "sourceText": point.source_text,
                    "documentId": point.document_id,
                    "pageId": point.page_id,
                    "regionId": point.region_id,
                }
            ],
        }

        result = QuestionHardValidationService().validate(candidate, context)

    assert "DISTRACTOR_TOO_SIMILAR" in {issue["code"] for issue in result["issues"]}


@pytest.mark.asyncio
async def test_phase3_parallel_requirements_prefer_four_option_two_answer(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_source_point(
        task["id"],
        category="线迹完整性",
        obj="A28产品暗线接驳部位",
        action="完整性检查",
        standard="无松线，无断线",
    )

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/generate-candidates",
        json={"knowledgePointIds": [point_id], "optionCount": 4},
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["data"]["created"][0]
    assert candidate["question_type"] == "multiple_choice"
    assert len(candidate["options"]) == 4
    assert set(candidate["correct_answers"]) == _correct_keys(candidate)
    assert _correct_contents(candidate) == {"无松线", "无断线"}
    wrong_texts = [item["content"] for item in candidate["options"] if not item["correct"]]
    assert all("允许" not in item for item in wrong_texts)
