"""Document parsing and atomic knowledge point records for document AI tasks."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class SourceDocument(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """Uploaded source document bound to a question generation task."""

    __tablename__ = "source_documents"
    __table_args__ = (
        UniqueConstraint("generation_task_id", "checksum", name="uq_source_documents_task_checksum"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="UPLOADED", index=True, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)


class DocumentPage(TimestampMixin, TenantMixin, Base):
    """Page-level normalized parse result."""

    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint("document_id", "page_number", name="uq_document_pages_document_page"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)
    rendered_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parse_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    parse_channel: Mapped[str | None] = mapped_column(String(30), nullable=True)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)


class DocumentRegion(TimestampMixin, TenantMixin, Base):
    """Traceable content region within a parsed document page."""

    __tablename__ = "document_regions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    page_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_pages.id"), index=True, nullable=False)
    region_type: Mapped[str] = mapped_column(String(30), nullable=False)
    x: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    y: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    width: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    height: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    coordinate_system: Mapped[str] = mapped_column(String(40), default="NORMALIZED", nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)


class DocumentKnowledgePoint(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """Atomic inspection knowledge point extracted from a task source document."""

    __tablename__ = "document_knowledge_points"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    page_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_pages.id"), index=True, nullable=True)
    region_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("document_regions.id"), index=True, nullable=True
    )
    category: Mapped[str | None] = mapped_column(String(200), nullable=True)
    inspection_object: Mapped[str | None] = mapped_column(String(200), nullable=True)
    inspection_action: Mapped[str | None] = mapped_column(String(200), nullable=True)
    standard: Mapped[str | None] = mapped_column(String(500), nullable=True)
    knowledge_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_locator: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="AUTO_EXTRACTED", index=True, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)


class DocumentVisualBlock(TimestampMixin, TenantMixin, Base):
    """V2 visual structure block detected from a rendered source document page."""

    __tablename__ = "document_visual_blocks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    page_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_pages.id"), index=True, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    block_type: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    related_block_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    visual_tags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    raw_model_output_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="DETECTED", index=True, nullable=False)


class DocumentKnowledgeBlock(TimestampMixin, TenantMixin, AuditMixin, Base):
    """V2 reviewable knowledge block assembled from visual blocks."""

    __tablename__ = "document_knowledge_blocks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    page_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_pages.id"), index=True, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    source_block_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    knowledge_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    inspection_object: Mapped[str | None] = mapped_column(String(300), nullable=True)
    inspection_action: Mapped[str | None] = mapped_column(String(300), nullable=True)
    standard: Mapped[str | None] = mapped_column(Text, nullable=True)
    defect_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    acceptance_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    visual_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    related_image_asset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("document_image_assets.id"), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW", index=True, nullable=False)
    quality_status: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)
    quality_issues_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    normalized_key: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)


class DocumentParseTask(TimestampMixin, TenantMixin, Base):
    """Async PDF visual parse V2 progress task."""

    __tablename__ = "document_parse_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    parse_type: Mapped[str] = mapped_column(String(50), default="PDF_VISUAL_PARSE_V2", index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", index=True, nullable=False)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_stage: Mapped[str] = mapped_column(String(60), default="CREATED", index=True, nullable=False)
    current_stage_label: Mapped[str] = mapped_column(String(100), default="已创建解析任务", nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_steps: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    current_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
