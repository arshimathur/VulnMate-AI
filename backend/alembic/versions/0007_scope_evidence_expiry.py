"""Require current, expiring evidence for direct scope activation.

Revision ID: 0007_scope_evidence_expiry
Revises: 0006_assets_scopes
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007_scope_evidence_expiry"
down_revision: Union[str, None] = "0006_assets_scopes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_activation_trigger(*, require_expiry: bool) -> None:
    if require_expiry:
        evidence_guard = (
            "NOT EXISTS (SELECT 1 FROM authorization_evidence WHERE scope_id = NEW.id "
            "AND expires_at IS NOT NULL AND julianday(expires_at) > julianday('now') "
            "AND (valid_from IS NULL OR julianday(valid_from) <= julianday('now'))) OR "
            "EXISTS (SELECT 1 FROM authorization_evidence WHERE scope_id = NEW.id AND "
            "(expires_at IS NULL OR julianday(expires_at) <= julianday('now') OR "
            "(valid_from IS NOT NULL AND julianday(valid_from) > julianday('now'))))"
        )
    else:
        evidence_guard = (
            "NOT EXISTS (SELECT 1 FROM authorization_evidence WHERE scope_id = NEW.id "
            "AND (valid_from IS NULL OR julianday(valid_from) <= julianday('now')) "
            "AND (expires_at IS NULL OR julianday(expires_at) > julianday('now')) "
            "AND (expires_at IS NULL OR julianday(expires_at) >= "
            "julianday((SELECT expires_at FROM asset_scopes WHERE id = NEW.id))))"
        )
    op.execute(
        "CREATE TRIGGER trg_asset_scopes_activation_requires_basis "
        "BEFORE UPDATE OF status ON asset_scopes "
        "WHEN OLD.status = 'draft' AND NEW.status = 'active' AND ("
        "NOT EXISTS (SELECT 1 FROM scope_rules WHERE scope_id = NEW.id AND effect = 'include') OR "
        f"{evidence_guard}"
        ") BEGIN SELECT RAISE(ABORT, 'scope requires an include rule and current evidence'); END"
    )


def upgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_activation_requires_basis")
    # Evidence must be current and have an expiry, but need not outlast the scope.
    _create_activation_trigger(require_expiry=True)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_asset_scopes_activation_requires_basis")
    # Restore the 0006 behavior when downgrading.
    _create_activation_trigger(require_expiry=False)
