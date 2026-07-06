import json
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.database import async_session_factory
from app.models.document_image import QuestionCandidateMediaLink
from app.models.question import GeneratedQuestionCandidate, Question
from app.services.image_candidate_service import ImageQuestionHardValidator


def _png_bytes() -> bytes:
    image = Image.new("RGB", (420, 260), (235, 240, 245))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


async def _create_workshop(auth_client) -> str:
    suffix = uuid4().hex[:8]
    response = await auth_client.post("/api/workshops", json={"name": f"Image Candidate {suffix}", "code": f"IC-{suffix}"})
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


def _valid_payload() -> dict:
    return {
        "question_type": "image_single_choice",
        "stem": "根据图片，图中标注或展示的质检位置最应按哪一项要求进行确认？",
        "options": [
            {"key": "A", "text": "剪口边缘无散口"},
            {"key": "B", "text": "相邻缝位外观平整"},
        ],
        "answer": "A",
        "analysis": "图片可见剪口位置，标准要求剪口边缘无散口。",
        "visual_evidence": "图片展示A28产品剪口部位，边缘连续，无明显散口。",
        "standard_evidence": "剪口边缘无散口，边位平整。",
    }


def _codes(result: dict) -> set[str]:
    return {issue["code"] for issue in result["issues"]}


@pytest.mark.parametrize(
    ("mutator", "expected_code"),
    [
        (lambda p: p.update({"stem": "剪口边缘应满足什么要求？"}), "REJECTED_NOT_IMAGE_DEPENDENT"),
        (lambda p: p.update({"visual_evidence": ""}), "REJECTED_NO_VISUAL_GROUNDING"),
        (lambda p: p.update({"standard_evidence": ""}), "REJECTED_NO_STANDARD_EVIDENCE"),
        (lambda p: p.update({"options": p["options"] + [{"key": "C", "text": "表面无明显污渍"}]}), "REJECTED_OPTION_COUNT_INVALID"),
        (lambda p: p["options"][0].update({"text": "手带眼转缝位一圈不跳针无线头包边不暴口边位平整", "content": "手带眼转缝位一圈不跳针无线头包边不暴口边位平整"}), "REJECTED_OPTION_TOO_LONG"),
        (lambda p: p["options"][0].update({"text": "1.剪口边缘无散口", "content": "1.剪口边缘无散口"}), "REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE"),
        (lambda p: p["options"][0].update({"text": "剪口无散口，边位平整，无线头，不空边", "content": "剪口无散口，边位平整，无线头，不空边"}), "REJECTED_OPTION_TOO_MANY_CLAUSES"),
        (lambda p: p["options"][0].update({"text": "目视内观无 脏污", "content": "目视内观无 脏污"}), "REJECTED_OPTION_OCR_NOISE"),
        (lambda p: p["options"][1].update({"text": "允许散口", "content": "允许散口"}), "REJECTED_WEAK_DISTRACTORS"),
        (lambda p: p.update({"stem": "根据图片，剪口边缘无散口的位置应检查哪项？"}), "REJECTED_ANSWER_LEAKED"),
        (lambda p: p.update({"stem": "根据图片，A28产品剪口部位散口复核应满足什么要求？"}), "REJECTED_FAKE_IMAGE_QUESTION"),
    ],
)
def test_image_question_hard_validator_rejects_invalid_payloads(mutator, expected_code):
    payload = _valid_payload()
    mutator(payload)

    result = ImageQuestionHardValidator().validate(payload, media_asset_id="asset-1")

    assert expected_code in _codes(result)
    assert result["passed"] is False


def test_image_question_hard_validator_rejects_missing_media_asset():
    result = ImageQuestionHardValidator().validate(_valid_payload(), media_asset_id=None)

    assert "REJECTED_NO_IMAGE_BOUND" in _codes(result)
    assert result["passed"] is False


def test_image_question_hard_validator_accepts_valid_payload():
    result = ImageQuestionHardValidator().validate(_valid_payload(), media_asset_id="asset-1")

    assert result["passed"] is True
    assert result["issues"] == []


