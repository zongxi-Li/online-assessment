import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.question import ImageKnowledgeCandidateGenerationRequest
from app.core.image_generation_modes import get_image_generation_mode_spec
from app.core.text_generation_modes import QuestionGenerationDifficulty
from app.services.image_knowledge_candidate_generation_service import (
    CJK_RE,
    ImageKnowledgeCandidateGenerationService,
    ImageKnowledgeCandidateValidationService,
    ImageQuestionScope,
    ImageReferenceBundle,
)
from tests.test_generate_image_candidates_from_assets import _seed_image_candidate_fixture


def _bundle(
    *,
    reference_id: str = "ref-1",
    asset_id: str = "asset-1",
    occurrence_id: str = "occurrence-1",
    block_id: str = "block-1",
) -> ImageReferenceBundle:
    return ImageReferenceBundle(
        reference=SimpleNamespace(
            id=reference_id,
            review_status="CONFIRMED",
            source_document_id="document-1",
            confidence=0.9,
            reason="confirmed",
            relation_type="INSPECTION_OBJECT_IMAGE",
        ),
        asset=SimpleNamespace(id=asset_id, storage_key="images/test.jpg", mime_type="image/jpeg"),
        occurrence=SimpleNamespace(
            id=occurrence_id,
            page_number=1,
            bbox_norm_json=json.dumps([0.1, 0.2, 0.3, 0.4]),
        ),
        block=SimpleNamespace(
            id=block_id,
            status="CONFIRMED",
            source_block_ids_json="[]",
            knowledge_type="INSPECTION_REQUIREMENT",
            inspection_object="剪口部位",
            inspection_action="剪口检视",
            defect_type="散口",
            standard="剪口无散口",
            acceptance_criteria="剪口无散口",
            source_text="剪口部位应无散口",
        ),
    )


def _scope(*, multiple_bindings: bool = False) -> ImageQuestionScope:
    bundles = [_bundle()]
    if multiple_bindings:
        bundles.append(_bundle(reference_id="ref-2", block_id="block-2"))
    return ImageQuestionScope(tuple(bundles))


def _easy_payload(*, stem: str = "图中“剪口部位”有什么要求？") -> dict:
    return {
        "questionType": "single_choice",
        "stem": stem,
        "optionCount": 2,
        "requiredSelectionCount": 1,
        "generationMode": "IMAGE_BINARY_SINGLE",
        "options": [
            {"key": "A", "content": "剪口无散口", "correct": True, "knowledgeBlockId": "block-1"},
            {"key": "B", "content": "剪口轻微散口", "correct": False, "knowledgeBlockId": None},
        ],
        "correctAnswers": ["A"],
        "sourceEvidence": [
            {
                "sourceImageReferenceId": "ref-1",
                "sourceImageAssetId": "asset-1",
                "sourceImageOccurrenceId": "occurrence-1",
                "sourceKnowledgeBlockId": "block-1",
                "imageStorageKey": "images/test.jpg",
                "knowledgeType": "INSPECTION_REQUIREMENT",
                "inspectionObject": "剪口部位",
                "inspectionAction": "剪口检视",
                "standard": "剪口无散口",
            }
        ],
        "modelMetadata": {
            "imageQuestionMode": "IMAGE_TO_TEXT",
            "generationMode": "IMAGE_BINARY_SINGLE",
            "difficulty": "EASY",
            "sourceImageReferenceId": "ref-1",
            "sourceImageAssetId": "asset-1",
            "sourceImageOccurrenceId": "occurrence-1",
            "sourceKnowledgeBlockId": "block-1",
            "imageReferenceIds": ["ref-1"],
            "imageAssetIds": ["asset-1"],
            "imageOccurrenceIds": ["occurrence-1"],
            "knowledgeBlockIds": ["block-1"],
            "imageScopeReferenceIds": ["ref-1"],
            "imageScopeKnowledgeBlockIds": ["block-1"],
        },
    }


def _validate(payload: dict, *, difficulty: QuestionGenerationDifficulty) -> dict:
    return ImageKnowledgeCandidateValidationService().validate(
        payload,
        _scope(),
        get_image_generation_mode_spec("IMAGE_BINARY_SINGLE"),
        difficulty=difficulty,
    )


