"""Add private beta workspace invitations.

Revision ID: 0013_workspace_invitations
Revises: 0012_user_display_name
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_workspace_invitations"
down_revision: Union[str, None] = "0012_user_display_name"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_invitations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invited_email", sa.String(length=320), nullable=False),
        sa.Column("invited_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), server_default="member", nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('owner', 'member')", name="ck_workspace_invitations_role"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_workspace_invitations_token_hash"),
    )
    op.create_index(
        "ix_workspace_invitations_workspace_created",
        "workspace_invitations", ["workspace_id", "created_at"],
    )
    op.create_index(
        "ix_workspace_invitations_email_workspace",
        "workspace_invitations", ["invited_email", "workspace_id"],
    )
    op.create_index(
        "ix_workspace_invitations_expiry", "workspace_invitations", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_workspace_invitations_expiry", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_email_workspace", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_workspace_created", table_name="workspace_invitations")
    op.drop_table("workspace_invitations")
