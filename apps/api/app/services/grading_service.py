"""Grading 服务 - 自动阅卷、主观题 AI 评分"""

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import gateway
from app.models.exam import Exam, ExamAnswer, ExamAttempt
from app.models.grading import GradingTask, Submission
from app.models.paper import PaperItem
from app.models.question import Question


def grade_objective(question_type: str, correct_answer: str, student_answer: str) -> tuple[bool, float]:
    """客观题评分 - 确定性规则"""
    try:
        correct = json.loads(correct_answer) if isinstance(correct_answer, str) else correct_answer
        student = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
    except (json.JSONDecodeError, TypeError):
        return False, 0.0

    if question_type == "single_choice":
        correct_keys = correct.get("selected_keys", [])
        student_keys = student.get("selected_keys", []) if isinstance(student, dict) else student
        is_correct = set(correct_keys) == set(student_keys) if student_keys else False
        return is_correct, 1.0 if is_correct else 0.0

    elif question_type == "multiple_choice":
        correct_keys = set(correct.get("selected_keys", []))
        student_keys = set(student.get("selected_keys", []) if isinstance(student, dict) else student)
        if correct_keys == student_keys:
            return True, 1.0
        elif student_keys and student_keys.issubset(correct_keys):
            # 漏选得部分分
            return False, len(student_keys) / len(correct_keys) * 0.5
        return False, 0.0

    elif question_type == "true_false":
        correct_val = correct.get("value", None)
        student_val = student.get("value", None) if isinstance(student, dict) else student
        is_correct = correct_val == student_val
        return is_correct, 1.0 if is_correct else 0.0

    elif question_type == "fill_blank":
        correct_blanks = correct.get("blanks", [])
        student_blanks = student.get("blanks", []) if isinstance(student, dict) else student
        if len(correct_blanks) == 0:
            return False, 0.0
        correct_count = sum(
            1
            for i, cb in enumerate(correct_blanks)
            if i < len(student_blanks) and student_blanks[i].strip().lower() == cb.strip().lower()
        )
        ratio = correct_count / len(correct_blanks)
        return ratio == 1.0, ratio

    return False, 0.0


async def grade_submission_sync(db: AsyncSession, attempt_id: str, tenant_id: str):
    """对提交进行阅卷"""
    attempt_result = await db.execute(select(ExamAttempt).where(ExamAttempt.id == attempt_id))
    attempt = attempt_result.scalar_one_or_none()
    if attempt is None:
        return

    exam_result = await db.execute(select(Exam).where(Exam.id == attempt.exam_id))
    exam = exam_result.scalar_one()

    attempt.grading_status = "objective_grading"
    await db.flush()

    # 获取所有答题
    answers_result = await db.execute(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt_id))
    answers = answers_result.scalars().all()

    # 获取试卷题目
    items_result = await db.execute(select(PaperItem).where(PaperItem.paper_id == exam.paper_id))
    items = {i.id: i for i in items_result.scalars().all()}

    objective_score = 0.0
    subjective_score = 0.0
    max_objective = 0.0
    max_subjective = 0.0
    subjective_tasks = []

    for answer in answers:
        item = items.get(answer.paper_item_id)
        if item is None:
            continue
        try:
            snapshot = json.loads(item.question_snapshot or "{}")
        except Exception:
            snapshot = {}

        q_type = snapshot.get("question_type", "single_choice")
        correct_answer = snapshot.get("answer", "{}")
        max_score = item.score

        if q_type in ("single_choice", "multiple_choice", "true_false", "fill_blank"):
            # 客观题 - 确定性评分
            is_correct, ratio = grade_objective(q_type, correct_answer, answer.answer)
            score = max_score * ratio
            answer.is_correct = is_correct
            answer.score = score
            objective_score += score
            max_objective += max_score

            # 创建阅卷记录
            gt = GradingTask(
                tenant_id=tenant_id,
                exam_id=attempt.exam_id,
                attempt_id=attempt_id,
                paper_item_id=item.id,
                question_id=answer.question_id,
                question_type=q_type,
                student_answer=answer.answer,
                correct_answer=json.dumps(correct_answer),
                max_score=max_score,
                status="completed",
                score=score,
                grade_source="rule",
                confidence=1.0,
            )
            db.add(gt)
        else:
            # 主观题 - AI 评分
            max_subjective += max_score
            gt = GradingTask(
                tenant_id=tenant_id,
                exam_id=attempt.exam_id,
                attempt_id=attempt_id,
                paper_item_id=item.id,
                question_id=answer.question_id,
                question_type=q_type,
                student_answer=answer.answer,
                correct_answer=json.dumps(correct_answer),
                max_score=max_score,
                status="pending",
                grade_source="ai",
            )
            db.add(gt)
            await db.flush()
            subjective_tasks.append(gt.id)

    # AI 评分主观题
    for gt_id in subjective_tasks:
        await run_ai_grade_sync(db, gt_id, tenant_id)
        # 重新获取
        gt_result = await db.execute(select(GradingTask).where(GradingTask.id == gt_id))
        gt = gt_result.scalar_one_or_none()
        if gt and gt.score is not None:
            subjective_score += gt.score

    # 更新尝试
    attempt.objective_score = objective_score
    attempt.subjective_score = subjective_score
    attempt.total_score = objective_score + subjective_score
    attempt.grading_status = "completed"

    # 创建提交记录
    submission = Submission(
        tenant_id=tenant_id,
        exam_id=attempt.exam_id,
        attempt_id=attempt_id,
        user_id=attempt.user_id,
        status="graded",
        total_score=attempt.total_score,
        max_score=max_objective + max_subjective,
        objective_score=objective_score,
        subjective_score=subjective_score,
        is_passed=attempt.total_score >= exam.passing_score if attempt.total_score else None,
        grading_summary=json.dumps(
            {
                "objective": {"score": objective_score, "max": max_objective},
                "subjective": {"score": subjective_score, "max": max_subjective},
            }
        ),
    )
    db.add(submission)
    await db.flush()

    # 更新错题本
    await update_wrong_questions(db, attempt_id, attempt.user_id, tenant_id)


