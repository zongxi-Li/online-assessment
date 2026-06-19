"""Exam 模块 - 考试、场次、考生、答题、提交、异常事件"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class Exam(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """考试"""

    __tablename__ = "exams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    paper_id: Mapped[str] = mapped_column(String(36), ForeignKey("papers.id"), nullable=False)
    paper_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("paper_versions.id"), index=True, nullable=True
    )
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    class_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("classes.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    exam_type: Mapped[str] = mapped_column(String(30), default="formal")  # formal/practice/mock
    status: Mapped[str] = mapped_column(String(30), default="draft")
    # draft / published / not_started / in_progress / ended / grading / completed
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=120)
    max_attempts: Mapped[int] = mapped_column(Integer, default=1)
    allow_retake: Mapped[bool] = mapped_column(default=False)
    passing_score: Mapped[float] = mapped_column(Float, default=60.0)
    is_timed: Mapped[bool] = mapped_column(default=True)
    show_result_immediately: Mapped[bool] = mapped_column(default=False)
    allow_review: Mapped[bool] = mapped_column(default=True)
    show_answers: Mapped[bool] = mapped_column(default=False)
    shuffle_questions: Mapped[bool] = mapped_column(default=False)
    shuffle_options: Mapped[bool] = mapped_column(default=False)
    multiple_choice_scoring: Mapped[str] = mapped_column(String(30), default="ALL_OR_NOTHING")
    ordering_scoring: Mapped[str] = mapped_column(String(30), default="EXACT")
    # 考试快照 - 固化试卷内容
    exam_snapshot: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 试卷快照
    total_participants: Mapped[int] = mapped_column(Integer, default=0)
    submitted_count: Mapped[int] = mapped_column(Integer, default=0)


class ExamAttempt(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """考试尝试"""

    __tablename__ = "exam_attempts"
    __table_args__ = (UniqueConstraint("exam_id", "user_id", "attempt_number", name="uq_exam_attempt_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    participant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("exam_participants.id"), index=True, nullable=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30), default="not_started")
    # not_started / in_progress / submitted / auto_submitted / invalidated
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    spent_seconds: Mapped[int] = mapped_column(Integer, default=0)
    answer_version: Mapped[int] = mapped_column(Integer, default=1)
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    objective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    subjective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    grading_status: Mapped[str] = mapped_column(String(30), default="pending")
    # pending / objective_done / ai_grading / ai_done / reviewing / completed / corrected
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ExamAnswer(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """考试答题记录"""

    __tablename__ = "exam_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "paper_question_id", name="uq_exam_answers_snapshot_question"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=False)
    paper_item_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("paper_items.id"), nullable=True)
    paper_question_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    answer: Mapped[str] = mapped_column(Text, default="")  # JSON: 学生答案
    is_marked: Mapped[bool] = mapped_column(default=False)  # 标记
    is_correct: Mapped[bool | None] = mapped_column(default=None)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    client_seq: Mapped[int] = mapped_column(Integer, default=0)
    base_version: Mapped[int] = mapped_column(Integer, default=1)
    sync_status: Mapped[str] = mapped_column(String(20), default="synced")  # synced/pending/failed
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExamEvent(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """考试异常事件"""

    __tablename__ = "exam_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # page_hide / page_show / network_change / abnormal_exit / idle / device_change / force_submit
    event_data: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
