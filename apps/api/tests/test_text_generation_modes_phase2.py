import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core.text_generation_modes import get_legacy_text_single_four_spec, get_text_generation_mode_spec
from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, SourceDocument
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask
from app.services.model_providers.base import ProviderResponseError
from app.services.model_providers.question_provider import parse_question_generation_json
from app.services.text_question_candidate_validator import validate_text_candidate


async def _create_task(auth_client) -> str:
    suffix = uuid.uuid4().hex[:8]
    workshop = await auth_client.post("/api/workshops", json={"name": f"Text Phase2 {suffix}", "code": f"TP2-{suffix}"})
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post("/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]})
    assert task.status_code == 200, task.text
    return task.json()["data"]["id"]


async def _create_confirmed_block(auth_client, *, standard: str, source_text: str | None = None) -> tuple[str, str]:
    task_id = await _create_task(auth_client)
    async with async_session_factory() as session:
        task = await session.get(QuestionGenerationTask, task_id)
        document = SourceDocument(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            original_filename=f"{uuid.uuid4().hex}.pdf",
            storage_key="tests/text-generation.pdf",
            mime_type="application/pdf",
            file_size=1,
            checksum=uuid.uuid4().hex,
            document_type="PDF",
            status="PARSED",
            page_count=1,
        )
        session.add(document)
        await session.flush()
        page = DocumentPage(
            tenant_id=task.tenant_id,
            document_id=document.id,
            page_number=1,
            raw_text=source_text or standard,
            normalized_text=source_text or standard,
            parse_status="PARSED",
        )
        session.add(page)
        await session.flush()
        block = DocumentKnowledgeBlock(
            tenant_id=task.tenant_id,
            document_id=document.id,
            page_id=page.id,
            page_number=1,
            source_block_ids_json="[]",
            knowledge_type="inspection_standard",
            inspection_object="front zipper",
            inspection_action="inspect",
            standard=standard,
            source_text=source_text or standard,
            bbox_json="[]",
            status="CONFIRMED",
            quality_status="PASS",
        )
        session.add(block)
        await session.commit()
        return task_id, block.id


def _provider_payload(*, option_count: int, correct_keys: list[str], question_type: str = "single_choice") -> dict:
    keys = ["A", "B", "C", "D"][:option_count]
    return {
        "questions": [
            {
                "status": "GENERATED",
                "question_text": "Which inspection statements are correct?",
                "question_type": question_type,
                "option_count": option_count,
                "options": [{"key": key, "content": f"Option {key}"} for key in keys],
                "correct_option_keys": correct_keys,
                "analysis": "Based on the confirmed source.",
                "source_knowledge_block_ids": ["kb-1"],
            }
        ]
    }


def test_provider_dto_accepts_binary_two_options_one_answer():
    result = parse_question_generation_json(
        json.dumps(_provider_payload(option_count=2, correct_keys=["A"])),
        provider="test",
        model_name="mock",
        mode_spec=get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
    )
    assert result.questions[0].option_count == 2
    assert result.questions[0].correct_option_keys == ["A"]


@pytest.mark.parametrize(
    "payload",
    [
        _provider_payload(option_count=4, correct_keys=["A"]),
        _provider_payload(option_count=2, correct_keys=["A", "B"]),
    ],
)
def test_provider_dto_rejects_binary_shape_mismatch(payload):
    with pytest.raises(ProviderResponseError):
        parse_question_generation_json(
            json.dumps(payload),
            provider="test",
            model_name="mock",
            mode_spec=get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        )


def test_provider_dto_accepts_four_choose_two():
    result = parse_question_generation_json(
        json.dumps(_provider_payload(option_count=4, correct_keys=["A", "C"], question_type="multiple_choice")),
        provider="test",
        model_name="mock",
        mode_spec=get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"),
    )
    assert result.questions[0].question_type == "multiple_choice"
    assert result.questions[0].correct_option_keys == ["A", "C"]


@pytest.mark.parametrize("correct_keys", [["A"], ["A", "B", "C"], ["A", "E"]])
def test_provider_dto_rejects_four_choose_two_bad_answer_keys(correct_keys):
    with pytest.raises(ProviderResponseError):
        parse_question_generation_json(
            json.dumps(_provider_payload(option_count=4, correct_keys=correct_keys, question_type="multiple_choice")),
            provider="test",
            model_name="mock",
            mode_spec=get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"),
        )


def test_provider_dto_rejects_duplicate_option_keys():
    payload = _provider_payload(option_count=2, correct_keys=["A"])
    payload["questions"][0]["options"][1]["key"] = "A"
    with pytest.raises(ProviderResponseError):
        parse_question_generation_json(
            json.dumps(payload),
            provider="test",
            model_name="mock",
            mode_spec=get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        )


def test_provider_dto_keeps_legacy_correct_option_key_compatibility():
    payload = _provider_payload(option_count=4, correct_keys=["A"])
    payload["questions"][0].pop("correct_option_keys")
    payload["questions"][0]["correct_option_key"] = "A"
    result = parse_question_generation_json(
        json.dumps(payload),
        provider="test",
        model_name="mock",
        mode_spec=get_legacy_text_single_four_spec(),
    )
    assert result.questions[0].correct_option_keys == ["A"]


def _block() -> SimpleNamespace:
    return SimpleNamespace(
        id="kb-1",
        status="CONFIRMED",
        standard="zipper opens smoothly; puller direction is correct",
        source_text="zipper opens smoothly; puller direction is correct",
    )


def _candidate_payload(*, question_type: str, option_count: int, correct_keys: list[str], evidence_text: str | None = None) -> dict:
    options = [
        {"key": "A", "content": "zipper opens smoothly", "correct": "A" in correct_keys, "knowledgeBlockId": "kb-1"},
        {"key": "B", "content": "release without recording abnormal items", "correct": "B" in correct_keys, "knowledgeBlockId": "kb-1"},
        {"key": "C", "content": "puller direction is correct", "correct": "C" in correct_keys, "knowledgeBlockId": "kb-1"},
        {"key": "D", "content": "inspect by experience only", "correct": "D" in correct_keys, "knowledgeBlockId": "kb-1"},
    ][:option_count]
    return {
        "questionType": question_type,
        "stem": "Which statements match the inspection requirement?",
        "optionCount": option_count,
        "options": options,
        "correctAnswers": correct_keys,
        "requiredSelectionCount": len(correct_keys),
        "knowledgeBlockIds": ["kb-1"],
        "sourceEvidence": [{"knowledgeBlockId": "kb-1", "sourceText": evidence_text or _block().source_text}],
    }


def test_binary_hard_validator_accepts_valid_candidate():
    result = validate_text_candidate(
        _candidate_payload(question_type="single_choice", option_count=2, correct_keys=["A"]),
        get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        [_block()],
    )
    assert result["passed"] is True


@pytest.mark.parametrize(
    "mutator, expected_code",
    [
        (lambda payload: payload["options"].__setitem__(1, {"key": "B", "content": "zipper does not open smoothly", "correct": False, "knowledgeBlockId": "kb-1"}), "TRIVIAL_NEGATION"),
        (lambda payload: payload["options"].__setitem__(1, {"key": "B", "content": "zipper opens smoothly", "correct": False, "knowledgeBlockId": "kb-1"}), "OPTION_DUPLICATE"),
        (lambda payload: payload.__setitem__("stem", "zipper opens smoothly"), "STEM_REVEALS_ANSWER"),
    ],
)
def test_binary_hard_validator_rejects_low_quality_patterns(mutator, expected_code):
    payload = _candidate_payload(question_type="single_choice", option_count=2, correct_keys=["A"])
    mutator(payload)
    result = validate_text_candidate(payload, get_text_generation_mode_spec("TEXT_BINARY_SINGLE"), [_block()])
    assert result["passed"] is False
    assert expected_code in {item["code"] for item in result["issues"]}


def test_four_choose_two_hard_validator_accepts_valid_candidate():
    result = validate_text_candidate(
        _candidate_payload(question_type="multiple_choice", option_count=4, correct_keys=["A", "C"]),
        get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"),
        [_block()],
    )
    assert result["passed"] is True


def test_hard_validator_rejects_english_output_for_chinese_source():
    block = SimpleNamespace(
        id="kb-1",
        status="CONFIRMED",
        standard="拉链开关顺畅；拉头方向正确",
        source_text="拉链开关顺畅；拉头方向正确",
    )
    payload = _candidate_payload(
        question_type="multiple_choice",
        option_count=4,
        correct_keys=["A", "C"],
        evidence_text=block.source_text,
    )
    result = validate_text_candidate(payload, get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"), [block])
    assert result["passed"] is False
    assert "LANGUAGE_MISMATCH" in {item["code"] for item in result["issues"]}


def test_hard_validator_allows_chinese_output_with_latin_abbreviations():
    block = SimpleNamespace(
        id="kb-1",
        status="CONFIRMED",
        standard="QC岗位视力≥1.0；冷白荧灯光照度800-1200Lux；LOGO不脱落",
        source_text="QC岗位视力≥1.0；冷白荧灯光照度800-1200Lux；LOGO不脱落",
    )
    payload = _candidate_payload(
        question_type="multiple_choice",
        option_count=4,
        correct_keys=["A", "C"],
        evidence_text=block.source_text,
    )
    payload["stem"] = "以下哪些符合QC岗位和LOGO检验要求？"
    payload["options"] = [
        {"key": "A", "content": "QC岗位视力应≥1.0", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "B", "content": "异常项目无需记录即可放行", "correct": False, "knowledgeBlockId": "kb-1"},
        {"key": "C", "content": "LOGO应不脱落", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "D", "content": "标准不清时可凭经验检验", "correct": False, "knowledgeBlockId": "kb-1"},
    ]
    result = validate_text_candidate(payload, get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"), [block])
    assert result["passed"] is True
    assert "LANGUAGE_MISMATCH" not in {item["code"] for item in result["issues"]}


@pytest.mark.parametrize(
    "mutator, expected_code",
    [
        (lambda payload: payload["options"].__setitem__(2, {"key": "C", "content": "拉链开关顺畅无阻碍", "correct": True, "knowledgeBlockId": "kb-1"}), "CORRECT_OPTIONS_TOO_SIMILAR"),
        (lambda payload: payload["options"].__setitem__(3, {"key": "D", "content": "all of the above", "correct": False, "knowledgeBlockId": "kb-1"}), "AGGREGATE_OPTION_FORBIDDEN"),
        (lambda payload: payload["options"].pop(), "OPTION_COUNT_INVALID"),
    ],
)
def test_four_choose_two_hard_validator_rejects_invalid_candidates(mutator, expected_code):
    payload = _candidate_payload(question_type="multiple_choice", option_count=4, correct_keys=["A", "C"])
    # Set up Chinese content so similarity check works as intended
    payload["options"] = [
        {"key": "A", "content": "拉链开关顺畅无阻", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "B", "content": "异常项目无需记录即可放行", "correct": False, "knowledgeBlockId": "kb-1"},
        {"key": "C", "content": "拉头方向必须正确", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "D", "content": "标准不清时可凭经验检验", "correct": False, "knowledgeBlockId": "kb-1"},
    ]
    payload["stem"] = "以下哪些符合检验要求？"
    payload["sourceEvidence"] = [{"knowledgeBlockId": "kb-1", "sourceText": "拉链开关顺畅无阻；拉头方向必须正确"}]
    block = SimpleNamespace(
        id="kb-1",
        status="CONFIRMED",
        standard="拉链开关顺畅无阻；拉头方向必须正确",
        source_text="拉链开关顺畅无阻；拉头方向必须正确",
    )
    mutator(payload)
    result = validate_text_candidate(payload, get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"), [block])
    assert result["passed"] is False
    assert expected_code in {item["code"] for item in result["issues"]}


def test_four_choose_two_insufficient_facts_is_warning_not_error():
    """INSUFFICIENT_POSITIVE_FACTS is a non-blocking warning, not an error."""
    payload = _candidate_payload(question_type="multiple_choice", option_count=4, correct_keys=["A", "C"])
    payload["options"] = [
        {"key": "A", "content": "拉链开关顺畅无阻", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "B", "content": "异常项目无需记录即可放行", "correct": False, "knowledgeBlockId": "kb-1"},
        {"key": "C", "content": "拉头方向必须正确", "correct": True, "knowledgeBlockId": "kb-1"},
        {"key": "D", "content": "标准不清时可凭经验检验", "correct": False, "knowledgeBlockId": "kb-1"},
    ]
    payload["stem"] = "以下哪些符合检验要求？"
    # Single-clause source → triggers INSUFFICIENT_POSITIVE_FACTS
    payload["sourceEvidence"] = [{"knowledgeBlockId": "kb-1", "sourceText": "only one fact"}]
    block = SimpleNamespace(
        id="kb-1",
        status="CONFIRMED",
        standard="only one fact",
        source_text="only one fact",
    )
    result = validate_text_candidate(payload, get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"), [block])
    # Must pass — warning is non-blocking
    assert result["passed"] is True
    issue_codes = {item["code"] for item in result["issues"]}
    assert "INSUFFICIENT_POSITIVE_FACTS" in issue_codes
    fact_issue = next(item for item in result["issues"] if item["code"] == "INSUFFICIENT_POSITIVE_FACTS")
    assert fact_issue["severity"] == "warning"
    assert fact_issue["blocking"] is False


@pytest.mark.asyncio
async def test_text_binary_single_generates_and_persists_candidate_only(auth_client):
    task_id, block_id = await _create_confirmed_block(auth_client, standard="zipper opens smoothly")
    async with async_session_factory() as session:
        before_questions = await session.scalar(select(func.count()).select_from(Question))

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "generation_mode": "TEXT_BINARY_SINGLE", "max_candidates": 5},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generation_mode"] == "TEXT_BINARY_SINGLE"
    assert data["question_type"] == "single_choice"
    assert data["option_count"] == 2
    assert data["required_selection_count"] == 1
    assert data["generated_count"] == 5
    candidate = data["created"][0]
    assert candidate["question_type"] == "single_choice"
    assert len(candidate["options"]) == 2
    assert len(candidate["correct_answers"]) == 1
    assert candidate["generation_mode"] == "TEXT_BINARY_SINGLE"
    assert candidate["required_selection_count"] == 1

    async with async_session_factory() as session:
        after_questions = await session.scalar(select(func.count()).select_from(Question))
        row = await session.get(GeneratedQuestionCandidate, candidate["id"])
        assert row.generation_mode == "TEXT_BINARY_SINGLE"
        assert row.required_selection_count == 1
    assert after_questions == before_questions


@pytest.mark.asyncio
async def test_text_four_choose_two_generates_and_persists_candidate_only(auth_client):
    task_id, block_id = await _create_confirmed_block(
        auth_client,
        standard="zipper opens smoothly; puller direction is correct",
    )
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "generation_mode": "TEXT_FOUR_CHOOSE_TWO", "max_candidates": 5},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generation_mode"] == "TEXT_FOUR_CHOOSE_TWO"
    assert data["question_type"] == "multiple_choice"
    assert data["option_count"] == 4
    assert data["required_selection_count"] == 2
    assert data["generated_count"] >= 1
    candidate = data["created"][0]
    assert candidate["question_type"] == "multiple_choice"
    assert len(candidate["options"]) == 4
    assert len(candidate["correct_answers"]) == 2
    assert candidate["required_selection_count"] == 2


@pytest.mark.asyncio
async def test_four_choose_two_skip_reason_is_reported_without_candidate(auth_client):
    task_id, block_id = await _create_confirmed_block(auth_client, standard="only one supported fact")
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "generation_mode": "TEXT_FOUR_CHOOSE_TWO", "max_candidates": 5},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["created"] == []
    assert data["skipped_count"] == 5
    assert data["skip_reasons"]["skipped_insufficient_positive_facts"] == 5


@pytest.mark.asyncio
async def test_one_skipped_block_does_not_block_valid_block(auth_client):
    task_id, skipped_block_id = await _create_confirmed_block(auth_client, standard="only one supported fact")
    async with async_session_factory() as session:
        skipped_block = await session.get(DocumentKnowledgeBlock, skipped_block_id)
        valid_block = DocumentKnowledgeBlock(
            tenant_id=skipped_block.tenant_id,
            document_id=skipped_block.document_id,
            page_id=skipped_block.page_id,
            page_number=1,
            source_block_ids_json="[]",
            knowledge_type="inspection_standard",
            inspection_object="back pocket",
            inspection_action="inspect",
            standard="stitching is complete; logo position is correct",
            source_text="stitching is complete; logo position is correct",
            bbox_json="[]",
            status="CONFIRMED",
            quality_status="PASS",
        )
        session.add(valid_block)
        await session.commit()
        valid_block_id = valid_block.id

    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [skipped_block_id, valid_block_id],
            "generation_mode": "TEXT_FOUR_CHOOSE_TWO",
            "max_candidates": 10,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["skipped_count"] >= 1
    assert any(item["generation_mode"] == "TEXT_FOUR_CHOOSE_TWO" for item in data["created"])


@pytest.mark.asyncio
async def test_text_candidate_repair_success_and_attempt_limit(auth_client):
    task_id, block_id = await _create_confirmed_block(auth_client, standard="zipper opens smoothly")
    generated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": [block_id], "generation_mode": "TEXT_BINARY_SINGLE", "max_candidates": 5},
    )
    candidate_id = generated.json()["data"]["created"][0]["id"]
    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        candidate.status = "FAILED"
        candidate.validation_status = "FAILED"
        candidate.options = json.dumps(
            [
                {"key": "A", "content": "zipper opens smoothly", "correct": True, "knowledgeBlockId": block_id},
                {"key": "B", "content": "zipper does not open smoothly", "correct": False, "knowledgeBlockId": block_id},
            ]
        )
        candidate.correct_answers = json.dumps(["A"])
        candidate.generation_attempts = 1
        await session.commit()

    repaired = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/repair")
    assert repaired.status_code == 200, repaired.text
    repaired_data = repaired.json()["data"]
    assert repaired_data["validation_status"] == "PASSED"
    assert repaired_data["validation_result"]["repairHistory"]

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_id)
        candidate.status = "FAILED"
        candidate.validation_status = "FAILED"
        candidate.options = json.dumps(
            [
                {"key": "A", "content": "zipper opens smoothly", "correct": True, "knowledgeBlockId": block_id},
                {"key": "B", "content": "zipper does not open smoothly", "correct": False, "knowledgeBlockId": block_id},
            ]
        )
        candidate.correct_answers = json.dumps(["A"])
        candidate.generation_attempts = 2
        await session.commit()

    not_repaired = await auth_client.post(f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/repair")
    assert not_repaired.status_code == 200, not_repaired.text
    assert not_repaired.json()["data"]["validation_status"] == "FAILED"
