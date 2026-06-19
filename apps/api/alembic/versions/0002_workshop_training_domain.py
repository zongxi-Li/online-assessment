"""workshop training document and versioned exam domain

Revision ID: 0002
Revises: 0001
Create Date: 2026-06-19
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _audit_columns() -> list[sa.Column]:
    return [sa.Column("created_by", sa.String(36)), sa.Column("updated_by", sa.String(36))]


def _record_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ]


def upgrade() -> None:
    op.create_table(
        "workshops",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("manager_id", sa.String(36), sa.ForeignKey("users.id", name="fk_workshops_manager_users")),
        sa.Column("description", sa.Text),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_workshops_tenant_code"),
    )
    op.create_index("ix_workshops_tenant_id", "workshops", ["tenant_id"])
    op.create_index("ix_workshops_deleted_at", "workshops", ["deleted_at"])

    op.create_table(
        "teams",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("manager_id", sa.String(36), sa.ForeignKey("users.id", name="fk_teams_manager_users")),
        sa.Column("description", sa.Text),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("workshop_id", "code", name="uq_teams_workshop_code"),
    )
    op.create_index("ix_teams_tenant_id", "teams", ["tenant_id"])
    op.create_index("ix_teams_workshop_id", "teams", ["workshop_id"])
    op.create_index("ix_teams_deleted_at", "teams", ["deleted_at"])

    op.create_table(
        "positions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("status", sa.String(20), server_default="ACTIVE", nullable=False),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_positions_tenant_code"),
    )
    op.create_index("ix_positions_tenant_id", "positions", ["tenant_id"])
    op.create_index("ix_positions_deleted_at", "positions", ["deleted_at"])

    for column in (
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("teams.id")),
        sa.Column("position_id", sa.String(36), sa.ForeignKey("positions.id")),
        sa.Column("employee_no", sa.String(100)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("users", column)
    op.create_index("ix_users_workshop_id", "users", ["workshop_id"])
    op.create_index("ix_users_team_id", "users", ["team_id"])
    op.create_index("ix_users_position_id", "users", ["position_id"])
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])

    for column in (
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("position_ids", sa.Text, server_default="[]", nullable=False),
        sa.Column("product_models", sa.Text, server_default="[]", nullable=False),
        sa.Column("file_version", sa.String(50), server_default="1.0", nullable=False),
        sa.Column("parsed_text", sa.Text),
        sa.Column("enabled", sa.Boolean, server_default=sa.true(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("documents", column)
    op.create_index("ix_documents_workshop_id", "documents", ["workshop_id"])
    op.create_index("ix_documents_deleted_at", "documents", ["deleted_at"])
    op.add_column("document_versions", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_document_versions_deleted_at", "document_versions", ["deleted_at"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("document_version_id", sa.String(36), sa.ForeignKey("document_versions.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("page_number", sa.Integer),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("content_hash", sa.String(64)),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("document_version_id", "chunk_index", name="uq_document_chunks_index"),
    )
    op.create_index("ix_document_chunks_tenant_id", "document_chunks", ["tenant_id"])
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_index("ix_document_chunks_workshop_id", "document_chunks", ["workshop_id"])
    op.create_index("ix_document_chunks_deleted_at", "document_chunks", ["deleted_at"])

    for column in (
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("accepted_answers", sa.Text, server_default="[]", nullable=False),
        sa.Column("source_document_id", sa.String(36), sa.ForeignKey("documents.id")),
        sa.Column("source_document_version_id", sa.String(36), sa.ForeignKey("document_versions.id")),
        sa.Column("source_page", sa.Integer),
        sa.Column("source_quote", sa.Text),
        sa.Column("is_ai_generated", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("manually_modified", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("questions", column)
    op.create_index("ix_questions_workshop_id", "questions", ["workshop_id"])
    op.create_index("ix_questions_source_document_id", "questions", ["source_document_id"])
    op.create_index("ix_questions_deleted_at", "questions", ["deleted_at"])

    for column in (
        sa.Column("accepted_answers", sa.Text, server_default="[]", nullable=False),
        sa.Column("source_document_id", sa.String(36), sa.ForeignKey("documents.id")),
        sa.Column("source_document_version_id", sa.String(36), sa.ForeignKey("document_versions.id")),
        sa.Column("source_page", sa.Integer),
        sa.Column("source_quote", sa.Text),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("question_versions", column)
    op.create_index("ix_question_versions_deleted_at", "question_versions", ["deleted_at"])

    op.create_table(
        "question_options",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_version_id", sa.String(36), sa.ForeignKey("question_versions.id")),
        sa.Column("option_key", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("sort_order", sa.Integer, server_default="0", nullable=False),
        sa.Column("is_correct", sa.Boolean, server_default=sa.false(), nullable=False),
        *_audit_columns(),
        *_record_columns(),
    )
    op.create_index("ix_question_options_tenant_id", "question_options", ["tenant_id"])
    op.create_index("ix_question_options_question_id", "question_options", ["question_id"])
    op.create_index("ix_question_options_deleted_at", "question_options", ["deleted_at"])

    op.create_table(
        "question_accepted_answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_version_id", sa.String(36), sa.ForeignKey("question_versions.id")),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("sort_order", sa.Integer, server_default="0", nullable=False),
        *_audit_columns(),
        *_record_columns(),
    )
    op.create_index("ix_question_accepted_answers_tenant_id", "question_accepted_answers", ["tenant_id"])
    op.create_index("ix_question_accepted_answers_question_id", "question_accepted_answers", ["question_id"])
    op.create_index("ix_question_accepted_answers_deleted_at", "question_accepted_answers", ["deleted_at"])

    for column in (
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("passing_score", sa.Float, server_default="60", nullable=False),
        sa.Column("config", sa.Text, server_default="{}", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("papers", column)
    op.create_index("ix_papers_workshop_id", "papers", ["workshop_id"])
    op.create_index("ix_papers_deleted_at", "papers", ["deleted_at"])
    for column in (
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("paper_items", column)
    op.create_index("ix_paper_items_deleted_at", "paper_items", ["deleted_at"])

    op.create_table(
        "paper_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("paper_id", sa.String(36), sa.ForeignKey("papers.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), server_default="DRAFT", nullable=False),
        sa.Column("total_score", sa.Float, server_default="100", nullable=False),
        sa.Column("passing_score", sa.Float, server_default="60", nullable=False),
        sa.Column("config", sa.Text, server_default="{}", nullable=False),
        sa.Column("change_note", sa.Text),
        sa.Column("published_by", sa.String(36)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("paper_id", "version_number", name="uq_paper_versions_number"),
    )
    op.create_index("ix_paper_versions_tenant_id", "paper_versions", ["tenant_id"])
    op.create_index("ix_paper_versions_paper_id", "paper_versions", ["paper_id"])
    op.create_index("ix_paper_versions_workshop_id", "paper_versions", ["workshop_id"])
    op.create_index("ix_paper_versions_deleted_at", "paper_versions", ["deleted_at"])

    op.create_table(
        "paper_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("paper_version_id", sa.String(36), sa.ForeignKey("paper_versions.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_version_id", sa.String(36), sa.ForeignKey("question_versions.id")),
        sa.Column("section_name", sa.String(100)),
        sa.Column("sort_order", sa.Integer, server_default="0", nullable=False),
        sa.Column("score", sa.Float, server_default="1", nullable=False),
        sa.Column("question_snapshot", sa.Text, server_default="{}", nullable=False),
        sa.Column("manually_modified", sa.Boolean, server_default=sa.false(), nullable=False),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("paper_version_id", "sort_order", name="uq_paper_questions_order"),
    )
    op.create_index("ix_paper_questions_tenant_id", "paper_questions", ["tenant_id"])
    op.create_index("ix_paper_questions_paper_version_id", "paper_questions", ["paper_version_id"])
    op.create_index("ix_paper_questions_deleted_at", "paper_questions", ["deleted_at"])

    for column in (
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("document_ids", sa.Text, server_default="[]", nullable=False),
        sa.Column("paper_id", sa.String(36), sa.ForeignKey("papers.id")),
        sa.Column("paper_version_id", sa.String(36), sa.ForeignKey("paper_versions.id")),
        sa.Column("generation_scope", sa.String(30), server_default="BATCH", nullable=False),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("question_generation_tasks", column)
    op.create_index("ix_question_generation_tasks_workshop_id", "question_generation_tasks", ["workshop_id"])
    op.create_index("ix_question_generation_tasks_deleted_at", "question_generation_tasks", ["deleted_at"])

    for column in (
        sa.Column("paper_version_id", sa.String(36), sa.ForeignKey("paper_versions.id")),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("allow_retake", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("show_answers", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("multiple_choice_scoring", sa.String(30), server_default="ALL_OR_NOTHING", nullable=False),
        sa.Column("ordering_scoring", sa.String(30), server_default="EXACT", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("exams", column)
    op.create_index("ix_exams_paper_version_id", "exams", ["paper_version_id"])
    op.create_index("ix_exams_workshop_id", "exams", ["workshop_id"])
    op.create_index("ix_exams_deleted_at", "exams", ["deleted_at"])

    op.create_table(
        "exam_targets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", sa.String(36), nullable=False),
        *_audit_columns(),
        *_record_columns(),
    )
    op.create_index("ix_exam_targets_tenant_id", "exam_targets", ["tenant_id"])
    op.create_index("ix_exam_targets_exam_id", "exam_targets", ["exam_id"])
    op.create_index("ix_exam_targets_target_id", "exam_targets", ["target_id"])
    op.create_index("ix_exam_targets_deleted_at", "exam_targets", ["deleted_at"])

    op.create_table(
        "exam_participants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("teams.id")),
        sa.Column("position_id", sa.String(36), sa.ForeignKey("positions.id")),
        sa.Column("status", sa.String(20), server_default="NOT_STARTED", nullable=False),
        sa.Column("allowed_attempts", sa.Integer, server_default="1", nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("exam_id", "user_id", name="uq_exam_participants_user"),
    )
    for name, columns in (
        ("ix_exam_participants_tenant_id", ["tenant_id"]),
        ("ix_exam_participants_exam_id", ["exam_id"]),
        ("ix_exam_participants_user_id", ["user_id"]),
        ("ix_exam_participants_workshop_id", ["workshop_id"]),
        ("ix_exam_participants_team_id", ["team_id"]),
        ("ix_exam_participants_position_id", ["position_id"]),
        ("ix_exam_participants_deleted_at", ["deleted_at"]),
    ):
        op.create_index(name, "exam_participants", columns)

    for column in (
        sa.Column("participant_id", sa.String(36), sa.ForeignKey("exam_participants.id")),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("exam_attempts", column)
    op.create_index("ix_exam_attempts_participant_id", "exam_attempts", ["participant_id"])
    op.create_index("ix_exam_attempts_deleted_at", "exam_attempts", ["deleted_at"])
    op.create_unique_constraint(
        "uq_exam_attempt_number", "exam_attempts", ["exam_id", "user_id", "attempt_number"]
    )

    op.alter_column("exam_answers", "paper_item_id", existing_type=sa.String(36), nullable=True)
    for column in (
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id")),
        sa.Column("paper_question_id", sa.String(36)),
        sa.Column("created_by", sa.String(36)),
        sa.Column("updated_by", sa.String(36)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("exam_answers", column)
    op.create_index("ix_exam_answers_tenant_id", "exam_answers", ["tenant_id"])
    op.create_index("ix_exam_answers_deleted_at", "exam_answers", ["deleted_at"])
    for table in ("exam_events",):
        for column in (
            sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id")),
            sa.Column("created_by", sa.String(36)),
            sa.Column("updated_by", sa.String(36)),
            sa.Column("deleted_at", sa.DateTime(timezone=True)),
        ):
            op.add_column(table, column)
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        op.create_index(f"ix_{table}_deleted_at", table, ["deleted_at"])

    op.create_table(
        "exam_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("participant_id", sa.String(36), sa.ForeignKey("exam_participants.id")),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("teams.id")),
        sa.Column("position_id", sa.String(36), sa.ForeignKey("positions.id")),
        sa.Column("total_score", sa.Float, server_default="0", nullable=False),
        sa.Column("max_score", sa.Float, server_default="0", nullable=False),
        sa.Column("is_passed", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("correct_count", sa.Integer, server_default="0", nullable=False),
        sa.Column("wrong_count", sa.Integer, server_default="0", nullable=False),
        sa.Column("unanswered_count", sa.Integer, server_default="0", nullable=False),
        sa.Column("accuracy", sa.Float, server_default="0", nullable=False),
        sa.Column("spent_seconds", sa.Integer, server_default="0", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("attempt_id", name="uq_exam_results_attempt"),
    )
    for column in ("tenant_id", "exam_id", "user_id", "workshop_id", "team_id", "position_id", "deleted_at"):
        op.create_index(f"ix_exam_results_{column}", "exam_results", [column])

    op.create_table(
        "question_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id"), nullable=False),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("exam_attempts.id"), nullable=False),
        sa.Column("paper_question_id", sa.String(36), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("student_answer", sa.Text, server_default="{}", nullable=False),
        sa.Column("correct_answer_snapshot", sa.Text, server_default="{}", nullable=False),
        sa.Column("max_score", sa.Float, server_default="0", nullable=False),
        sa.Column("score", sa.Float, server_default="0", nullable=False),
        sa.Column("is_correct", sa.Boolean, server_default=sa.false(), nullable=False),
        *_audit_columns(),
        *_record_columns(),
        sa.UniqueConstraint("attempt_id", "paper_question_id", name="uq_question_results_item"),
    )
    for column in ("tenant_id", "exam_id", "attempt_id", "question_id", "deleted_at"):
        op.create_index(f"ix_question_results_{column}", "question_results", [column])

    op.create_table(
        "export_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("workshop_id", sa.String(36), sa.ForeignKey("workshops.id")),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id")),
        sa.Column("export_type", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), server_default="GENERATING", nullable=False),
        sa.Column("storage_key", sa.String(500)),
        sa.Column("file_name", sa.String(500)),
        sa.Column("row_count", sa.Integer, server_default="0", nullable=False),
        sa.Column("error_message", sa.Text),
        *_audit_columns(),
        *_record_columns(),
    )
    for column in ("tenant_id", "workshop_id", "exam_id", "deleted_at"):
        op.create_index(f"ix_export_records_{column}", "export_records", [column])


def downgrade() -> None:
    for table in (
        "export_records",
        "question_results",
        "exam_results",
    ):
        op.drop_table(table)

    op.drop_constraint("uq_exam_attempt_number", "exam_attempts", type_="unique")
    for column in ("participant_id", "created_by", "updated_by", "deleted_at"):
        op.drop_column("exam_attempts", column)
    for column in ("tenant_id", "paper_question_id", "created_by", "updated_by", "deleted_at"):
        op.drop_column("exam_answers", column)
    op.alter_column("exam_answers", "paper_item_id", existing_type=sa.String(36), nullable=False)
    for column in ("tenant_id", "created_by", "updated_by", "deleted_at"):
        op.drop_column("exam_events", column)

    op.drop_table("exam_participants")
    op.drop_table("exam_targets")
    for column in (
        "paper_version_id", "workshop_id", "allow_retake", "show_answers",
        "multiple_choice_scoring", "ordering_scoring", "deleted_at",
    ):
        op.drop_column("exams", column)

    for column in (
        "workshop_id", "document_ids", "paper_id", "paper_version_id", "generation_scope",
        "created_by", "updated_by", "deleted_at",
    ):
        op.drop_column("question_generation_tasks", column)
    op.drop_table("paper_questions")
    op.drop_table("paper_versions")
    for column in ("created_by", "updated_by", "deleted_at"):
        op.drop_column("paper_items", column)
    for column in ("workshop_id", "passing_score", "config", "deleted_at"):
        op.drop_column("papers", column)

    op.drop_table("question_accepted_answers")
    op.drop_table("question_options")
    for column in (
        "accepted_answers", "source_document_id", "source_document_version_id", "source_page",
        "source_quote", "created_by", "updated_by", "deleted_at",
    ):
        op.drop_column("question_versions", column)
    for column in (
        "workshop_id", "accepted_answers", "source_document_id", "source_document_version_id",
        "source_page", "source_quote", "is_ai_generated", "manually_modified", "deleted_at",
    ):
        op.drop_column("questions", column)

    op.drop_table("document_chunks")
    op.drop_column("document_versions", "deleted_at")
    for column in (
        "workshop_id", "position_ids", "product_models", "file_version", "parsed_text", "enabled", "deleted_at",
    ):
        op.drop_column("documents", column)
    for column in ("workshop_id", "team_id", "position_id", "employee_no", "deleted_at"):
        op.drop_column("users", column)
    op.drop_table("positions")
    op.drop_table("teams")
    op.drop_table("workshops")
