"""Legacy exam, paper, learning and grading entrypoint freeze tests."""

import pytest


async def _assert_tombstone(response, code: str):
    assert response.status_code == 410, response.text
    assert response.json()["detail"]["code"] == code


@pytest.mark.asyncio
async def test_legacy_paper_exam_learning_and_grading_routes_return_410(auth_client):
    await _assert_tombstone(
        await auth_client.post(
            "/api/paper-blueprints",
            json={"name": "旧蓝图", "total_score": 10, "duration_minutes": 30, "config": {}},
        ),
        "LEGACY_PAPER_FEATURE_DISABLED",
    )
    await _assert_tombstone(await auth_client.get("/api/paper-blueprints"), "LEGACY_PAPER_FEATURE_DISABLED")
    await _assert_tombstone(
        await auth_client.post("/api/papers/generate", json={"blueprint_id": "missing", "name": "旧试卷", "count": 1}),
        "LEGACY_PAPER_FEATURE_DISABLED",
    )
    await _assert_tombstone(await auth_client.get("/api/papers"), "LEGACY_PAPER_FEATURE_DISABLED")
    await _assert_tombstone(await auth_client.get("/api/papers/missing/preview"), "LEGACY_PAPER_FEATURE_DISABLED")
    await _assert_tombstone(await auth_client.post("/api/papers/missing/publish"), "LEGACY_PAPER_FEATURE_DISABLED")

    await _assert_tombstone(
        await auth_client.post("/api/exams", json={"paper_id": "missing", "name": "旧考试"}),
        "LEGACY_EXAM_FEATURE_DISABLED",
    )
    await _assert_tombstone(await auth_client.post("/api/exams/missing/publish"), "LEGACY_EXAM_FEATURE_DISABLED")
    await _assert_tombstone(await auth_client.get("/api/exams"), "LEGACY_EXAM_FEATURE_DISABLED")

    await _assert_tombstone(await auth_client.get("/api/grading-tasks"), "LEGACY_GRADING_FEATURE_DISABLED")
    await _assert_tombstone(
        await auth_client.post("/api/grading-tasks/missing/run-ai"),
        "LEGACY_GRADING_FEATURE_DISABLED",
    )
    await _assert_tombstone(
        await auth_client.post("/api/grading-results/missing/review", json={"score": 1, "comment": "x"}),
        "LEGACY_GRADING_FEATURE_DISABLED",
    )

    await _assert_tombstone(await auth_client.get("/api/me/wrong-questions"), "LEGACY_LEARNING_FEATURE_DISABLED")
    await _assert_tombstone(await auth_client.get("/api/me/learning-report"), "LEGACY_LEARNING_FEATURE_DISABLED")
    await _assert_tombstone(await auth_client.get("/api/me/recommendations"), "LEGACY_LEARNING_FEATURE_DISABLED")
    await _assert_tombstone(
        await auth_client.get("/api/me/practice/questions?count=1"),
        "LEGACY_LEARNING_FEATURE_DISABLED",
    )
    await _assert_tombstone(
        await auth_client.post("/api/me/practice/submit", json={"question_id": "missing", "answer": {}}),
        "LEGACY_LEARNING_FEATURE_DISABLED",
    )
