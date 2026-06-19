"""Versioned paper delivery, exam targeting, results and exports."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class PaperVersion(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "paper_versions"
    __table_args__ = (UniqueConstraint("paper_id", "version_number", name="uq_paper_versions_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    paper_id: Mapped[str] = mapped_column(String(36), ForeignKey("papers.id"), index=True, nullable=False)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False)
    total_score: Mapped[float] = mapped_column(Float, default=100.0)
    passing_score: Mapped[float] = mapped_column(Float, default=60.0)
    config: Mapped[str] = mapped_column(Text, default="{}")
    change_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaperQuestion(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "paper_questions"
    __table_args__ = (UniqueConstraint("paper_version_id", "sort_order", name="uq_paper_questions_order"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    paper_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("paper_versions.id"), index=True, nullable=False
    )
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    question_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("question_versions.id"), nullable=True
    )
    section_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=1.0)
    question_snapshot: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    manually_modified: Mapped[bool] = mapped_column(default=False)


class ExamTarget(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "exam_targets"
    __table_args__ = (UniqueConstraint("exam_id", "target_type", "target_id", name="uq_exam_targets_scope"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), index=True, nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)


class ExamParticipant(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "exam_participants"
    __table_args__ = (UniqueConstraint("exam_id", "user_id", name="uq_exam_participants_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("teams.id"), index=True, nullable=True)
    position_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("positions.id"), index=True, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="NOT_STARTED", nullable=False)
    allowed_attempts: Mapped[int] = mapped_column(Integer, default=1)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExamResult(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "exam_results"
    __table_args__ = (UniqueConstraint("attempt_id", name="uq_exam_results_attempt"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), index=True, nullable=False)
    participant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("exam_participants.id"), nullable=True
    )
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("teams.id"), index=True, nullable=True)
    position_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("positions.id"), index=True, nullable=True)
    total_score: Mapped[float] = mapped_column(Float, default=0.0)
    max_score: Mapped[float] = mapped_column(Float, default=0.0)
    is_passed: Mapped[bool] = mapped_column(default=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, default=0)
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    spent_seconds: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QuestionResult(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "question_results"
    __table_args__ = (UniqueConstraint("attempt_id", "paper_question_id", name="uq_question_results_item"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id"), index=True, nullable=False)
    attempt_id: Mapped[str] = mapped_column(String(36), ForeignKey("exam_attempts.id"), index=True, nullable=False)
    paper_question_id: Mapped[str] = mapped_column(String(36), nullable=False)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), index=True, nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    student_answer: Mapped[str] = mapped_column(Text, default="{}")
    correct_answer_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    max_score: Mapped[float] = mapped_column(Float, default=0.0)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    is_correct: Mapped[bool] = mapped_column(default=False)


class ExportRecord(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "export_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    exam_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("exams.id"), index=True, nullable=True)
    export_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="GENERATING", nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