def test_image_generation_schema_accepts_standard_easy_and_defaults_standard():
    default = ImageKnowledgeCandidateGenerationRequest(generation_mode="IMAGE_BINARY_SINGLE")
    standard = ImageKnowledgeCandidateGenerationRequest(
        generation_mode="IMAGE_BINARY_SINGLE", difficulty="STANDARD"
    )
    easy = ImageKnowledgeCandidateGenerationRequest(
        generation_mode="IMAGE_BINARY_SINGLE", difficulty="EASY"
    )

    assert default.difficulty == QuestionGenerationDifficulty.STANDARD
    assert standard.difficulty == QuestionGenerationDifficulty.STANDARD
    assert easy.difficulty == QuestionGenerationDifficulty.EASY
    assert easy.option_count == 2


def test_image_generation_schema_rejects_invalid_and_four_choose_two_easy():
    with pytest.raises(ValidationError):
        ImageKnowledgeCandidateGenerationRequest(
            generation_mode="IMAGE_BINARY_SINGLE", difficulty="HARD"
        )
    with pytest.raises(ValidationError):
        ImageKnowledgeCandidateGenerationRequest(
            generation_mode="IMAGE_FOUR_CHOOSE_TWO", difficulty="EASY"
        )


@pytest.mark.parametrize("length,blocked", [(20, False), (21, True)])
def test_easy_image_stem_cjk_length_boundary(length, blocked):
    result = _validate(_easy_payload(stem="检" * length), difficulty=QuestionGenerationDifficulty.EASY)
    codes = {item["code"] for item in result["issues"]}
    assert ("EASY_IMAGE_STEM_TOO_LONG" in codes) is blocked


@pytest.mark.parametrize("key,length,blocked", [("A", 12, False), ("A", 13, True), ("B", 13, True)])
def test_easy_image_option_cjk_length_boundary_and_field(key, length, blocked):
    payload = _easy_payload()
    option = next(item for item in payload["options"] if item["key"] == key)
    option["content"] = ("检" if key == "A" else "查") * length
    result = _validate(payload, difficulty=QuestionGenerationDifficulty.EASY)
    matching = [item for item in result["issues"] if item["code"] == "EASY_IMAGE_OPTION_TOO_LONG"]
    assert bool(matching) is blocked
    if blocked:
        assert any(item["field"] == f"options.{key}" for item in matching)


def test_standard_does_not_run_easy_image_length_rules():
    payload = _easy_payload(stem="检" * 21)
    payload["options"][0]["content"] = "检" * 13
    result = _validate(payload, difficulty=QuestionGenerationDifficulty.STANDARD)
    assert not {item["code"] for item in result["issues"]} & {
        "EASY_IMAGE_STEM_TOO_LONG",
        "EASY_IMAGE_OPTION_TOO_LONG",
        "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS",
    }


