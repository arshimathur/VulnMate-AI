"""Add workspace assets and explicit authorization-scope metadata.

Revision ID: 0006_assets_scopes
Revises: 0005_workspace_authorization_audit
Create Date: 2026-12-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_assets_scopes"
down_revision: Union[str, None] = "0005_workspace_authorization_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("asset_type", sa.String(length=20), nullable=False),
        sa.Column("canonical_value", sa.String(length=2048), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("asset_type IN ('domain', 'ip', 'web_app')", name="ck_assets_asset_type"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_assets_status"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "canonical_value", "asset_type", name="uq_assets_workspace_value_type"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_assets_workspace_id_id"),
    )
    op.create_index("ix_assets_workspace_status_type", "assets", ["workspace_id", "status", "asset_type"])

    op.create_table(
        "asset_scopes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("asset_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("private_network_acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("private_network_acknowledged_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'active', 'revoked')", name="ck_asset_scopes_status"),
        sa.CheckConstraint("status <> 'active' OR expires_at IS NOT NULL", name="ck_asset_scopes_active_requires_expiry"),
        sa.CheckConstraint("status = 'draft' OR activated_at IS NOT NULL", name="ck_asset_scopes_transition_has_activation_time"),
        sa.CheckConstraint("status <> 'revoked' OR revoked_at IS NOT NULL", name="ck_asset_scopes_revocation_has_time"),
        sa.CheckConstraint(
            "(private_network_acknowledged_at IS NULL AND private_network_acknowledged_by_user_id IS NULL) "
            "OR (private_network_acknowledged_at IS NOT NULL AND private_network_acknowledged_by_user_id IS NOT NULL)",
            name="ck_asset_scopes_private_ack_pair",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["private_network_acknowledged_by_user_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "asset_id"], ["assets.workspace_id", "assets.id"],
            name="fk_asset_scopes_asset_same_workspace", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_asset_scopes_workspace_status", "asset_scopes", ["workspace_id", "status"])
    op.create_index("ix_asset_scopes_asset_status", "asset_scopes", ["asset_id", "status"])

    op.create_table(
        "scope_rules",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("scope_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rule_type", sa.String(length=20), nullable=False),
        sa.Column("effect", sa.String(length=10), nullable=False),
        sa.Column("canonical_value", sa.String(length=2048), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rule_type IN ('domain', 'ip', 'cidr', 'web_url')", name="ck_scope_rules_type"),
        sa.CheckConstraint("effect IN ('include', 'exclude')", name="ck_scope_rules_effect"),
        sa.CheckConstraint("canonical_value NOT LIKE '%*%'", name="ck_scope_rules_no_wildcard"),
        sa.ForeignKeyConstraint(["scope_id"], ["asset_scopes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope_id", "effect", "rule_type", "canonical_value", name="uq_scope_rules_scope_effect_value"),
    )
    op.create_index("ix_scope_rules_scope_effect", "scope_rules", ["scope_id", "effect"])

    op.create_table(
        "authorization_evidence",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("scope_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("evidence_type", sa.String(length=30), nullable=False),
        sa.Column("reference_code", sa.String(length=255), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "evidence_type IN ('contract_reference', 'ticket_reference', 'email_reference', 'other_reference')",
            name="ck_authorization_evidence_type",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["scope_id"], ["asset_scopes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope_id", "evidence_type", "reference_code", name="uq_authorization_evidence_reference"),
    )
    op.create_index(
        "ix_authorization_evidence_scope_expiry", "authorization_evidence", ["scope_id", "expires_at"]
    )

    # Archive is blocked while any linked scope remains active and unexpired.
    # This is a data invariant; scope existence itself never grants authority.
    op.execute(
        "CREATE TRIGGER trg_assets_no_archive_with_active_scope "
        "BEFORE UPDATE OF status ON assets "
        "WHEN OLD.status <> 'archived' AND NEW.status = 'archived' AND EXISTS ("
        "SELECT 1 FROM asset_scopes "
        "WHERE asset_scopes.asset_id = OLD.id AND asset_scopes.status = 'active' "
        "AND (asset_scopes.expires_at IS NULL OR julianday(asset_scopes.expires_at) > julianday('now'))"
        ") BEGIN SELECT RAISE(ABORT, 'asset has an active scope'); END"
    )
    # Active authorization records are immutable except for one-way revocation.
    op.execute(
        "CREATE TRIGGER trg_asset_scopes_active_immutable "
        "BEFORE UPDATE ON asset_scopes WHEN OLD.status = 'active' AND ("
        "NEW.id IS NOT OLD.id OR NEW.workspace_id IS NOT OLD.workspace_id OR "
        "NEW.asset_id IS NOT OLD.asset_id OR NEW.expires_at IS NOT OLD.expires_at OR "
        "NEW.created_by_user_id IS NOT OLD.created_by_user_id OR "
        "NEW.activated_at IS NOT OLD.activated_at OR NEW.created_at IS NOT OLD.created_at OR "
        "NEW.private_network_acknowledged_at IS NOT OLD.private_network_acknowledged_at OR "
        "NEW.private_network_acknowledged_by_user_id IS NOT OLD.private_network_acknowledged_by_user_id OR "
        "NEW.status NOT IN ('active', 'revoked') OR "
        "(NEW.status = 'active' AND NEW.revoked_at IS NOT OLD.revoked_at) OR "
        "(NEW.status = 'revoked' AND NEW.revoked_at IS NULL)"
        ") BEGIN SELECT RAISE(ABORT, 'active scopes are immutable'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_asset_scopes_revoked_immutable "
        "BEFORE UPDATE ON asset_scopes WHEN OLD.status = 'revoked' "
        "BEGIN SELECT RAISE(ABORT, 'revoked scopes are immutable'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_asset_scopes_start_as_draft "
        "BEFORE INSERT ON asset_scopes WHEN NEW.status <> 'draft' "
        "BEGIN SELECT RAISE(ABORT, 'scopes must start as drafts'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_asset_scopes_activation_requires_basis "
        "BEFORE UPDATE OF status ON asset_scopes "
        "WHEN OLD.status = 'draft' AND NEW.status = 'active' AND ("
        "NOT EXISTS (SELECT 1 FROM scope_rules WHERE scope_id = NEW.id AND effect = 'include') OR "
        "NOT EXISTS (SELECT 1 FROM authorization_evidence WHERE scope_id = NEW.id "
        "AND (valid_from IS NULL OR julianday(valid_from) <= julianday('now')) "
        "AND (expires_at IS NULL OR julianday(expires_at) > julianday('now')) "
        "AND (expires_at IS NULL OR julianday(expires_at) >= julianday((SELECT expires_at FROM asset_scopes WHERE id = NEW.id))))"
        ") BEGIN SELECT RAISE(ABORT, 'scope requires an include rule and current evidence'); END"
    )
    for table in ("scope_rules", "authorization_evidence"):
        for operation in ("INSERT", "UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER trg_{table}_{operation.lower()}_draft_only "
                f"BEFORE {operation} ON {table} "
                f"WHEN EXISTS (SELECT 1 FROM asset_scopes WHERE id = "
                f"{'NEW' if operation != 'DELETE' else 'OLD'}.scope_id AND status <> 'draft') "
                f"BEGIN SELECT RAISE(ABORT, 'scope contents are immutable'); END"
            )


def downgrade() -> None:
    for table in ("scope_rules", "authorization_evidence"):
        for operation in ("insert", "update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_{operation}_draft_only")
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_revoked_immutable")
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_activation_requires_basis")
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_start_as_draft")
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_active_immutable")
    op.execute("DROP TRIGGER IF EXISTS trg_assets_no_archive_with_active_scope")
    op.drop_index("ix_authorization_evidence_scope_expiry", table_name="authorization_evidence")
    op.drop_table("authorization_evidence")
    op.drop_index("ix_scope_rules_scope_effect", table_name="scope_rules")
    op.drop_table("scope_rules")
    op.drop_index("ix_asset_scopes_asset_status", table_name="asset_scopes")
    op.drop_index("ix_asset_scopes_workspace_status", table_name="asset_scopes")
    op.drop_table("asset_scopes")
    op.drop_index("ix_assets_workspace_status_type", table_name="assets")
    op.drop_table("assets")
