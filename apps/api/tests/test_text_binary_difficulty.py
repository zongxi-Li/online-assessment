import json
import uuid
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.question import KnowledgeBlockCandidateGenerationRequest
from app.core.text_generation_modes import (
    QuestionGenerationDifficulty,
    get_text_generation_mode_spec,
)
from app.database import async_session_factory
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, SourceDocument
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.services.knowledge_block_candidate_generation_service import KnowledgeBlockCandidateGenerationService
from app.services.model_providers import question_provider as question_provider_module
from app.services.model_providers.question_provider import (
    DeepSeekQuestionGenerationProvider,
    MockQuestionGenerationProvider,
)
from app.services.text_question_candidate_validator import validate_text_candidate


def _block(block_id: str = "kb-1") -> SimpleNamespace:
    return SimpleNamespace(
        id=block_id,
        status="CONFIRMED",
        inspection_object="拉链",
        inspection_action="检验",
        standard="发现断线后应停止作业并报告",
        acceptance_criteria="发现断线后应停止作业并报告",
        source_text="发现断线后应停止作业并报告",
    )


def _binary_payload(stem: str, block_ids: list[str] | None = None) -> dict:
    block_ids = block_ids or ["kb-1"]
    return {
        "questionType": "single_choice",
        "stem": stem,
        "optionCount": 2,
        "options": [
            {"key": "A", "content": "停止作业并报告", "correct": True, "knowledgeBlockId": block_ids[0]},
            {"key": "B", "content": "继续生产稍后处理", "correct": False, "knowledgeBlockId": None},
        ],
        "correctAnswers": ["A"],
        "requiredSelectionCount": 1,
        "knowledgeBlockIds": block_ids,
        "sourceEvidence": [
            {"knowledgeBlockId": block_id, "sourceText": "发现断线后应停止作业并报告"}
            for block_id in block_ids
        ],
    }


def _four_choose_two_payload(stem: str) -> dict:
    return {
        "questionType": "multiple_choice",
        "stem": stem,
        "optionCount": 4,
        "options": [
            {"key": "A", "content": "停止作业", "correct": True, "knowledgeBlockId": "kb-1"},
            {"key": "B", "content": "继续生产", "correct": False},
            {"key": "C", "content": "报告异常", "correct": True, "knowledgeBlockId": "kb-1"},
            {"key": "D", "content": "忽略问题", "correct": False},
        ],
        "correctAnswers": ["A", "C"],
        "requiredSelectionCount": 2,
        "knowledgeBlockIds": ["kb-1"],
        "sourceEvidence": [
            {
                "knowledgeBlockId": "kb-1",
                "sourceText": "发现断线后应停止作业并报告",
                "independentFacts": ["停止作业", "报告异常"],
            }
        ],
    }


def test_difficulty_schema_defaults_accepts_values_and_rejects_invalid_value():
    default = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"], generation_mode="TEXT_BINARY_SINGLE"
    )
    easy = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"], generation_mode="TEXT_BINARY_SINGLE", difficulty="EASY"
    )
    standard = KnowledgeBlockCandidateGenerationRequest(
        knowledge_block_ids=["kb-1"], generation_mode="TEXT_BINARY_SINGLE", difficulty="STANDARD"
    )
    assert default.difficulty == QuestionGenerationDifficulty.STANDARD
    assert easy.difficulty == QuestionGenerationDifficulty.EASY
    assert standard.difficulty == QuestionGenerationDifficulty.STANDARD
    with pytest.raises(ValidationError):
        KnowledgeBlockCandidateGenerationRequest(
            knowledge_block_ids=["kb-1"], generation_mode="TEXT_BINARY_SINGLE", difficulty="HARD"
        )
    with pytest.raises(ValidationError):
        KnowledgeBlockCandidateGenerationRequest(
            knowledge_block_ids=["kb-1"], generation_mode="TEXT_FOUR_CHOOSE_TWO", difficulty="EASY"
        )