def test_image_four_choose_two_never_runs_easy_hard_rules():
    payload = _easy_payload(stem="检" * 21)
    payload["generationMode"] = "IMAGE_FOUR_CHOOSE_TWO"
    payload["modelMetadata"]["generationMode"] = "IMAGE_FOUR_CHOOSE_TWO"
    result = ImageKnowledgeCandidateValidationService().validate(
        payload,
        _scope(),
        get_image_generation_mode_spec("IMAGE_FOUR_CHOOSE_TWO"),
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert not {item["code"] for item in result["issues"]} & {
        "EASY_IMAGE_STEM_TOO_LONG",
        "EASY_IMAGE_OPTION_TOO_LONG",
        "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS",
    }


def test_easy_image_single_source_binding_passes_and_multiple_sources_block():
    single = _validate(_easy_payload(), difficulty=QuestionGenerationDifficulty.EASY)
    multiple_payload = _easy_payload()
    multiple_payload["sourceEvidence"].append(
        {
            "sourceImageReferenceId": "ref-2",
            "sourceImageAssetId": "asset-2",
            "sourceImageOccurrenceId": "occurrence-2",
            "sourceKnowledgeBlockId": "block-2",
            "imageStorageKey": "images/test-2.jpg",
        }
    )
    multiple_payload["modelMetadata"]["imageAssetIds"].append("asset-2")
    multiple_payload["modelMetadata"]["imageOccurrenceIds"].append("occurrence-2")
    multiple_payload["modelMetadata"]["knowledgeBlockIds"].append("block-2")
    multiple = _validate(multiple_payload, difficulty=QuestionGenerationDifficulty.EASY)
    option_source_payload = _easy_payload()
    option_source_payload["options"][1]["knowledgeBlockId"] = "block-2"
    option_source = ImageKnowledgeCandidateValidationService().validate(
        option_source_payload,
        _scope(multiple_bindings=True),
        get_image_generation_mode_spec("IMAGE_BINARY_SINGLE"),
        difficulty=QuestionGenerationDifficulty.EASY,
    )

    assert "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS" not in {item["code"] for item in single["issues"]}
    assert "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS" in {item["code"] for item in multiple["issues"]}
    assert "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS" in {item["code"] for item in option_source["issues"]}


def test_easy_image_scope_may_have_multiple_bindings_when_candidate_uses_one():
    payload = _easy_payload()
    payload["modelMetadata"]["imageScopeReferenceIds"].append("ref-2")
    payload["modelMetadata"]["imageScopeKnowledgeBlockIds"].append("block-2")
    result = ImageKnowledgeCandidateValidationService().validate(
        payload,
        _scope(multiple_bindings=True),
        get_image_generation_mode_spec("IMAGE_BINARY_SINGLE"),
        difficulty=QuestionGenerationDifficulty.EASY,
    )
    assert "EASY_IMAGE_MULTIPLE_SOURCE_BINDINGS" not in {item["code"] for item in result["issues"]}


def test_easy_image_rejects_non_visual_source_and_ambiguous_stem():
    payload = _easy_payload(stem="这个部位有什么要求？")
    evidence = payload["sourceEvidence"][0]
    evidence.update(
        {
            "knowledgeType": "PERSONNEL_ENVIRONMENT_REQUIREMENT",
            "inspectionObject": "检验环境与人员资质",
            "inspectionAction": "QC岗位作业前",
            "standard": "视力≥1.0，需经过培训，场地照度800Lux",
        }
    )
    result = _validate(payload, difficulty=QuestionGenerationDifficulty.EASY)
    codes = {item["code"] for item in result["issues"]}
    assert "EASY_IMAGE_SOURCE_NOT_VISUAL" in codes
    assert "EASY_IMAGE_STEM_AMBIGUOUS" in codes


def test_easy_image_skips_non_visual_block_and_preserves_decimal_clause():
    bundle = _bundle()
    bundle.block.knowledge_type = "PERSONNEL_ENVIRONMENT_REQUIREMENT"
    bundle.block.inspection_object = "检验环境与人员资质"
    bundle.block.inspection_action = "QC岗位作业前"
    bundle.block.standard = "视力≥1.0，需经tomtoc检验规范培训，场地冷白荧灯800-1200Lux"
    bundle.block.acceptance_criteria = bundle.block.standard
    bundle.block.source_text = bundle.block.standard
    service = ImageKnowledgeCandidateGenerationService()

    assert service._easy_answer_text(bundle.block) == "视力≥1.0"
    assert service._scope_payloads(
        ImageQuestionScope((bundle,)),
        get_image_generation_mode_spec("IMAGE_BINARY_SINGLE"),
        difficulty=QuestionGenerationDifficulty.EASY,
    ) == []


async def _generate(auth_client, fixture: dict, difficulty: str) -> dict:
    response = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "document_id": fixture["document_id"],
            "image_reference_ids": [fixture["reference_id"]],
            "generation_mode": "IMAGE_BINARY_SINGLE",
            "option_count": 2,
            "max_candidates": 1,
            "difficulty": difficulty,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.asyncio
async def test_easy_image_generation_uses_short_template_and_persists_difficulty(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await _generate(auth_client, fixture, "EASY")
    assert generated["generatedCount"] == 1
    candidate_id = generated["candidateIds"][0]

    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)
    assert candidate["stem"] == "图中“A28剪口部位”有什么要求？"
    assert len(CJK_RE.findall(candidate["stem"])) <= 20
    assert all(len(CJK_RE.findall(option["content"])) <= 12 for option in candidate["options"])
    assert not {option["content"] for option in candidate["options"]} & {"正确", "错误", "合格", "不合格", "是", "否"}
    assert candidate["model_metadata"]["difficulty"] == "EASY"
    assert candidate["validation_result"]["difficulty"] == "EASY"

    revalidated = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate_id}/validate"
    )
    assert revalidated.status_code == 200, revalidated.text
    assert revalidated.json()["data"]["model_metadata"]["difficulty"] == "EASY"
    assert revalidated.json()["data"]["validation_result"]["difficulty"] == "EASY"

    repaired = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/candidates/{candidate_id}/repair"
    )
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["data"]["model_metadata"]["difficulty"] == "EASY"
    assert repaired.json()["data"]["validation_result"]["difficulty"] == "EASY"


