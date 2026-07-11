import json

import pytest
from sqlalchemy import select

from app.database import async_session_factory
from app.models.operations import PaperQuestion
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionVersion,
)
from app.services.candidate_review_publish_service import compute_candidate_content_hash
from app.services.question_text_normalization import normalize_public_question_stem
from tests.test_phase4_review_publish_coverage import _add_point, _create_task, _generate


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("根据知识块，检验工序包含哪些内容？", "检验工序包含哪些内容？"),
        ("基于上述资料：围底前后角位的要求是什么？", "围底前后角位的要求是什么？"),
        ("请根据所给材料中的要求，暗线接驳应满足什么标准？", "暗线接驳应满足什么标准？"),
        ("外观检验中，缝位应满足什么要求？", "外观检验中，缝位应满足什么要求？"),
    ],
)
def test_normalize_public_question_stem(source, expected):
    assert normalize_public_question_stem(source) == expected


@pytest.mark.asyncio
async def test_approve_normalizes_internal_source_wording(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"])
    candidate_data = await _generate(auth_client, task["id"], [point_id])
    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_data["id"])
        candidate.stem = "根据知识块，检验工序包含哪些内容？"
        candidate.content_hash = compute_candidate_content_hash(candidate)
        candidate.validated_content_hash = candidate.content_hash
        await session.commit()

    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate_data['id']}/approve",
        json={"comment": "wording cleanup", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["stem"] == "检验工序包含哪些内容？"


@pytest.mark.asyncio
async def test_normalize_task_stems_syncs_formal_versions_and_paper_snapshots(auth_client):
    task = await _create_task(auth_client)
    point_id = await _add_point(task["id"])
    candidate_data = await _generate(auth_client, task["id"], [point_id])
    approved = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate_data['id']}/approve",
        json={"comment": "publish for normalization", "allowPossibleDuplicate": True},
    )
    assert approved.status_code == 200, approved.text
    publish_response = await auth_client.post(
        f"/api/question-generation-tasks/{task['id']}/candidates/{candidate_data['id']}/publish"
    )
    assert publish_response.status_code == 200, publish_response.text
    published = publish_response.json()["data"]
    task_id = task["id"]
    question_id = published["questionId"]
    version_id = published["questionVersionId"]
    workshop_id = task["workshop_id"]

    paper = await auth_client.post(
        "/api/paper-versions",
        json={
            "workshop_id": workshop_id,
            "name": "Stem normalization paper",
            "passing_score": 1,
            "duration_minutes": 30,
            "questions": [
                {"question_id": question_id, "sort_order": 1, "score": 2, "section_name": "single_choice"}
            ],
        },
    )
    assert paper.status_code == 200, paper.text

    legacy_stem = "根据知识块，检验工序包含哪些内容？"
    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_data["id"])
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        paper_question = await session.scalar(select(PaperQuestion).where(PaperQuestion.question_id == question_id))
        candidate.stem = legacy_stem
        question.stem = legacy_stem
        version.stem = legacy_stem
        snapshot = json.loads(paper_question.question_snapshot)
        snapshot["stem"] = legacy_stem
        paper_question.question_snapshot = json.dumps(snapshot, ensure_ascii=False)
        await session.commit()

    normalized = await auth_client.post(f"/api/question-generation-tasks/{task_id}/normalize-question-stems")
    assert normalized.status_code == 200, normalized.text
    assert normalized.json()["data"] == {
        "normalizedCandidateCount": 1,
        "normalizedQuestionCount": 1,
        "normalizedVersionCount": 1,
        "normalizedPaperSnapshotCount": 1,
    }

    async with async_session_factory() as session:
        candidate = await session.get(GeneratedQuestionCandidate, candidate_data["id"])
        question = await session.get(Question, question_id)
        version = await session.get(QuestionVersion, version_id)
        paper_question = await session.scalar(select(PaperQuestion).where(PaperQuestion.question_id == question_id))
        assert candidate.stem == "检验工序包含哪些内容？"
        assert question.stem == candidate.stem
        assert version.stem == candidate.stem
        assert json.loads(paper_question.question_snapshot)["stem"] == candidate.stem
