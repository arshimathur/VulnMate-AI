"""Reconcile a missing legacy learning-progress field on existing SQLite files.

Revision ID: 0011_learning_legacy_lessons
Revises: 0010_cwe_verification_provenance
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0011_learning_legacy_lessons"
down_revision: Union[str, None] = "0010_cwe_verification_provenance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the field only where schema drift removed it from 0008 databases."""
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("learning_progress")}
    if "legacy_completed_lessons" not in columns:
        # SQLite fills pre-existing records with this JSON empty-list default.
        op.add_column(
            "learning_progress",
            sa.Column(
                "legacy_completed_lessons",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'"),
            ),
        )


def downgrade() -> None:
    # This revision reconciles a column that was already part of 0008 on clean
    # databases. Dropping it would therefore destroy valid data on downgrade.
    pass
