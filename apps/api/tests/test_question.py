"""题库与出题流程测试"""

import pytest


@pytest.mark.asyncio
async def test_create_question(auth_client):
    """创建题目"""
    resp = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "single_choice",
            "stem": "测试题目：1+1等于几？",
            "options": [
                {"key": "A", "text": "2"},
                {"key": "B", "text": "3"},
            ],
            "answer": '{"selected_keys": ["A"]}',
            "analysis": "1+1=2",
            "difficulty": 0.2,
            "cognitive_level": "remember",
            "score": 2.0,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["stem"] == "测试题目：1+1等于几？"
    assert data["status"] == "draft"
    assert data["options"][0]["text"] == "2"

    detail = await auth_client.get(f"/api/questions/{data['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["options"][1]["key"] == "B"


@pytest.mark.asyncio
async def test_list_questions(auth_client):
    """列出题目"""
    # 先创建
    await auth_client.post(
        "/api/questions",
        json={
            "question_type": "true_false",
            "stem": "地球是圆的",
            "answer": '{"value": true}',
            "analysis": "地球近似球体",
            "difficulty": 0.1,
        },
    )
    resp = await auth_client.get("/api/questions")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_training_question_filter_excludes_legacy_questions(auth_client):
    """生产培训题库不展示没有车间归属的旧题。"""
    await auth_client.post(
        "/api/questions",
        json={
            "question_type": "true_false",
            "stem": "旧通用题",
            "answer": '{"value": true}',
        },
    )
    workshop = await auth_client.post("/api/workshops", json={"name": "装配车间", "code": "ASSEMBLY-Q"})
    workshop_id = workshop.json()["data"]["id"]
    created = await auth_client.post(
        "/api/questions",
        json={
            "workshop_id": workshop_id,
            "question_type": "fill_blank",
            "stem": "扭矩扳手使用前应检查______。",
            "answer": '{"blanks": ["校准状态"]}',
            "accepted_answers": ["校准", "校准状态"],
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["data"]["workshop_id"] == workshop_id
    assert created.json()["data"]["accepted_answers"] == ["校准", "校准状态"]

    response = await auth_client.get("/api/questions", params={"training_only": True})
    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["stem"] == "扭矩扳手使用前应检查______。"


@pytest.mark.asyncio
async def test_submit_for_review(auth_client):
    """提交审核"""
    create = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "single_choice",
            "stem": "审核测试题",
            "answer": '{"selected_keys": ["B"]}',
            "analysis": "测试",
            "difficulty": 0.5,
        },
    )
    qid = create.json()["data"]["id"]

    resp = await auth_client.post(f"/api/questions/{qid}/submit-review")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["status"] == "pending_review"


@pytest.mark.asyncio
async def test_approve_question(auth_client):
    """审核通过"""
    create = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "single_choice",
            "stem": "审核通过测试",
            "options": [{"key": "A", "text": "通过"}],
            "answer": '{"selected_keys": ["A"]}',
            "analysis": "测试",
            "difficulty": 0.5,
        },
    )
    qid = create.json()["data"]["id"]
    await auth_client.post(f"/api/questions/{qid}/submit-review")
    resp = await auth_client.post(
        f"/api/questions/{qid}/approve",
        json={"decision": "approved", "comment": "通过"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["status"] == "published"


@pytest.mark.asyncio
async def test_ai_generation_task(auth_client):
    """AI 出题任务只创建待处理任务，不直接生成正式题。"""
    before = await auth_client.get("/api/questions")
    before_total = before.json()["data"]["total"]
    resp = await auth_client.post(
        "/api/question-generation-tasks",
        json={
            "metadata": {"source": "phase1-test"},
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["status"] == "PENDING"
    assert data["total_candidate_count"] == 0
    assert data["passed_candidate_count"] == 0
    assert data["failed_candidate_count"] == 0

    after = await auth_client.get("/api/questions")
    assert after.json()["data"]["total"] == before_total


@pytest.mark.asyncio
async def test_publish_question(auth_client):
    """发布题目"""
    create = await auth_client.post(
        "/api/questions",
        json={
            "question_type": "true_false",
            "stem": "发布测试",
            "answer": '{"value": true}',
            "analysis": "测试",
            "difficulty": 0.3,
        },
    )
    qid = create.json()["data"]["id"]
    await auth_client.post(f"/api/questions/{qid}/submit-review")
    await auth_client.post(f"/api/questions/{qid}/approve", json={"decision": "approved", "comment": "ok"})
    resp = await auth_client.post(f"/api/questions/{qid}/publish")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "published"
