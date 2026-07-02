"""candidate review publish

Revision ID: 0020
Revises: 0019
Create Date: 2026-07-02 00:00:00.000000
"""

from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa
from alembic import op


revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def _json_loads(value, default):
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _content_hash(row) -> str:
    payload = {
        "question_type": row.question_type,
        "stem": row.stem,
        "options": _json_loads(row.options, []),
        "correct_answers": _json_loads(row.correct_answers, []),
        "knowledge_point_ids": _json_loads(row.knowledge_point_ids, []),
        "source_evidence": _json_loads(row.source_evidence, []),
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    op.add_column("generated_question_candidates", sa.Column("content_version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("generated_question_candidates", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("validated_content_hash", sa.String(length=64), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("reviewed_content_hash", sa.String(length=64), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("reviewed_by", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("review_comment", sa.Text(), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("rejected_by", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("rejection_code", sa.String(length=80), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("parent_candidate_id", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("regeneration_reason", sa.Text(), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("published_question_id", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("published_question_version_id", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("published_by", sa.String(length=36), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("generated_question_candidates", sa.Column("duplicate_check_result", sa.Text(), server_default="{}", nullable=False))

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT id, question_type, stem, options, correct_answers, knowledge_point_ids, source_evidence,
                   validation_status, status
            FROM generated_question_candidates
            """
        )
    ).fetchall()
    for row in rows:
        digest = _content_hash(row)
        validated_hash = digest if row.validation_status == "PASSED" and row.status == "PENDING_REVIEW" else None
        bind.execute(
            sa.text(
                """
                UPDATE generated_question_candidates
                SET content_hash = :content_hash,
                    validated_content_hash = :validated_content_hash
                WHERE id = :id
                """
            ),
            {"id": row.id, "content_hash": digest, "validated_content_hash": validated_hash},
        )

    op.alter_column("generated_question_candidates", "content_hash", nullable=False)
    op.create_index("ix_generated_question_candidates_content_hash", "generated_question_candidates", ["content_hash"])
    op.create_index("ix_generated_question_candidates_parent_candidate_id", "generated_question_candidates", ["parent_candidate_id"])
    op.create_unique_constraint(
        "uq_generated_question_candidates_published_question",
        "generated_question_candidates",
        ["published_question_id"],
    )
    op.create_foreign_key(
        "fk_gqc_reviewed_by_users",
        "generated_question_candidates",
        "users",
        ["reviewed_by"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_gqc_rejected_by_users",
        "generated_question_candidates",
        "users",
        ["rejected_by"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_gqc_parent_candidate",
        "generated_question_candidates",
        "generated_question_candidates",
        ["parent_candidate_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_gqc_published_question",
        "generated_question_candidates",
        "questions",
        ["published_question_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_gqc_published_question_version",
        "generated_question_candidates",
        "question_versions",
        ["published_question_version_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_gqc_published_by_users",
        "generated_question_candidates",
        "users",
        ["published_by"],
        ["id"],
    )

    op.create_table(
        "question_document_ai_sources",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("question_version_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=36), nullable=False),
        sa.Column("generation_task_id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_point_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("page_id", sa.String(length=36), nullable=True),
        sa.Column("region_id", sa.String(length=36), nullable=True),
        sa.Column("source_text_snapshot", sa.Text(), nullable=False),
        sa.Column("source_locator_snapshot", sa.Text(), server_default="{}", nullable=False),
        sa.Column("knowledge_point_snapshot", sa.Text(), server_default="{}", nullable=False),
        sa.Column("candidate_snapshot", sa.Text(), server_default="{}", nullable=False),
        sa.Column("published_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["generated_question_candidates.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["source_documents.id"]),
        sa.ForeignKeyConstraint(["generation_task_id"], ["question_generation_tasks.id"]),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["document_knowledge_points.id"]),
        sa.ForeignKeyConstraint(["page_id"], ["document_pages.id"]),
        sa.ForeignKeyConstraint(["published_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["question_version_id"], ["question_versions.id"]),
        sa.ForeignKeyConstraint(["region_id"], ["document_regions.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "knowledge_point_id", name="uq_question_document_ai_sources_candidate_kp"),
        sa.UniqueConstraint("question_id", "knowledge_point_id", name="uq_question_document_ai_sources_question_kp"),
    )
    op.create_index("ix_question_document_ai_sources_question_id", "question_document_ai_sources", ["question_id"])
    op.create_index("ix_question_document_ai_sources_question_version_id", "question_document_ai_sources", ["question_version_id"])
    op.create_index("ix_question_document_ai_sources_candidate_id", "question_document_ai_sources", ["candidate_id"])
    op.create_index("ix_question_document_ai_sources_generation_task_id", "question_document_ai_sources", ["generation_task_id"])
    op.create_index("ix_question_document_ai_sources_knowledge_point_id", "question_document_ai_sources", ["knowledge_point_id"])
    op.create_index("ix_question_document_ai_sources_document_id", "question_document_ai_sources", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_question_document_ai_sources_document_id", table_name="question_document_ai_sources")
    op.drop_index("ix_question_document_ai_sources_knowledge_point_id", table_name="question_document_ai_sources")
    op.drop_index("ix_question_document_ai_sources_generation_task_id", table_name="question_document_ai_sources")
    op.drop_index("ix_question_document_ai_sources_candidate_id", table_name="question_document_ai_sources")
    op.drop_index("ix_question_document_ai_sources_question_version_id", table_name="question_document_ai_sources")
    op.drop_index("ix_question_document_ai_sources_question_id", table_name="question_document_ai_sources")
    op.drop_table("question_document_ai_sources")

    op.drop_constraint("fk_gqc_published_by_users", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("fk_gqc_published_question_version", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("fk_gqc_published_question", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("fk_gqc_parent_candidate", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("fk_gqc_rejected_by_users", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("fk_gqc_reviewed_by_users", "generated_question_candidates", type_="foreignkey")
    op.drop_constraint("uq_generated_question_candidates_published_question", "generated_question_candidates", type_="unique")
    op.drop_index("ix_generated_question_candidates_parent_candidate_id", table_name="generated_question_candidates")
    op.drop_index("ix_generated_question_candidates_content_hash", table_name="generated_question_candidates")

    for column in [
        "duplicate_check_result",
        "published_at",
        "published_by",
        "published_question_version_id",
        "published_question_id",
        "regeneration_reason",
        "parent_candidate_id",
        "rejection_reason",
        "rejection_code",
        "rejected_at",
        "rejected_by",
        "review_comment",
        "reviewed_at",
        "reviewed_by",
        "reviewed_content_hash",
        "validated_content_hash",
        "content_hash",
        "content_version",
    ]:
        op.drop_column("generated_question_candidates", column)