@pytest.mark.asyncio
async def test_image_candidate_generation_uploads_asset_and_stays_isolated(auth_client):
    workshop_id = await _create_workshop(auth_client)
    before_questions = (await auth_client.get("/api/questions")).json()["data"]["total"]

    upload = await auth_client.post(
        "/api/media-assets/upload",
        data={
            "workshop_id": workshop_id,
            "visual_summary": "图片展示A28产品剪口部位，边缘连续，无明显散口。",
        },
        files={"file": ("cut.png", _png_bytes(), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    asset = upload.json()["data"]
    assert asset["mediaAssetId"]
    assert asset["url"].startswith("memory://")

    summary = await auth_client.put(
        f"/api/media-assets/{asset['mediaAssetId']}/visual-summary",
        json={"visualSummary": "图片展示A28产品剪口部位，边缘连续，无明显散口。"},
    )
    assert summary.status_code == 200, summary.text

    generated = await auth_client.post(
        "/api/question-candidates/generate/image",
        json={
            "mediaAssetId": asset["mediaAssetId"],
            "standardText": "剪口边缘无散口，边位平整。",
            "visualSummary": "图片展示A28产品剪口部位，边缘连续，无明显散口。",
            "count": 1,
            "difficulty": "MEDIUM",
            "workshopId": workshop_id,
        },
    )
    assert generated.status_code == 200, generated.text
    candidate = generated.json()["data"]["candidates"][0]
    assert candidate["question_type"] == "image_single_choice"
    assert candidate["status"] == "PENDING_REVIEW"
    assert candidate["validation_status"] == "PASSED"
    assert len(candidate["options"]) == 2
    assert {item["key"] for item in candidate["options"]} == {"A", "B"}
    assert len(candidate["correct_answers"]) == 1
    assert set(candidate["correct_answers"]) <= {"A", "B"}
    assert candidate["mediaLinks"][0]["mediaAssetId"] == asset["mediaAssetId"]
    assert candidate["mediaLinks"][0]["imageUrl"].startswith("memory://")
    assert candidate["mediaLinks"][0]["visualEvidence"]
    assert candidate["mediaLinks"][0]["standardEvidence"]

    async with async_session_factory() as session:
        candidate_count = await session.scalar(select(func.count()).select_from(GeneratedQuestionCandidate))
        link_count = await session.scalar(select(func.count()).select_from(QuestionCandidateMediaLink))
        question_count = await session.scalar(select(func.count()).select_from(Question))
        stored = await session.scalar(select(GeneratedQuestionCandidate))
        assert json.loads(stored.correct_answers)[0] == candidate["correct_answers"][0]
    assert candidate_count == 1
    assert link_count == 1
    assert question_count == before_questions

    task_id = candidate["generation_task_id"]
    listing = await auth_client.get(f"/api/question-generation-tasks/{task_id}/candidates")
    assert listing.status_code == 200, listing.text
    listed = listing.json()["data"]["items"][0]
    assert listed["mediaLinks"][0]["mediaAssetId"] == asset["mediaAssetId"]

    detail = await auth_client.get(f"/api/question-generation-tasks/{task_id}/candidates/{candidate['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["mediaLinks"][0]["standardEvidence"] == "剪口边缘无散口，边位平整"


@pytest.mark.asyncio
async def test_image_candidate_generation_requires_visual_summary_when_vision_unavailable(auth_client):
    workshop_id = await _create_workshop(auth_client)
    upload = await auth_client.post(
        "/api/media-assets/upload",
        data={"workshop_id": workshop_id},
        files={"file": ("cut.png", _png_bytes(), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    asset = upload.json()["data"]

    generated = await auth_client.post(
        "/api/question-candidates/generate/image",
        json={
            "mediaAssetId": asset["mediaAssetId"],
            "standardText": "剪口边缘无散口，边位平整。",
            "count": 1,
            "difficulty": "MEDIUM",
            "workshopId": workshop_id,
        },
    )

    assert generated.status_code == 422
    assert "视觉描述" in generated.text
