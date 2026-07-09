"""V2 image assets extracted from source documents."""

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TenantMixin, TimestampMixin, gen_uuid


class SourceDocumentImageAsset(TimestampMixin, TenantMixin, Base):
    """Raw embedded image asset extracted from a source PDF document."""

    __tablename__ = "source_document_image_assets"
    __table_args__ = (
        UniqueConstraint("source_document_id", "sha256", "source_xref", name="uq_source_doc_image_asset_doc_sha_xref"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    source_document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_ext: Mapped[str | None] = mapped_column(String(20), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_type: Mapped[str] = mapped_column(String(40), default="EMBEDDED_IMAGE", nullable=False)
    source_xref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_status: Mapped[str] = mapped_column(String(40), default="PENDING_REVIEW", index=True, nullable=False)
    metadata_json: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)


class SourceDocumentImageOccurrence(TimestampMixin, TenantMixin, Base):
    """An occurrence of an extracted image on a PDF page."""

    __tablename__ = "source_document_image_occurrences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    source_document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    image_asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_document_image_assets.id"), index=True, nullable=False
    )
    page_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_pages.id"), nullable=True)
    page_number: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    xref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox_pdf_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    bbox_norm_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)


class SourceDocumentImageReference(TimestampMixin, TenantMixin, Base):
    """Reviewable binding between a V2 image occurrence and a knowledge block."""

    __tablename__ = "source_document_image_references"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_block_id",
            "image_asset_id",
            "image_occurrence_id",
            name="uq_source_doc_image_ref_kb_asset_occurrence",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    source_document_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=False)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    image_asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_document_image_assets.id"), index=True, nullable=False
    )
    image_occurrence_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_document_image_occurrences.id"), index=True, nullable=False
    )
    knowledge_block_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("document_knowledge_blocks.id"), index=True, nullable=False
    )
    relation_type: Mapped[str] = mapped_column(String(50), default="INSPECTION_OBJECT_IMAGE", nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    binding_method: Mapped[str] = mapped_column(String(50), default="VISUAL_MODEL_ANNOTATED_PAGE", nullable=False)
    review_status: Mapped[str] = mapped_column(String(40), default="PENDING_REVIEW", index=True, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)