@pytest.mark.asyncio
async def test_standard_image_generation_keeps_existing_stem_and_persists_standard(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client)
    generated = await _generate(auth_client, fixture, "STANDARD")
    candidate_id = generated["candidateIds"][0]
    listed = await auth_client.get(f"/api/question-generation-tasks/{fixture['task_id']}/candidates")
    candidate = next(item for item in listed.json()["data"]["items"] if item["id"] == candidate_id)

    assert candidate["stem"] == "观察图片中的“A28剪口部位”，剪口检视时下列哪项符合检验要求？"
    assert candidate["model_metadata"]["difficulty"] == "STANDARD"
    assert candidate["validation_result"]["difficulty"] == "STANDARD"


@pytest.mark.asyncio
@pytest.mark.parametrize("first,second", [("STANDARD", "EASY"), ("EASY", "STANDARD")])
async def test_image_standard_and_easy_coverage_are_isolated(auth_client, first, second):
    fixture = await _seed_image_candidate_fixture(auth_client)
    first_result = await _generate(auth_client, fixture, first)
    second_result = await _generate(auth_client, fixture, second)
    assert first_result["generatedCount"] == 1
    assert second_result["generatedCount"] == 1


@pytest.mark.asyncio
async def test_image_four_choose_two_easy_returns_422_and_standard_coverage_is_unchanged(auth_client):
    fixture = await _seed_image_candidate_fixture(auth_client, distractor_count=4, bind_related_blocks=True)
    easy = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "image_reference_ids": fixture["reference_ids"],
            "generation_mode": "IMAGE_FOUR_CHOOSE_TWO",
            "difficulty": "EASY",
        },
    )
    assert easy.status_code == 422
    invalid = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets",
        json={
            "image_reference_ids": fixture["reference_ids"],
            "generation_mode": "IMAGE_BINARY_SINGLE",
            "difficulty": "HARD",
        },
    )
    assert invalid.status_code == 422

    payload = {
        "image_reference_ids": fixture["reference_ids"],
        "generation_mode": "IMAGE_FOUR_CHOOSE_TWO",
        "difficulty": "STANDARD",
        "max_candidates": 3,
    }
    first = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets", json=payload
    )
    second = await auth_client.post(
        f"/api/question-generation-tasks/{fixture['task_id']}/generate-image-candidates-from-assets", json=payload
    )
    assert first.status_code == 200 and first.json()["data"]["generatedCount"] >= 1
    assert second.status_code == 200 and second.json()["data"]["generatedCount"] == 0
    assert second.json()["data"]["skippedDuplicate"] >= 1


def test_historical_image_candidate_without_difficulty_defaults_to_standard():
    candidate = SimpleNamespace(model_metadata=json.dumps({"imageQuestionMode": "IMAGE_TO_TEXT"}))
    assert ImageKnowledgeCandidateGenerationService._candidate_difficulty(candidate) == QuestionGenerationDifficulty.STANDARD


def test_admin_image_difficulty_contract_is_present():
    admin_root = Path(__file__).resolve().parents[2] / "admin" / "src"
    if not admin_root.exists():
        pytest.skip("admin source is not copied into the API container")
    workbench = (admin_root / "views" / "generation" / "ReviewWorkbench.vue").read_text(encoding="utf-8")
    assert "imageGenerationForm.difficulty" in workbench
    assert "difficulty: 'STANDARD'" in workbench
    assert "difficulty: imageGenerationForm.difficulty" in workbench
    assert "generationMode !== 'IMAGE_BINARY_SINGLE'" in workbench
    assert "imageGenerationForm.difficulty = 'STANDARD'" in workbench
    assert "'image:' + mode + ':' + difficulty" in workbench