def test_easy_prompt_has_easy_rules_and_standard_prompt_is_unchanged():
    provider = DeepSeekQuestionGenerationProvider(
        base_url="https://api.deepseek.com", api_key="test", model_name="deepseek-chat"
    )
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    easy_prompt = provider._build_prompt(
        [_block()], mode_spec=spec, expected_count=1, difficulty=QuestionGenerationDifficulty.EASY
    )
    standard_prompt = provider._build_prompt(
        [_block()], mode_spec=spec, expected_count=1, difficulty=QuestionGenerationDifficulty.STANDARD
    )
    for expected in (
        "简单出题模式",
        "25 个汉字",
        "双重否定",
        "以下哪项错误",
        "三种问法",
        "同一判断维度的相反结论",
        "判定为不合格",
        "25%",
        "剪掉断线继续使用",
    ):
        assert expected in easy_prompt
    assert "简单出题模式" not in standard_prompt
    assert "25 个汉字" not in standard_prompt
    assert "三种问法" not in standard_prompt


@pytest.mark.asyncio
async def test_mock_provider_accepts_easy_and_standard_difficulty():
    provider = MockQuestionGenerationProvider()
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    easy = await provider.generate_questions(
        [_block()], mode_spec=spec, max_candidates=1, difficulty=QuestionGenerationDifficulty.EASY
    )
    standard = await provider.generate_questions(
        [_block()], mode_spec=spec, max_candidates=1, difficulty=QuestionGenerationDifficulty.STANDARD
    )
    assert "发现异常后正确的做法" in easy.questions[0].question_text
    assert "第 1 项要求" in standard.questions[0].question_text


