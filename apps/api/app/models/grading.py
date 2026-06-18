"""Grading 模块 - 自动阅卷、主观题 AI 评分、人工复核、申诉"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TenantMixin, TimestampMixin, gen_uuid


class GradingTask(TimestampMixin, TenantMixin, Base):
    """阅卷任务"""

    __tablename__ = "grading_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), nullable=False)
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=False)
    paper_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("paper_items.id"), nullable=False)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    student_answer: Mapped[str] = mapped_column(Text, default="")
    correct_answer: Mapped[str] = mapped_column(Text, default="")
    max_score: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    # pending / rule_graded / ai_graded / reviewing / completed
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    grade_source: Mapped[str] = mapped_column(String(20), default="rule")
    # rule / ai / human / corrected
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # AI 置信度
    ai_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)  # AI 评分反馈
    rubric: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON: 评分标准
    reviewer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # 修改前分数
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Submission(TimestampMixin, TenantMixin, Base):
    """提交记录 - 成绩汇总"""

    __tablename__ = "submissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), nullable=False)
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    # pending / grading / graded / published / corrected
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_score: Mapped[float] = mapped_column(Float, default=100.0)
    objective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    subjective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_passed: Mapped[bool | None] = mapped_column(default=None)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grading_summary: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 阅卷汇总


class Appeal(TimestampMixin, TenantMixin, Base):
    """成绩申诉"""

    __tablename__ = "appeals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    submission_id: Mapped[str] = mapped_column(String(36), ForeignKey("submissions.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    # pending / reviewing / approved / rejected
    handler_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    score_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_after: Mapped[float | None] = mapped_column(Float, nullable=True)
