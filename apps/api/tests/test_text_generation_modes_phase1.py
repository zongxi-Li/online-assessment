import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.api.question import KnowledgeBlockCandidateGenerationRequest
from app.core.text_generation_modes import TextGenerationMode, get_text_generation_mode_spec
from app.database import async_session_factory
from app.models.question import GeneratedQuestionCandidate, Question, QuestionVersion
from app.schemas.business import GeneratedQuestionCandidateCreate, GeneratedQuestionCandidateOut


def test_text_generation_modes_migration_declares_nullable_columns():
    migration = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0030_text_generation_modes.py"
    text = migration.read_text(encoding="utf-8")
    assert 'sa.Column("generation_mode", sa.String(length=50), nullable=True)' in text
    assert 'sa.Column("required_selection_count", sa.Integer(), nullable=True)' in text
    assert 'op.add_column("generated_question_candidates"' in text
    assert 'op.add_column("questions"' in text
    assert 'op.add_column("question_versions"' in text
    assert "UPDATE GENERATED_QUESTION_CANDIDATES" not in text.upper()


async def _create_task(auth_client) -> str:
    suffix = uuid.uuid4().hex[:8]
    workshop = await auth_client.post(
        "/api/workshops",
        json={"name": f"Text Modes {suffix}", "code": f"TXT-{suffix}"},
    )
    assert workshop.status_code == 200, workshop.text
    task = await auth_client.post(
        "/api/question-generation-tasks",
        json={"workshop_id": workshop.json()["data"]["id"]},
    )
    assert task.status_code == 200, task.text
    return task.json()["data"]["id"]


def test_text_generation_mode_specs_are_explicit():
    binary = get_text_generation_mode_spec(TextGenerationMode.TEXT_BINARY_SINGLE)
    assert binary.generation_mode == "TEXT_BINARY_SINGLE"
    assert binary.question_type == "single_choice"
    assert binary.option_count == 2
    assert binary.correct_answer_count == 1
    assert binary.required_selection_count == 1

    four_choose_two = get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO")
    assert four_choose_two.generation_mode == "TEXT_FOUR_CHOOSE_TWO"
    assert four_choose_two.question_type == "multiple_choice"
    assert four_choose_two.option_count == 4
    assert four_choose_two.correct_answer_count == 2
    assert four_choose_two.required_selection_count == 2
    assert four_choose_two.multiple_choice_scoring == "ALL_OR_NOTHING"


def test_invalid_text_generation_mode_is_rejected():
    with pytest.raises(ValueError, match="generation_mode"):
        get_text_generation_mode_spec("TEXT_UNKNOWN")


def test_knowledge_block_request_generation_mode_defaults_and_legacy_compatibility():
    legacy = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"],
        question_types=["single_choice"],
        option_count=4,
    )
    assert legacy.generation_mode is None
    assert legacy.question_types == ["single_choice"]
    assert legacy.option_count == 4

    binary = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"],
        generation_mode="TEXT_BINARY_SINGLE",
    )
    assert binary.generation_mode == "TEXT_BINARY_SINGLE"
    assert binary.question_types == ["single_choice"]
    assert binary.option_count == 2

    four_choose_two = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"],
        generation_mode="TEXT_FOUR_CHOOSE_TWO",
    )
    assert four_choose_two.generation_mode == "TEXT_FOUR_CHOOSE_TWO"
    assert four_choose_two.question_types == ["multiple_choice"]
    assert four_choose_two.option_count == 4


