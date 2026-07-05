"""Document image extraction records."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class DocumentPageExtraction(TimestampMixin, TenantMixin, Base):
    """Per-page result for document image extraction."""

    __tablename__ = "document_page_extractions"
    __table_args__ = (
        UniqueConstraint("document_id", "page_number", name="uq_document_page_extractions_document_page"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), index=True, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    route: Mapped[str] = mapped_column(String(40), default="CHANNEL_A", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    embedded_image_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    accepted_image_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DocumentImageAsset(TimestampMixin, TenantMixin, SoftDeleteMixin, Base):
    """Image asset extracted from a training document."""

    __tablename__ = "document_image_assets"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "page_number",
            "image_index",
            "extraction_method",
            name="uq_document_image_assets_document_page_index_method",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), index=True, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    image_index: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(40), default="EMBEDDED", nullable=False)
    section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    nearby_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox_pdf: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    raw_object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    context_object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumbnail_object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    perceptual_hash: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    detection_confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    visual_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duplicate_of_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_image_assets.id"), nullable=True)
    dedupe_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_metadata: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class DocumentImageRegion(TimestampMixin, TenantMixin, Base):
    """Optional normalized region inside an approved image asset."""

    __tablename__ = "document_image_regions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    image_asset_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_image_assets.id"), index=True, nullable=False)
    region_type: Mapped[str] = mapped_column(String(40), default="UNKNOWN", nullable=False)
    bbox_x: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_y: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_width: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_height: Mapped[float] = mapped_column(Float, nullable=False)
    label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    region_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)


class QuestionCandidateMediaLink(TimestampMixin, TenantMixin, Base):
    """Evidence link between an isolated generated candidate and image asset."""

    __tablename__ = "question_candidate_media_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_candidate_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("generated_question_candidates.id"), index=True, nullable=False
    )
    image_asset_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_image_assets.id"), index=True, nullable=False)
    image_region_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_image_regions.id"), nullable=True)
    relation_type: Mapped[str] = mapped_column(String(40), default="MAIN_IMAGE", nullable=False)
    visual_evidence: Mapped[str] = mapped_column(Text, nullable=False)
    standard_evidence: Mapped[str] = mapped_column(Text, nullable=False)
