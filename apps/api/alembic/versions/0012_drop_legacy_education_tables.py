"""drop legacy education and practice tables

Revision ID: 0012
Revises: 0011
Create Date: 2026-06-24 10:02:00.000000
"""

from alembic import op


revision = "0012"
down_revision = "0011"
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
    for table in LEGACY_TABLES:
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')


def downgrade() -> None:
    raise RuntimeError(
        "0012 drops obsolete legacy education tables. Restore from database backup if these tables are required."
    )
