"""document ai task foundation and candidates

Revision ID: 0017
Revises: 0016
Create Date: 2026-07-01 10:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "question_generation_tasks",
        sa.Column("total_candidate_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "question_generation_tasks",
        sa.Column("passed_candidate_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "question_generation_tasks",
        sa.Column("failed_candidate_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "question_generation_tasks",
        sa.Column("metadata", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_question_generation_tasks_status", "question_generation_tasks", ["status"], unique=False)
    op.create_index("ix_question_generation_tasks_created_by", "question_generation_tasks", ["created_by"], unique=False)

    op.execute(
        """
        UPDATE questions
        SET source = CASE
            WHEN source IS NULL OR lower(source) = 'manual' THEN 'MANUAL'
            WHEN lower(source) IN ('ai', 'ai_image') THEN 'LEGACY_AI'
            WHEN upper(source) IN ('MANUAL', 'LEGACY_AI', 'DOCUMENT_AI') THEN upper(source)
            ELSE 'MANUAL'
        END
        """
    )
    op.alter_column("questions", "source", server_default="MANUAL", existing_type=sa.String(length=30))
    op.create_index("ix_questions_source", "questions", ["source"], unique=False)

    op.execute(
        """
        UPDATE question_generation_tasks
        SET status = CASE
            WHEN upper(status) IN ('PENDING', 'PROCESSING', 'VALIDATING', 'PENDING_REVIEW', 'COMPLETED', 'FAILED')
                THEN upper(status)
            WHEN lower(status) = 'queued' THEN 'PENDING'
            WHEN lower(status) = 'running' THEN 'PROCESSING'
            WHEN lower(status) = 'succeeded' THEN 'COMPLETED'
            WHEN lower(status) = 'failed' THEN 'FAILED'
            WHEN lower(status) = 'cancelled' THEN 'FAILED'
            ELSE 'PENDING'
        END
        """
    )
    op.alter_column("question_generation_tasks", "status", server_default="PENDING", existing_type=sa.String(length=20))
    op.execute(
        """
        UPDATE question_generation_tasks
        SET total_candidate_count = COALESCE(generated_count, 0),
            passed_candidate_count = COALESCE(accepted_count, 0),
            failed_candidate_count = GREATEST(COALESCE(generated_count, 0) - COALESCE(accepted_count, 0), 0)
        """
    )

    op.create_table(
        "generated_question_candidates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("generation_task_id", sa.String(length=36), sa.ForeignKey("question_generation_tasks.id"), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("question_type", sa.String(length=30), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("options", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("correct_answers", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("validation_status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("validation_result", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("generation_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_generated_question_candidates_tenant_id", "generated_question_candidates", ["tenant_id"], unique=False)
    op.create_index(
        "ix_generated_question_candidates_generation_task_id",
        "generated_question_candidates",
        ["generation_task_id"],
        unique=False,
    )
    op.create_index("ix_generated_question_candidates_status", "generated_question_candidates", ["status"], unique=False)
    op.create_index(
        "ix_generated_question_candidates_validation_status",
        "generated_question_candidates",
        ["validation_status"],
        unique=False,
    )
    op.create_index(
        "ix_generated_question_candidates_deleted_at", "generated_question_candidates", ["deleted_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_generated_question_candidates_deleted_at", table_name="generated_question_candidates")
    op.drop_index("ix_generated_question_candidates_validation_status", table_name="generated_question_candidates")
    op.drop_index("ix_generated_question_candidates_status", table_name="generated_question_candidates")
    op.drop_index("ix_generated_question_candidates_generation_task_id", table_name="generated_question_candidates")
    op.drop_index("ix_generated_question_candidates_tenant_id", table_name="generated_question_candidates")
    op.drop_table("generated_question_candidates")

    op.drop_index("ix_questions_source", table_name="questions")
    op.execute(
        """
        UPDATE questions
        SET source = CASE
            WHEN source = 'LEGACY_AI' OR source = 'DOCUMENT_AI' THEN 'ai'
            ELSE 'manual'
        END
        """
    )
    op.alter_column("questions", "source", server_default="manual", existing_type=sa.String(length=30))

    op.execute(
        """
        UPDATE question_generation_tasks
        SET status = CASE
            WHEN status = 'PENDING' THEN 'queued'
            WHEN status IN ('PROCESSING', 'VALIDATING', 'PENDING_REVIEW') THEN 'running'
            WHEN status = 'COMPLETED' THEN 'succeeded'
            WHEN status = 'FAILED' THEN 'failed'
            ELSE lower(status)
        END
        """
    )
    op.alter_column("question_generation_tasks", "status", server_default="queued", existing_type=sa.String(length=20))
    op.drop_index("ix_question_generation_tasks_created_by", table_name="question_generation_tasks")
    op.drop_index("ix_question_generation_tasks_status", table_name="question_generation_tasks")
    op.drop_column("question_generation_tasks", "metadata")
    op.drop_column("question_generation_tasks", "failed_candidate_count")
    op.drop_column("question_generation_tasks", "passed_candidate_count")
    op.drop_column("question_generation_tasks", "total_candidate_count")
