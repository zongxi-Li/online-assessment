"""Learning 模块 - 错题、收藏、掌握度、学习事件、报告、推荐"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TenantMixin, TimestampMixin, gen_uuid


class WrongQuestion(TimestampMixin, TenantMixin, Base):
    """错题本"""

    __tablename__ = "wrong_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    exam_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("exams.id"), nullable=True)
    attempt_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=True)
    wrong_answer: Mapped[str] = mapped_column(Text, default="")
    correct_answer: Mapped[str] = mapped_column(Text, default="")
    wrong_count: Mapped[int] = mapped_column(Integer, default=1)
    last_wrong_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_mastered: Mapped[bool] = mapped_column(default=False)
    mastered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="exam")  # exam/practice
    knowledge_point_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON


class FavoriteQuestion(TimestampMixin, TenantMixin, Base):
    """收藏题目"""

    __tablename__ = "favorite_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class LearningEvent(TimestampMixin, TenantMixin, Base):
    """学习事件"""

    __tablename__ = "learning_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # exam_submit / practice_complete / question_answer / wrong_added / mastered
    question_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("questions.id"), nullable=True)
    exam_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("exams.id"), nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(default=None)
    spent_seconds: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    event_data: Mapped[str] = mapped_column(Text, default="{}")  # JSON


class KnowledgeMastery(TimestampMixin, TenantMixin, Base):
    """知识点掌握度"""

    __tablename__ = "knowledge_mastery"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    knowledge_point_id: Mapped[str] = mapped_column(String(36), ForeignKey("knowledge_points.id"), nullable=False)
    mastery_level: Mapped[float] = mapped_column(Float, default=0.0)  # 0-1
    total_attempts: Mapped[int] = mapped_column(Integer, default=0)
    correct_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_practiced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    forgetting_curve: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 遗忘曲线参数


class LearningReport(TimestampMixin, TenantMixin, Base):
    """学习报告"""

    __tablename__ = "learning_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    class_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("classes.id"), nullable=True)
    report_type: Mapped[str] = mapped_column(String(30), default="personal")  # personal/class
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_exams: Mapped[int] = mapped_column(Integer, default=0)
    avg_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_practice: Mapped[int] = mapped_column(Integer, default=0)
    practice_correct_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    weak_points: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 薄弱知识点
    strong_points: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    recommendations: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 推荐练习
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    charts_data: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 图表数据


class Recommendation(TimestampMixin, TenantMixin, Base):
    """推荐练习"""

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    recommendation_type: Mapped[str] = mapped_column(String(30), default="weak_point")
    # weak_point / wrong_review / adaptive / exam_prep
    question_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    knowledge_point_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=5)
    is_completed: Mapped[bool] = mapped_column(default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