async def run_ai_grade_sync(db: AsyncSession, task_id: str, tenant_id: str):
    """AI 主观题评分"""
    result = await db.execute(select(GradingTask).where(GradingTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        return

    task.status = "ai_grading"
    await db.flush()

    # 调用 AI 评分
    question_data = {
        "question_type": task.question_type,
        "stem": "",
        "answer": task.correct_answer,
    }
    grading_result = gateway.grade_subjective(
        question=question_data,
        student_answer=task.student_answer,
        max_score=task.max_score,
    )

    task.score = grading_result["score"]
    task.confidence = grading_result["confidence"]
    task.ai_feedback = grading_result["feedback"]
    task.grade_source = "ai"
    task.model_used = "mock-gpt-4"
    task.status = "ai_graded"

    # 低置信度转人工复核
    if grading_result["confidence"] < 0.8:
        task.status = "reviewing"

    await db.flush()


async def update_wrong_questions(db: AsyncSession, attempt_id: str, user_id: str, tenant_id: str):
    """更新错题本"""
    answers_result = await db.execute(
        select(ExamAnswer).where(ExamAnswer.attempt_id == attempt_id, ExamAnswer.is_correct.is_(False))
    )
    wrong_answers = answers_result.scalars().all()

    for ans in wrong_answers:
        # 检查是否已有错题记录
        existing = await db.execute(
            select(__import__("app.models.learning", fromlist=["WrongQuestion"]).WrongQuestion).where(
                __import__("app.models.learning", fromlist=["WrongQuestion"]).WrongQuestion.user_id == user_id,
                __import__("app.models.learning", fromlist=["WrongQuestion"]).WrongQuestion.question_id
                == ans.question_id,
            )
        )
        wq = existing.scalar_one_or_none()
        if wq:
            wq.wrong_count += 1
            wq.last_wrong_at = datetime.now(timezone.utc)
            wq.is_mastered = False
        else:
            from app.models.learning import WrongQuestion

            wq = WrongQuestion(
                tenant_id=tenant_id,
                user_id=user_id,
                question_id=ans.question_id,
                wrong_answer=ans.answer,
                correct_answer="",
                wrong_count=1,
                last_wrong_at=datetime.now(timezone.utc),
                source="exam",
            )
            db.add(wq)
    await db.flush()


async def grade_practice_sync(db: AsyncSession, data: dict, user_id: str, tenant_id: str) -> dict:
    """练习即时判题"""
    question_id = data.get("question_id")
    answer = data.get("answer", "")

    q_result = await db.execute(select(Question).where(Question.id == question_id))
    q = q_result.scalar_one_or_none()
    if q is None:
        return {"error": "题目不存在"}

    is_correct, ratio = grade_objective(
        q.question_type, q.answer, json.dumps(answer) if isinstance(answer, dict) else answer
    )

    # 记录学习事件
    from app.models.learning import LearningEvent

    event = LearningEvent(
        tenant_id=tenant_id,
        user_id=user_id,
        event_type="question_answer",
        question_id=question_id,
        is_correct=is_correct,
        spent_seconds=data.get("spent_seconds", 0),
        event_data=json.dumps({"answer": answer}),
    )
    db.add(event)

    # 错题加入错题本
    if not is_correct:
        from app.models.learning import WrongQuestion

        existing = await db.execute(
            select(WrongQuestion).where(
                WrongQuestion.user_id == user_id,
                WrongQuestion.question_id == question_id,
            )
        )
        wq = existing.scalar_one_or_none()
        if wq:
            wq.wrong_count += 1
            wq.last_wrong_at = datetime.now(timezone.utc)
            wq.is_mastered = False
        else:
            wq = WrongQuestion(
                tenant_id=tenant_id,
                user_id=user_id,
                question_id=question_id,
                wrong_answer=json.dumps(answer),
                correct_answer=q.answer,
                wrong_count=1,
                last_wrong_at=datetime.now(timezone.utc),
                source="practice",
            )
            db.add(wq)

    # AI 讲解（如果请求了）
    explanation = None
    if data.get("request_explanation"):
        q_data = {
            "question_type": q.question_type,
            "stem": q.stem,
            "answer": q.answer,
        }
        explanation = gateway.explain_question(q_data)

    await db.flush()
    return {
        "is_correct": is_correct,
        "score_ratio": ratio,
        "correct_answer": q.answer,
        "analysis": q.analysis,
        "explanation": explanation,
    }
