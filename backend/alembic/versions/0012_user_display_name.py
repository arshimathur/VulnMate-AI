"""Persist user-provided display names.

Revision ID: 0012_user_display_name
Revises: 0011_learning_legacy_lessons
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_user_display_name"
down_revision: Union[str, None] = "0011_learning_legacy_lessons"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("name", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "name")
