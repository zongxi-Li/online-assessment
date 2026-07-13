"""Question 服务 - AI 出题、质量门禁"""

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import gateway
from app.core.text_generation_modes import resolve_required_selection_count
from app.models.content import KnowledgePoint
from app.models.question import Question, QuestionGenerationTask, QuestionVersion


def parse_json_value(value: Any, default: Any):
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return default
    return default


async def get_current_question_version(db: AsyncSession, question: Question) -> QuestionVersion | None:
    result = await db.execute(
        select(QuestionVersion)
        .where(QuestionVersion.question_id == question.id)
        .order_by(QuestionVersion.version_number.desc())
    )
    return result.scalars().first()


async def get_question_options(db: AsyncSession, question: Question) -> list[dict[str, Any]]:
    version = await get_current_question_version(db, question)
    if version is None:
        return []
    return parse_json_value(version.options, [])


async def build_question_snapshot(db: AsyncSession, question: Question) -> dict[str, Any]:
    return {
        "id": question.id,
        "question_type": question.question_type,
        "stem": question.stem,
        "options": await get_question_options(db, question),
        "answer": question.answer,
        "analysis": question.analysis,
        "difficulty": question.difficulty,
        "required_selection_count": resolve_required_selection_count(
            question.question_type, question.required_selection_count
        ),
    }


async def run_generation_task_sync(db: AsyncSession, task_id: str, tenant_id: str, user_id: str):
    """同步执行 AI 出题任务（Mock 模式）"""
    result = await db.execute(select(QuestionGenerationTask).where(QuestionGenerationTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        return

    task.status = "PROCESSING"
    task.progress = 10
    task.stage = "preparing"
    task.started_at = datetime.now(timezone.utc)
    await db.flush()

    # 获取知识点名称
    try:
        kp_ids = json.loads(task.knowledge_point_ids or "[]")
    except Exception:
        kp_ids = []

    kp_names = []
    if kp_ids:
        kp_result = await db.execute(select(KnowledgePoint).where(KnowledgePoint.id.in_(kp_ids)))
        kps = kp_result.scalars().all()
        kp_names = [kp.name for kp in kps]

    if not kp_names:
        kp_names = ["基础知识", "核心概念", "应用方法"]

    task.progress = 30
    task.stage = "generating"
    await db.flush()

    # 确定难度
    avg_diff = (task.difficulty_min + task.difficulty_max) / 2
    if avg_diff < 0.4:
        difficulty = "easy"
    elif avg_diff < 0.7:
        difficulty = "medium"
    else:
        difficulty = "hard"

    # 调用 AI 网关生成题目
    generated = gateway.generate_questions(
        knowledge_points=kp_names,
        question_type=task.question_type,
        count=task.count,
        difficulty=difficulty,
    )

    task.progress = 60
    task.stage = "quality_check"
    task.generated_count = len(generated)
    task.model_used = "mock-gpt-4"
    task.prompt_version = "1.0.0"
    await db.flush()

    # 质量门禁 - 创建题目
    accepted = 0
    for q_data in generated:
        # 质量检查
        if not q_data.get("stem") or not q_data.get("answer"):
            continue

        question = Question(
            tenant_id=tenant_id,
            question_type=q_data["question_type"],
            stem=q_data["stem"],
            answer=json.dumps(q_data["answer"]),
            analysis=q_data.get("analysis"),
            difficulty=q_data.get("difficulty", 0.5),
            cognitive_level=q_data.get("cognitive_level"),
            score=1.0,
            status="draft",
            source="LEGACY_AI",
            source_task_id=task_id,
            knowledge_point_ids=json.dumps(kp_ids),
            quality_score=0.85,  # Mock 质量评分
            created_by=user_id,
        )
        db.add(question)
        await db.flush()

        # 创建版本
        version = QuestionVersion(
            tenant_id=tenant_id,
            question_id=question.id,
            version_number=1,
            question_type=q_data["question_type"],
            stem=q_data["stem"],
            options=json.dumps(q_data.get("options", [])),
            answer=json.dumps(q_data["answer"]),
            analysis=q_data.get("analysis"),
            difficulty=q_data.get("difficulty", 0.5),
            cognitive_level=q_data.get("cognitive_level"),
            score=1.0,
            created_by_model="mock-gpt-4",
            prompt_version="1.0.0",
        )
        db.add(version)
        accepted += 1

    task.progress = 100
    task.stage = "completed"
    task.status = "COMPLETED"
    task.accepted_count = accepted
    task.total_candidate_count = len(generated)
    task.passed_candidate_count = accepted
    task.failed_candidate_count = max(len(generated) - accepted, 0)
    task.finished_at = datetime.now(timezone.utc)
    task.tokens_used = accepted * 200  # Mock
    task.cost = accepted * 0.01  # Mock
    await db.flush()
