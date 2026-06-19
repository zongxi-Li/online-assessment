"""Parsed document chunks used as the only evidence source for AI questions."""

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class DocumentChunk(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_version_id", "chunk_index", name="uq_document_chunks_index"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), index=True, nullable=False)
    document_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("document_versions.id"), index=True, nullable=False
    )
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