@pytest.mark.asyncio
async def test_deepseek_provider_accepts_and_forwards_easy_difficulty(monkeypatch):
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "model": "deepseek-chat",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "questions": [
                                        {
                                            "status": "GENERATED",
                                            "question_text": "发现问题怎么办？",
                                            "question_type": "single_choice",
                                            "option_count": 2,
                                            "options": [
                                                {"key": "A", "text": "停止并报告"},
                                                {"key": "B", "text": "继续生产"},
                                            ],
                                            "correct_option_keys": ["A"],
                                            "explanation": "依据来源标准",
                                            "source_knowledge_block_ids": ["kb-1"],
                                        }
                                    ]
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ],
            }

    class FakeClient:
        def __init__(self, *, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, headers, json):
            captured.update({"url": url, "headers": headers, "payload": json})
            return FakeResponse()

    monkeypatch.setattr(question_provider_module.httpx, "AsyncClient", FakeClient)
    provider = DeepSeekQuestionGenerationProvider(
        base_url="https://api.deepseek.com", api_key="test", model_name="deepseek-chat"
    )
    result = await provider.generate_questions(
        [_block()],
        mode_spec=get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        max_candidates=1,
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert result.questions[0].question_text == "发现问题怎么办？"
    assert "简单出题模式" in captured["payload"]["messages"][1]["content"]


def test_easy_stem_cjk_length_boundary_and_standard_compatibility():
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    easy_25 = validate_text_candidate(
        _binary_payload("检" * 25), spec, [_block()], difficulty=QuestionGenerationDifficulty.EASY
    )
    easy_26 = validate_text_candidate(
        _binary_payload("检" * 26), spec, [_block()], difficulty=QuestionGenerationDifficulty.EASY
    )
    standard_26 = validate_text_candidate(
        _binary_payload("检" * 26), spec, [_block()], difficulty=QuestionGenerationDifficulty.STANDARD
    )
    assert "EASY_STEM_TOO_LONG" not in {item["code"] for item in easy_25["issues"]}
    assert "EASY_STEM_TOO_LONG" in {item["code"] for item in easy_26["issues"]}
    assert "EASY_STEM_TOO_LONG" not in {item["code"] for item in standard_26["issues"]}


def test_easy_requires_one_source_block():
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    single = validate_text_candidate(
        _binary_payload("发现断线怎么办"), spec, [_block()], difficulty=QuestionGenerationDifficulty.EASY
    )
    multiple = validate_text_candidate(
        _binary_payload("发现断线怎么办", ["kb-1", "kb-2"]),
        spec,
        [_block(), _block("kb-2")],
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert "EASY_MULTIPLE_KNOWLEDGE_POINTS" not in {item["code"] for item in single["issues"]}
    assert "EASY_MULTIPLE_KNOWLEDGE_POINTS" in {item["code"] for item in multiple["issues"]}


@pytest.mark.parametrize("phrase", ["不得不", "不能不", "不是不", "无不", "未尝不", "不无"])
def test_easy_blocks_high_confidence_double_negation(phrase):
    result = validate_text_candidate(
        _binary_payload(f"发现问题{phrase}处理吗"),
        get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        [_block()],
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    issue = next(item for item in result["issues"] if item["code"] == "EASY_DOUBLE_NEGATION")
    assert issue["field"] == "stem"
    assert issue["message"]
    assert issue["blocking"] is True


@pytest.mark.parametrize("stem", ["不得松动，不得破损", "不能断线，不能跳线"])
def test_easy_double_negation_does_not_block_parallel_prohibitions(stem):
    result = validate_text_candidate(
        _binary_payload(stem),
        get_text_generation_mode_spec("TEXT_BINARY_SINGLE"),
        [_block()],
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert "EASY_DOUBLE_NEGATION" not in {item["code"] for item in result["issues"]}


def _binary_payload_with_options(stem: str, a_text: str, b_text: str, correct_key: str = "A") -> dict:
    payload = _binary_payload(stem)
    payload["options"] = [
        {
            "key": "A",
            "content": a_text,
            "correct": correct_key == "A",
            "knowledgeBlockId": "kb-1",
        },
        {
            "key": "B",
            "content": b_text,
            "correct": correct_key == "B",
            "knowledgeBlockId": None,
        },
    ]
    payload["correctAnswers"] = [correct_key]
    return payload


def test_easy_weak_verdict_pattern_is_warning_not_blocking():
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    pattern = _binary_payload_with_options("发现异常怎么办", "判定为不合格", "剪掉断线继续使用")
    result = validate_text_candidate(pattern, spec, [_block()], difficulty=QuestionGenerationDifficulty.EASY)
    codes = {item["code"]: item for item in result["issues"]}
    assert "EASY_WEAK_VERDICT_PATTERN" in codes
    assert codes["EASY_WEAK_VERDICT_PATTERN"]["severity"] == "warning"
    assert result["passed"] is True


def test_easy_weak_verdict_pattern_not_triggered_by_plausible_pair():
    spec = get_text_generation_mode_spec("TEXT_BINARY_SINGLE")
    plausible = _binary_payload_with_options(
        "发现异常怎么办", "判定为不合格", "表面脏污不影响使用，可继续检验"
    )
    result = validate_text_candidate(plausible, spec, [_block()], difficulty=QuestionGenerationDifficulty.EASY)
    assert "EASY_WEAK_VERDICT_PATTERN" not in {item["code"] for item in result["issues"]}
    assert result["passed"] is True


def test_binary_verdict_stats_counts_passed_candidates_only():
    service = KnowledgeBlockCandidateGenerationService()

    def candidate(options: list[dict], correct: str, passed: bool = True) -> SimpleNamespace:
        return SimpleNamespace(
            validation_status="PASSED" if passed else "FAILED",
            options=json.dumps(options, ensure_ascii=False),
            correct_answers=json.dumps([correct]),
        )

    rows = [
        candidate(
            [{"key": "A", "content": "判定为不合格"}, {"key": "B", "content": "记录并继续检验"}],
            "A",
        ),
        candidate(
            [{"key": "A", "content": "记录并继续检验"}, {"key": "B", "content": "判定为不合格"}],
            "A",
        ),
        candidate(
            [{"key": "A", "content": "目视正常即可放行"}, {"key": "B", "content": "发现异常应停止作业"}],
            "B",
        ),
        candidate(
            [{"key": "A", "content": "判定为不合格"}, {"key": "B", "content": "剪掉断线继续使用"}],
            "A",
            passed=False,
        ),
    ]
    stats = service._binary_verdict_stats(rows)
    assert stats["total"] == 3
    assert stats["with_verdict"] == 2
    assert stats["verdict_as_correct"] == 1
    assert stats["verdict_ratio"] == round(2 / 3, 4)
    assert stats["verdict_correct_ratio"] == round(1 / 3, 4)


def test_four_choose_two_never_runs_easy_hard_rules():
    result = validate_text_candidate(
        _four_choose_two_payload("检" * 30 + "不得不"),
        get_text_generation_mode_spec("TEXT_FOUR_CHOOSE_TWO"),
        [_block()],
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert not {item["code"] for item in result["issues"]} & {
        "EASY_STEM_TOO_LONG",
        "EASY_MULTIPLE_KNOWLEDGE_POINTS",
        "EASY_DOUBLE_NEGATION",
    }


async def _create_task_and_block(auth_client) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:8]
    workshop = await auth_client.post(
        "/api/workshops", json={"name": f"Difficulty {suffix}", "code": f"DIF-{suffix}"}
    )
    task_response = await auth_client.post(
        "/api/question-generation-tasks", json={"workshop_id": workshop.json()["data"]["id"]}
    )
    task_id = task_response.json()["data"]["id"]
    async with async_session_factory() as session:
        task = await session.get(QuestionGenerationTask, task_id)
        document = SourceDocument(
            tenant_id=task.tenant_id,
            generation_task_id=task.id,
            original_filename=f"{suffix}.pdf",
            storage_key=f"tests/{suffix}.pdf",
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
            raw_text="zipper opens smoothly",
            normalized_text="zipper opens smoothly",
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
            standard="zipper opens smoothly",
            source_text="zipper opens smoothly",
            bbox_json="[]",
            status="CONFIRMED",
            quality_status="PASS",
        )
        session.add(block)
        await session.commit()
        return task_id, block.id


async def _generate(auth_client, task_id: str, block_id: str, difficulty: str):
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "max_candidates": 1,
            "difficulty": difficulty,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.asyncio
@pytest.mark.parametrize("first,second", [("STANDARD", "EASY"), ("EASY", "STANDARD")])
async def test_standard_and_easy_coverage_are_isolated_in_both_directions(auth_client, first, second):
    task_id, block_id = await _create_task_and_block(auth_client)
    first_result = await _generate(auth_client, task_id, block_id, first)
    second_result = await _generate(auth_client, task_id, block_id, second)
    assert first_result["generated_count"] == 1
    assert second_result["generated_count"] == 1
    assert first_result["created"][0]["model_metadata"]["difficulty"] == first
    assert second_result["created"][0]["model_metadata"]["difficulty"] == second


@pytest.mark.asyncio
async def test_difficulty_persists_through_revalidation_and_repair(auth_client):
    task_id, block_id = await _create_task_and_block(auth_client)
    generated = await _generate(auth_client, task_id, block_id, "EASY")
    candidate_id = generated["created"][0]["id"]
    candidate = generated["created"][0]
    original_answer_key = candidate["correct_answers"][0]
    assert candidate["model_metadata"]["difficulty"] == "EASY"
    assert candidate["validation_result"]["difficulty"] == "EASY"

    validated = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/validate"
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["data"]["model_metadata"]["difficulty"] == "EASY"
    assert validated.json()["data"]["validation_result"]["difficulty"] == "EASY"

    async with async_session_factory() as session:
        row = await session.get(GeneratedQuestionCandidate, candidate_id)
        row.status = "FAILED"
        row.validation_status = "FAILED"
        row.stem = "发现问题不得不继续处理吗"
        row.generation_attempts = 1
        await session.commit()
    repaired = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/candidates/{candidate_id}/repair"
    )
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["data"]["model_metadata"]["difficulty"] == "EASY"
    assert repaired.json()["data"]["validation_result"]["difficulty"] == "EASY"
    assert repaired.json()["data"]["correct_answers"] == [original_answer_key]


def test_historical_candidate_without_difficulty_defaults_to_standard():
    candidate = SimpleNamespace(model_metadata=json.dumps({"source": "document_knowledge_blocks"}))
    assert KnowledgeBlockCandidateGenerationService._candidate_difficulty(candidate) == QuestionGenerationDifficulty.STANDARD


def test_binary_answer_position_remap_preserves_semantics():
    payload = _binary_payload("发现断线怎么办")
    remapped = KnowledgeBlockCandidateGenerationService._place_binary_correct_answer(payload, "B")

    assert payload["correctAnswers"] == ["A"]
    assert remapped["correctAnswers"] == ["B"]
    assert [option["content"] for option in remapped["options"]] == [
        payload["options"][1]["content"],
        payload["options"][0]["content"],
    ]
    assert [option["correct"] for option in remapped["options"]] == [False, True]
    assert remapped["options"][1]["knowledgeBlockId"] == "kb-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("difficulty", ["STANDARD", "EASY"])
async def test_generated_binary_answer_positions_are_balanced(auth_client, monkeypatch, difficulty):
    # 用例前提为 Mock Provider 输出，避免继承真实模型配置导致生成不足 6 题
    monkeypatch.setattr(
        "app.services.knowledge_block_candidate_generation_service.create_question_generation_provider",
        lambda: MockQuestionGenerationProvider(),
    )
    task_id, block_id = await _create_task_and_block(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "max_candidates": 6,
            "difficulty": difficulty,
        },
    )
    assert response.status_code == 200, response.text
    candidates = [
        candidate
        for candidate in response.json()["data"]["created"]
        if candidate["validation_status"] == "PASSED"
    ]
    answer_counts = Counter(candidate["correct_answers"][0] for candidate in candidates)

    assert len(candidates) == 6
    assert answer_counts == {"A": 3, "B": 3}
    for candidate in candidates:
        correct_key = candidate["correct_answers"][0]
        marked_correct = [option["key"] for option in candidate["options"] if option["correct"]]
        assert marked_correct == [correct_key]


@pytest.mark.asyncio
async def test_easy_generation_response_exposes_binary_verdict_stats(auth_client, monkeypatch):
    # 用例前提为 Mock Provider 输出，避免继承真实模型配置导致断言不确定
    monkeypatch.setattr(
        "app.services.knowledge_block_candidate_generation_service.create_question_generation_provider",
        lambda: MockQuestionGenerationProvider(),
    )
    task_id, block_id = await _create_task_and_block(auth_client)
    response = await auth_client.post(
        f"/api/question-generation-tasks/{task_id}/generate-from-knowledge-blocks",
        json={
            "knowledge_block_ids": [block_id],
            "generation_mode": "TEXT_BINARY_SINGLE",
            "max_candidates": 3,
            "difficulty": "EASY",
        },
    )
    assert response.status_code == 200, response.text
    stats = response.json()["data"]["binary_verdict_stats"]
    assert stats["total"] >= 1
    assert stats["with_verdict"] == 0
    assert stats["verdict_ratio"] == 0.0
    assert stats["verdict_correct_ratio"] == 0.0


def test_admin_difficulty_controls_and_payload_contract_are_present():
    admin_root = Path(__file__).resolve().parents[2] / "admin" / "src"
    if not admin_root.exists():
        pytest.skip("admin source is not copied into the API container")
    workbench = (admin_root / "views" / "generation" / "ReviewWorkbench.vue").read_text(encoding="utf-8")
    display = (admin_root / "utils" / "display.js").read_text(encoding="utf-8")
    assert "difficulty: 'STANDARD'" in workbench
    assert 'value="STANDARD">标准' in workbench
    assert 'value="EASY">简单' in workbench
    assert "difficulty: textGenerationForm.difficulty" in workbench
    assert "generationMode !== 'TEXT_BINARY_SINGLE'" in workbench
    assert "textGenerationForm.difficulty = 'STANDARD'" in workbench
    assert "candidateMetadata(row).difficulty || 'STANDARD'" in workbench
    assert "questionGenerationDifficultySpecs" in display