@pytest.mark.parametrize(
    "payload",
    [
        {"generation_mode": "TEXT_BINARY_SINGLE", "option_count": 4},
        {"generation_mode": "TEXT_FOUR_CHOOSE_TWO", "question_types": ["single_choice"]},
        {"generation_mode": "TEXT_UNKNOWN"},
        {"question_types": ["single_choice"], "option_count": 2},
        {"question_types": ["multiple_choice"], "option_count": 4},
    ],
)
def test_knowledge_block_request_rejects_ambiguous_or_conflicting_modes(payload):
    with pytest.raises(ValidationError):
        KnowledgeBlockCandidateGenerationRequest(knowledge_block_ids=["kb-1"], **payload)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"generation_mode": "TEXT_BINARY_SINGLE", "option_count": 4},
        {"generation_mode": "TEXT_FOUR_CHOOSE_TWO", "question_types": ["single_choice"]},
        {"generation_mode": "TEXT_UNKNOWN"},
        {"question_types": ["single_choice"], "option_count": 2},
        {"question_types": ["multiple_choice"], "option_count": 4},
    ],
)
async def test_knowledge_block_generation_endpoint_returns_422_for_invalid_mode_requests(auth_client, payload):
    task_id = await _create_task(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": ["kb-1"], **payload},
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_explicit_text_binary_mode_reaches_service_boundary_without_prompt_generation(auth_client):
    task_id = await _create_task(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={"knowledge_block_ids": ["kb-1"], "generation_mode": "TEXT_BINARY_SINGLE"},
    )
    assert response.status_code == 501, response.text
    assert "TEXT_BINARY_SINGLE" in response.text


@pytest.mark.asyncio
async def test_candidate_mode_fields_are_nullable_and_response_includes_option_count(auth_client):
    task_id = await _create_task(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates",
        json={
            "question_type": "single_choice",
            "stem": "Legacy four option candidate",
            "options": [
                {"key": "A", "text": "One", "correct": True},
                {"key": "B", "text": "Two", "correct": False},
                {"key": "C", "text": "Three", "correct": False},
                {"key": "D", "text": "Four", "correct": False},
            ],
            "correct_answers": ["A"],
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generation_mode"] is None
    assert data["required_selection_count"] is None
    assert data["option_count"] == 4
    assert "correct_option_keys" not in data
    assert "correct_answer" not in data

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, data["id"])
        assert candidate.generation_mode is None
        assert candidate.required_selection_count is None


@pytest.mark.asyncio
async def test_text_binary_candidate_writes_generation_mode_fields(auth_client):
    task_id = await _create_task(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates",
        json={
            "generation_mode": "TEXT_BINARY_SINGLE",
            "question_type": "single_choice",
            "stem": "Binary text candidate",
            "options": [
                {"key": "A", "text": "Correct", "correct": True},
                {"key": "B", "text": "Incorrect", "correct": False},
            ],
            "correct_answers": ["A"],
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generation_mode"] == "TEXT_BINARY_SINGLE"
    assert data["required_selection_count"] == 1
    assert data["option_count"] == 2

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, data["id"])
        assert candidate.generation_mode == "TEXT_BINARY_SINGLE"
        assert candidate.required_selection_count == 1


@pytest.mark.asyncio
async def test_formal_questions_store_and_resolve_required_selection_count(auth_client):
    single = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "single_choice",
            "stem": "Single choice legacy compatible question",
            "options": [{"key": "A", "text": "A"}],
            "answer": '{"selected_keys": ["A"]}',
        },
    )
    assert single.status_code == 200, single.text
    single_data = single.json()["data"]
    assert single_data["required_selection_count"] == 1

    multiple = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "multiple_choice",
            "stem": "Four choose two ready question",
            "options": [
                {"key": "A", "text": "A"},
                {"key": "B", "text": "B"},
                {"key": "C", "text": "C"},
                {"key": "D", "text": "D"},
            ],
            "answer": '{"selected_keys": ["A", "C"]}',
            "required_selection_count": 2,
        },
    )
    assert multiple.status_code == 200, multiple.text
    multiple_data = multiple.json()["data"]
    assert multiple_data["required_selection_count"] == 2

    ordinary_multiple = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "multiple_choice",
            "stem": "Ordinary multiple choice remains generic",
            "options": [{"key": "A", "text": "A"}, {"key": "B", "text": "B"}],
            "answer": '{"selected_keys": ["A", "B"]}',
        },
    )
    assert ordinary_multiple.status_code == 200, ordinary_multiple.text
    assert ordinary_multiple.json()["data"]["required_selection_count"] is None

    async with async_session_factory() as session:
        single_row = await session.get(Question, single_data["id"])
        multiple_row = await session.get(Question, multiple_data["id"])
        multiple_version = await session.scalar(
            select(QuestionVersion).where(QuestionVersion.question_id == multiple_data["id"])
        )
        assert single_row.required_selection_count is None
        assert multiple_row.required_selection_count == 2
        assert multiple_version.required_selection_count == 2


def test_no_duplicate_answer_fields_are_added():
    candidate_columns = set(GeneratedQuestionCandidate.__table__.columns.keys())
    assert "correct_option_keys" not in candidate_columns
    assert "correct_answer" not in candidate_columns
    assert "correct_option_keys" not in GeneratedQuestionCandidateCreate.model_fields
    assert "correct_answer" not in GeneratedQuestionCandidateCreate.model_fields
    assert "correct_option_keys" not in GeneratedQuestionCandidateOut.model_fields
    assert "correct_answer" not in GeneratedQuestionCandidateOut.model_fields


@pytest.mark.asyncio
async def test_old_image_question_api_remains_removed(auth_client):
    response = await auth_client.post("/api/question-candidates/generate/image", json={})
    assert response.status_code == 404
