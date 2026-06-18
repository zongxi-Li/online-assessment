"""Learning 服务 - 学习报告、推荐"""

import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import gateway
from app.models.content import KnowledgePoint
from app.models.grading import Submission
from app.models.learning import (
    LearningEvent,
    LearningReport,
    Recommendation,
    WrongQuestion,
)
from app.models.question import Question


async def generate_report_sync(db: AsyncSession, user_id: str, tenant_id: str) -> dict:
    """生成个人学习报告"""
    # 考试统计
    submissions = await db.execute(
        select(Submission).where(Submission.user_id == user_id, Submission.status == "published")
    )
    subs = submissions.scalars().all()
    total_exams = len(subs)
    scores = [s.total_score for s in subs if s.total_score is not None]
    avg_score = sum(scores) / len(scores) if scores else 0

    # 练习统计
    practice_events = await db.execute(
        select(LearningEvent).where(
            LearningEvent.user_id == user_id,
            LearningEvent.event_type == "question_answer",
        )
    )
    practices = practice_events.scalars().all()
    total_practice = len(practices)
    correct_practice = sum(1 for p in practices if p.is_correct)
    practice_rate = correct_practice / total_practice if total_practice > 0 else 0

    # 错题统计
    wrong_result = await db.execute(
        select(func.count()).select_from(
            select(WrongQuestion)
            .where(
                WrongQuestion.user_id == user_id,
                WrongQuestion.is_mastered.is_(False),
            )
            .subquery()
        )
    )
    wrong_count = wrong_result.scalar()

    # 薄弱知识点
    wrong_questions = await db.execute(
        select(WrongQuestion)
        .where(
            WrongQuestion.user_id == user_id,
            WrongQuestion.is_mastered.is_(False),
        )
        .limit(10)
    )
    wrongs = wrong_questions.scalars().all()
    weak_kp_ids = set()
    for w in wrongs:
        try:
            kp_ids = json.loads(w.knowledge_point_ids or "[]")
            weak_kp_ids.update(kp_ids)
        except Exception:
            pass

    weak_points = []
    if weak_kp_ids:
        kp_result = await db.execute(select(KnowledgePoint).where(KnowledgePoint.id.in_(list(weak_kp_ids))))
        for kp in kp_result.scalars().all():
            weak_points.append({"id": kp.id, "name": kp.name})

    # AI 生成报告摘要
    report_summary = gateway.generate_report_summary(
        {
            "avg_score": avg_score,
            "total_exams": total_exams,
            "weak_points": [p["name"] for p in weak_points],
        }
    )

    report_data = {
        "total_exams": total_exams,
        "avg_score": round(avg_score, 1),
        "total_practice": total_practice,
        "practice_correct_rate": round(practice_rate, 2),
        "wrong_count": wrong_count,
        "weak_points": weak_points,
        "strong_points": [],
        "summary": report_summary,
        "charts_data": {
            "score_trend": scores[-10:] if scores else [],
            "practice_distribution": {
                "correct": correct_practice,
                "wrong": total_practice - correct_practice,
            },
        },
    }

    # 保存报告
    report = LearningReport(
        tenant_id=tenant_id,
        user_id=user_id,
        report_type="personal",
        total_exams=total_exams,
        avg_score=avg_score,
        total_practice=total_practice,
        practice_correct_rate=practice_rate,
        weak_points=json.dumps(weak_points),
        summary=report_summary,
        charts_data=json.dumps(report_data["charts_data"]),
    )
    db.add(report)
    await db.flush()
    return report_data


async def generate_class_report_sync(db: AsyncSession, class_id: str, tenant_id: str) -> dict:
    """生成班级报告"""
    from app.models.identity import ClassMember

    members = await db.execute(
        select(ClassMember).where(ClassMember.class_id == class_id, ClassMember.role == "student")
    )
    students = members.scalars().all()

    student_reports = []
    all_scores = []
    for s in students:
        subs = await db.execute(
            select(Submission).where(Submission.user_id == s.user_id, Submission.status == "published")
        )
        student_subs = subs.scalars().all()
        scores = [sub.total_score for sub in student_subs if sub.total_score is not None]
        avg = sum(scores) / len(scores) if scores else 0
        all_scores.extend(scores)
        student_reports.append(
            {
                "user_id": s.user_id,
                "exam_count": len(student_subs),
                "avg_score": round(avg, 1),
            }
        )

    class_avg = sum(all_scores) / len(all_scores) if all_scores else 0
    return {
        "class_id": class_id,
        "student_count": len(students),
        "class_avg_score": round(class_avg, 1),
        "students": student_reports,
    }


async def generate_recommendations_sync(db: AsyncSession, user_id: str, tenant_id: str) -> list[dict]:
    """生成推荐练习"""
    # 获取错题中的知识点
    wrong_result = await db.execute(
        select(WrongQuestion)
        .where(
            WrongQuestion.user_id == user_id,
            WrongQuestion.is_mastered.is_(False),
        )
        .limit(20)
    )
    wrongs = wrong_result.scalars().all()

    # 按知识点分组
    kp_wrong_count = {}
    wrong_question_ids = []
    for w in wrongs:
        wrong_question_ids.append(w.question_id)
        try:
            kp_ids = json.loads(w.knowledge_point_ids or "[]")
            for kp_id in kp_ids:
                kp_wrong_count[kp_id] = kp_wrong_count.get(kp_id, 0) + 1
        except Exception:
            pass

    recommendations = []

    # 推荐一：错题复习
    if wrong_question_ids:
        rec = Recommendation(
            tenant_id=tenant_id,
            user_id=user_id,
            recommendation_type="wrong_review",
            question_ids=json.dumps(wrong_question_ids[:10]),
            reason="您有未掌握的错题，建议优先复习",
            priority=10,
        )
        db.add(rec)
        recommendations.append(
            {
                "type": "wrong_review",
                "question_ids": wrong_question_ids[:10],
                "reason": "您有未掌握的错题，建议优先复习",
                "priority": 10,
            }
        )

    # 推荐二：薄弱知识点专项
    if kp_wrong_count:
        sorted_kps = sorted(kp_wrong_count.items(), key=lambda x: x[1], reverse=True)
        top_kp_ids = [kp[0] for kp in sorted_kps[:3]]
        # 找相关题目
        for kp_id in top_kp_ids:
            q_result = await db.execute(
                select(Question)
                .where(
                    Question.tenant_id == tenant_id,
                    Question.status == "published",
                )
                .limit(5)
            )
            qs = q_result.scalars().all()
            q_ids = [q.id for q in qs]
            if q_ids:
                rec = Recommendation(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    recommendation_type="weak_point",
                    question_ids=json.dumps(q_ids),
                    knowledge_point_ids=json.dumps([kp_id]),
                    reason="针对薄弱知识点的专项练习",
                    priority=8,
                )
                db.add(rec)
                recommendations.append(
                    {
                        "type": "weak_point",
                        "knowledge_point_id": kp_id,
                        "question_ids": q_ids,
                        "reason": "针对薄弱知识点的专项练习",
                        "priority": 8,
                    }
                )

    await db.flush()
    return recommendations
