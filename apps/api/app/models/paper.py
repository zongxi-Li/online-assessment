"""Legacy paper shell kept for historical references."""

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class Paper(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """Legacy paper row.

    Current publishing and delivery use paper_versions / paper_questions. The
    old paper_blueprints and paper_items tables were dropped from Alembic head,
    so compatibility ids remain plain columns instead of live foreign keys.
    """

    __tablename__ = "papers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    blueprint_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    course_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("courses.id"), nullable=True)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_score: Mapped[float] = mapped_column(Float, default=100.0)
    passing_score: Mapped[float] = mapped_column(Float, default=60.0)
    config: Mapped[str] = mapped_column(Text, default="{}")
    duration_minutes: Mapped[int] = mapped_column(Integer, default=120)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    # draft / pending_review / published / archived
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_generated: Mapped[bool] = mapped_column(default=False)  # 是否智能组卷生成
