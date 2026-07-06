from io import BytesIO

import pytest
from docx import Document as WordDocument

from app.services.choice_candidate_validator import (
    ChoiceCandidateSnapshotAdapter,
    ChoiceCandidateValidator,
    normalize_choice_question_type,
)
from app.services.choice_question_pipeline_service import ChoiceAnswerBalancer
from app.services.paper_export_service import build_paper_docx, inspect_exported_paper_docx


def _codes(result):
    return {issue["code"] for issue in result.issues}


def _valid_text_payload():
    return {
        "question_type": "single_choice",
        "stem": "A28产品剪口部位应确认哪项要求？",
        "options": [{"key": "A", "text": "剪口无散口"}, {"key": "B", "text": "边缘对齐一致"}],
        "answer": {"selected_keys": ["A"]},
        "source_quote": "剪口边缘无散口，边位平整。",
    }


def _valid_image_payload():
    return {
        "question_type": "IMAGE_SINGLE_CHOICE",
        "stem": "根据图片，图中区域应确认哪项要求？",
        "options": [{"key": "A", "text": "剪口无散口"}, {"key": "B", "text": "边缘对齐一致"}],
        "answer": {"selected_keys": ["B"]},
        "source_image_object_key": "documents/doc/assets/asset/raw.png",
        "visual_evidence": "图片显示剪口边缘连续，无明显散口。",
        "standard_evidence": "剪口边缘无散口。",
    }


def test_normalize_choice_question_type_aliases():
    assert normalize_choice_question_type("SINGLE_CHOICE") == "single_choice"
    assert normalize_choice_question_type("single_choice") == "single_choice"
    assert normalize_choice_question_type("IMAGE_SINGLE_CHOICE") == "image_single_choice"
    assert normalize_choice_question_type("image_single_choice") == "image_single_choice"


def test_choice_answer_balancer_is_balanced_and_limits_streaks():
    sequence = ChoiceAnswerBalancer().balanced_sequence(20)

    assert sequence.count("A") == 10
    assert sequence.count("B") == 10
    assert len(set(sequence)) == 2
    assert all(sequence[index : index + 4] != [sequence[index]] * 4 for index in range(len(sequence) - 3))


def test_choice_validator_rejects_invalid_ab_shapes_and_answer_distribution():
    validator = ChoiceCandidateValidator()
    payload = _valid_text_payload()
    assert validator.validate_candidate(payload).passed is True

    bad_options = {**payload, "options": payload["options"] + [{"key": "C", "text": "表面无污渍"}]}
    assert "CHOICE_OPTION_COUNT_INVALID" in _codes(validator.validate_candidate(bad_options))

    bad_answer_count = {**payload, "answer": {"selected_keys": ["A", "B"]}}
    assert "CHOICE_ANSWER_COUNT_INVALID" in _codes(validator.validate_candidate(bad_answer_count))

    all_a = [payload, payload]
    assert "CHOICE_ANSWER_DISTRIBUTION_SINGLE_KEY" in _codes(validator.validate_answer_distribution(all_a))

    streak = [{**payload, "answer": {"selected_keys": [key]}} for key in ["A", "A", "A", "A", "B"]]
    assert "CHOICE_ANSWER_DISTRIBUTION_STREAK" in _codes(validator.validate_answer_distribution(streak))


@pytest.mark.parametrize(
    ("mutator", "expected"),
    [
        (lambda p: p["options"][0].update({"text": "手带眼转缝位一圈不跳针无线头包边不暴口边位平整"}), "CHOICE_OPTION_TOO_LONG"),
        (lambda p: p["options"][0].update({"text": "1.剪口无散口"}), "CHOICE_OPTION_CONTAINS_NUMBERED_CLAUSE"),
        (lambda p: p["options"][1].update({"text": "允许松线"}), "CHOICE_WEAK_DISTRACTOR"),
        (lambda p: p.update({"source_quote": ""}), "CHOICE_SOURCE_EVIDENCE_MISSING"),
    ],
)
def test_choice_validator_rejects_option_and_evidence_issues(mutator, expected):
    payload = _valid_text_payload()
    mutator(payload)

    result = ChoiceCandidateValidator().validate_candidate(payload)

    assert expected in _codes(result)


@pytest.mark.parametrize(
    ("mutator", "expected"),
    [
        (lambda p: p.update({"source_image_object_key": ""}), "CHOICE_IMAGE_MISSING"),
        (lambda p: p.update({"visual_evidence": ""}), "CHOICE_IMAGE_VISUAL_EVIDENCE_MISSING"),
        (lambda p: p.update({"stem": "剪口部位应确认哪项要求？"}), "CHOICE_IMAGE_STEM_NOT_DEPENDENT"),
    ],
)
def test_choice_validator_rejects_image_grounding_issues(mutator, expected):
    payload = _valid_image_payload()
    mutator(payload)

    result = ChoiceCandidateValidator().validate_candidate(payload)

    assert expected in _codes(result)


def test_choice_snapshot_adapter_class_is_available():
    assert ChoiceCandidateSnapshotAdapter


def test_paper_export_supports_text_and_image_ab_choices():
    image_bytes = BytesIO()
    from PIL import Image

    Image.new("RGB", (80, 60), (240, 240, 240)).save(image_bytes, format="PNG")
    paper = {
        "name": "二选一导出验证",
        "version_number": 1,
        "total_score": 4,
        "passing_score": 2,
        "status": "DRAFT",
        "questions": [
            {
                "score": 2,
                "section_name": "single_choice",
                "snapshot": {
                    **_valid_text_payload(),
                    "analysis": "依据标准文本。",
                },
            },
            {
                "score": 2,
                "section_name": "image_single_choice",
                "snapshot": {
                    **_valid_image_payload(),
                    "analysis": "依据图片和标准。",
                },
            },
        ],
    }

    content = build_paper_docx(
        paper,
        {},
        image_blobs={"documents/doc/assets/asset/raw.png": image_bytes.getvalue()},
    )
    document = WordDocument(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    inspection = inspect_exported_paper_docx(content)

    assert "A. 剪口无散口" in text
    assert "B. 边缘对齐一致" in text
    assert "答案：A" in text
    assert "答案：B" in text
    assert "解析：依据图片和标准。" in text
    assert len(document.inline_shapes) >= 1
    assert inspection["question_count"] == 2
