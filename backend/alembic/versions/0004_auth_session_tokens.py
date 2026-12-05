"""Store opaque authentication token hashes.

Revision ID: 0004_auth_session_tokens
Revises: 0003_identity_foundation
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_auth_session_tokens"
down_revision: Union[str, None] = "0003_identity_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing session rows remain intact and cannot authenticate until they
    # have a token hash (new sessions always set one).
    op.add_column("auth_sessions", sa.Column("token_hash", sa.String(length=64), nullable=True))
    op.create_index("uq_auth_sessions_token_hash", "auth_sessions", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_auth_sessions_token_hash", table_name="auth_sessions")
    op.drop_column("auth_sessions", "token_hash")
