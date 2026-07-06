"""knowledge block quality fields

Revision ID: 0024
Revises: 0023
Create Date: 2026-07-06 01:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_knowledge_blocks", sa.Column("quality_status", sa.String(length=30), nullable=True))
    op.add_column(
        "document_knowledge_blocks",
        sa.Column("quality_issues_json", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column("document_knowledge_blocks", sa.Column("normalized_key", sa.String(length=255), nullable=True))
    op.add_column("document_knowledge_blocks", sa.Column("cleaned_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_document_knowledge_blocks_quality_status", "document_knowledge_blocks", ["quality_status"])
    op.create_index("ix_document_knowledge_blocks_normalized_key", "document_knowledge_blocks", ["normalized_key"])


def downgrade() -> None:
    op.drop_index("ix_document_knowledge_blocks_normalized_key", table_name="document_knowledge_blocks")
    op.drop_index("ix_document_knowledge_blocks_quality_status", table_name="document_knowledge_blocks")
    op.drop_column("document_knowledge_blocks", "cleaned_at")
    op.drop_column("document_knowledge_blocks", "normalized_key")
    op.drop_column("document_knowledge_blocks", "quality_issues_json")
    op.drop_column("document_knowledge_blocks", "quality_status")
