"""Add immutable audit events and last-owner database guards.

Revision ID: 0005_workspace_authorization_audit
Revises: 0004_auth_session_tokens
Create Date: 2026-12-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_workspace_authorization_audit"
down_revision: Union[str, None] = "0004_auth_session_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=80), nullable=True),
        sa.Column("target_id", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_events_workspace_created", "audit_events", ["workspace_id", "created_at"]
    )
    op.create_index("ix_audit_events_actor_created", "audit_events", ["actor_user_id", "created_at"])
    op.create_index("ix_audit_events_type_created", "audit_events", ["event_type", "created_at"])

    # SQLite-level guards keep audit rows append-only even for bulk SQL and
    # preserve the invariant that every workspace has at least one owner.
    op.execute(
        "CREATE TRIGGER trg_audit_events_no_update BEFORE UPDATE ON audit_events "
        "BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_audit_events_no_delete BEFORE DELETE ON audit_events "
        "BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_workspace_keep_owner_on_delete BEFORE DELETE ON workspace_memberships "
        "WHEN OLD.role = 'owner' AND "
        "(SELECT COUNT(*) FROM workspace_memberships "
        " WHERE workspace_id = OLD.workspace_id AND role = 'owner') <= 1 "
        "BEGIN SELECT RAISE(ABORT, 'workspace must retain an owner'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_workspace_keep_owner_on_role_change "
        "BEFORE UPDATE OF role ON workspace_memberships "
        "WHEN OLD.role = 'owner' AND NEW.role <> 'owner' AND "
        "(SELECT COUNT(*) FROM workspace_memberships "
        " WHERE workspace_id = OLD.workspace_id AND role = 'owner') <= 1 "
        "BEGIN SELECT RAISE(ABORT, 'workspace must retain an owner'); END"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_workspace_keep_owner_on_role_change")
    op.execute("DROP TRIGGER IF EXISTS trg_workspace_keep_owner_on_delete")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_delete")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_update")
    op.drop_index("ix_audit_events_type_created", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_created", table_name="audit_events")
    op.drop_index("ix_audit_events_workspace_created", table_name="audit_events")
    op.drop_table("audit_events")
