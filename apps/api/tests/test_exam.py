"""考试与阅卷流程测试"""

import json

import pytest


async def _setup_exam(auth_client):
    """创建完整考试环境"""
    # 1. 创建题目
    questions = []
    for i in range(5):
        resp = await auth_client.post(
            "/api/questions",
            json={
                "question_type": "single_choice",
                "stem": f"考试测试题 {i + 1}",
                "options": [
                    {"key": "A", "text": "正确选项"},
                    {"key": "B", "text": "干扰项"},
                ],
                "answer": json.dumps({"selected_keys": ["A"]}),
                "analysis": "分析",
                "difficulty": 0.3,
                "score": 2.0,
            },
        )
        qid = resp.json()["data"]["id"]
        await auth_client.post(f"/api/questions/{qid}/submit-review")
        await auth_client.post(f"/api/questions/{qid}/approve", json={"decision": "approved", "comment": "ok"})
        questions.append(qid)

    # 2. 创建试卷蓝图
    bp_resp = await auth_client.post(
        "/api/paper-blueprints",
        json={
            "name": "测试蓝图",
            "total_score": 10.0,
            "duration_minutes": 60,
            "config": {"sections": [{"name": "单选", "question_type": "single_choice", "count": 5, "score_per": 2}]},
        },
    )
    bp_id = bp_resp.json()["data"]["id"]

    # 3. 生成试卷
    paper_resp = await auth_client.post(
        "/api/papers/generate",
        json={"blueprint_id": bp_id, "name": "测试试卷", "count": 1},
    )
    paper_id = paper_resp.json()["data"][0]["id"]

    # 4. 创建考试
    exam_resp = await auth_client.post(
        "/api/exams",
        json={
            "paper_id": paper_id,
            "name": "单元测试",
            "duration_minutes": 60,
            "passing_score": 60.0,
            "is_timed": True,
        },
    )
    exam_id = exam_resp.json()["data"]["id"]

    # 5. 发布考试
    await auth_client.post(f"/api/exams/{exam_id}/publish")

    return exam_id, paper_id, questions


@pytest.mark.asyncio
async def test_create_exam(auth_client):
    """创建考试"""
    exam_id, _, _ = await _setup_exam(auth_client)
    assert exam_id is not None


@pytest.mark.asyncio
async def test_exam_flow(auth_client):
    """完整考试流程"""
    exam_id, paper_id, questions = await _setup_exam(auth_client)

    # 列出可参加的考试
    resp = await auth_client.get("/api/me/exams")
    assert resp.status_code == 200
    assert len(resp.json()["data"]) >= 1

    # 创建考试尝试
    resp = await auth_client.post(f"/api/exams/{exam_id}/attempts")
    assert resp.status_code == 200, resp.text
    attempt_id = resp.json()["data"]["id"]

    # 获取尝试详情
    resp = await auth_client.get(f"/api/attempts/{attempt_id}")
    assert resp.status_code == 200
    attempt_data = resp.json()["data"]
    assert len(attempt_data["questions"]) == 5
    assert attempt_data["questions"][0]["question"]["options"][0]["key"] == "A"

    # 保存答案
    for q in attempt_data["questions"]:
        resp = await auth_client.put(
            f"/api/attempts/{attempt_id}/answers/{q['item_id']}",
            json={
                "answer": {"selected_keys": ["A"]},
            },
        )
        assert resp.status_code == 200, resp.text

    # 提交考试
    resp = await auth_client.post(f"/api/attempts/{attempt_id}/submit", json={})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["status"] == "submitted"


@pytest.mark.asyncio
async def test_practice(auth_client):
    """练习模式"""
    # 创建题目
    resp = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "single_choice",
            "stem": "练习题",
            "answer": json.dumps({"selected_keys": ["A"]}),
            "analysis": "分析",
            "difficulty": 0.3,
        },
    )
    qid = resp.json()["data"]["id"]
    await auth_client.post(f"/api/questions/{qid}/submit-review")
    await auth_client.post(f"/api/questions/{qid}/approve", json={"decision": "approved", "comment": "ok"})

    # 获取练习题
    resp = await auth_client.get("/api/me/practice/questions?count=1")
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) >= 1

    # 提交练习
    resp = await auth_client.post(
        "/api/me/practice/submit",
        json={
            "question_id": items[0]["id"],
            "answer": {"selected_keys": ["A"]},
            "spent_seconds": 30,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["is_correct"] is True
