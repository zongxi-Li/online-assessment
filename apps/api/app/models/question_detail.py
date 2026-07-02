"""Normalized question options and accepted answers."""

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class QuestionOption(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "question_options"
    __table_args__ = (UniqueConstraint("question_version_id", "option_key", name="uq_question_options_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), index=True, nullable=False)
    question_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_versions.id"), index=True, nullable=False
    )
    option_key: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)


class QuestionAcceptedAnswer(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "question_accepted_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), index=True, nullable=False)
    question_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_versions.id"), index=True, nullable=False
    )
    blank_index: Mapped[int] = mapped_column(Integer, default=0)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
