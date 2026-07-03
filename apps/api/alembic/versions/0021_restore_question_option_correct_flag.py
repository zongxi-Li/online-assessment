"""restore question option correct flag

Revision ID: 0021
Revises: 0020
Create Date: 2026-07-03 00:00:00.000000
"""

from __future__ import annotations

import json
from typing import Any

import sqlalchemy as sa
from alembic import op


revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def _selected_keys(answer: Any) -> set[str]:
    if answer is None:
        return set()
    if isinstance(answer, str):
        try:
            parsed = json.loads(answer)
        except (TypeError, json.JSONDecodeError):
            return {answer.strip().upper()} if answer.strip() else set()
    else:
        parsed = answer
    if isinstance(parsed, dict):
        selected = parsed.get("selected_keys") or parsed.get("selectedKeys")
        if selected is None:
            selected = parsed.get("answer") or parsed.get("correct_answer") or parsed.get("correctAnswer")
        if isinstance(selected, list):
            return {str(item).strip().upper() for item in selected if str(item).strip()}
        if selected is not None:
            return {str(selected).strip().upper()} if str(selected).strip() else set()
    if isinstance(parsed, list):
        return {str(item).strip().upper() for item in parsed if str(item).strip()}
    if isinstance(parsed, str):
        return {parsed.strip().upper()} if parsed.strip() else set()
    return set()


def upgrade() -> None:
    op.add_column(
        "question_options",
        sa.Column("is_correct", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT qo.id, qo.option_key, qv.answer
            FROM question_options qo
            JOIN question_versions qv ON qv.id = qo.question_version_id
            WHERE qo.deleted_at IS NULL
            """
        )
    ).fetchall()
    for row in rows:
        is_correct = row.option_key.strip().upper() in _selected_keys(row.answer)
        if is_correct:
            bind.execute(
                sa.text("UPDATE question_options SET is_correct = true WHERE id = :id"),
                {"id": row.id},
            )


def downgrade() -> None:
    op.drop_column("question_options", "is_correct")
