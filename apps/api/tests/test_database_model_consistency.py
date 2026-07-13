"""Database model consistency guardrails for the frozen business chain."""

import importlib.util

from app.database import Base

REMOVED_LEGACY_TABLES = {
    "wrong_questions",
    "favorite_questions",
    "grading_tasks",
    "submissions",
    "appeals",
    "learning_events",
    "knowledge_mastery",
    "learning_reports",
    "recommendations",
    "paper_blueprints",
    "paper_items",
}


def test_removed_legacy_tables_are_not_registered_in_orm_metadata():
    assert REMOVED_LEGACY_TABLES.isdisjoint(Base.metadata.tables)


def test_removed_legacy_model_modules_are_not_importable():
    assert importlib.util.find_spec("app.models.learning") is None
    assert importlib.util.find_spec("app.models.grading") is None
