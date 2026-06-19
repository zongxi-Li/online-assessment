"""Paper 模块 - 试卷蓝图、试卷版本、题目编排"""

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class PaperBlueprint(TimestampMixin, TenantMixin, AuditMixin, Base):
    """试卷蓝图 - 组卷约束"""

    __tablename__ = "paper_blueprints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    course_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("courses.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_score: Mapped[float] = mapped_column(Float, default=100.0)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=120)
    # 蓝图配置 JSON:
    # {
    #   "sections": [
    #     {"name": "单选题", "question_type": "single_choice", "count": 20, "score_per": 2, "difficulty": [0.3, 0.6]},
    #     {"name": "多选题", "question_type": "multiple_choice", "count": 10, "score_per": 3},
    #     ...
    #   ],
    #   "knowledge_coverage": {"point_id": weight},
    #   "difficulty_distribution": {"easy": 0.3, "medium": 0.5, "hard": 0.2},
    #   "cognitive_levels": {...}
    # }
    config: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft/active/archived


class Paper(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """试卷"""

    __tablename__ = "papers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    blueprint_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("paper_blueprints.id"), nullable=True)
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


class PaperItem(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """试卷题目编排"""

    __tablename__ = "paper_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    paper_id: Mapped[str] = mapped_column(String(36), ForeignKey("papers.id"), nullable=False)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    section_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=1.0)
    # 快照 - 避免题目修改影响已发布试卷
    question_snapshot: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 题目快照
