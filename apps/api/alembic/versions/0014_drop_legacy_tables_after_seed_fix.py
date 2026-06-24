"""drop legacy tables after removing create_all from seed

Revision ID: 0014
Revises: 0013
Create Date: 2026-06-24 10:16:00.000000
"""

from alembic import op


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


LEGACY_TABLES = [
    "appeals",
    "submissions",
    "grading_tasks",
    "favorite_questions",
    "wrong_questions",
    "learning_events",
    "learning_reports",
    "knowledge_mastery",
    "recommendations",
    "class_members",
    "classes",
    "chapters",
    "courses",
    "style_profile_versions",
    "style_profiles",
    "paper_items",
    "paper_blueprints",
    "organizations",
]


def upgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS "
        + ", ".join(f'"{table}"' for table in LEGACY_TABLES)
        + " CASCADE"
    )


def downgrade() -> None:
    raise RuntimeError(
        "0014 removes obsolete legacy tables. Restore from database backup if these tables are required."
    )
