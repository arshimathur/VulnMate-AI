from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import Asset, AssetScope, AuthorizationEvidence, ScopeRule, User, Workspace, WorkspaceMembership
from app.models.assets import utc_now


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def _workspace_owner(db_session, email):
    user = User(email=email, password_hash="synthetic-hash")
    workspace = Workspace(name=f"{email} workspace")
    db_session.add_all([user, workspace])
    db_session.flush()
    db_session.add(WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="owner"))
    db_session.flush()
    return user, workspace


def test_asset_scope_rule_and_evidence_models_create_with_relationships(db_session):
    user, workspace = _workspace_owner(db_session, "assets@example.invalid")
    asset = Asset(
        workspace_id=workspace.id,
        asset_type="domain",
        canonical_value="example.invalid",
        created_by_user_id=user.id,
    )
    scope = AssetScope(
        workspace_id=workspace.id,
        asset=asset,
        status="draft",
        created_by_user_id=user.id,
        expires_at=utc_now() + timedelta(days=30),
    )
    rule = ScopeRule(scope=scope, rule_type="domain", effect="include", canonical_value="example.invalid")
    evidence = AuthorizationEvidence(
        scope=scope,
        evidence_type="ticket_reference",
        reference_code="SYNTHETIC-123",
        created_by_user_id=user.id,
    )
    db_session.add_all([asset, scope, rule, evidence])
    db_session.commit()

    assert scope.asset is asset
    assert asset.scopes == [scope]
    assert scope.rules == [rule]
    assert scope.evidence == [evidence]
    assert workspace.assets == [asset]
    assert workspace.asset_scopes == [scope]
    assert scope.status == "draft"
    assert asset.status == "active"


def test_asset_duplicate_is_prevented_within_workspace_but_allowed_across_workspaces(db_session):
    first_user, first_workspace = _workspace_owner(db_session, "one@example.invalid")
    second_user, second_workspace = _workspace_owner(db_session, "two@example.invalid")
    db_session.add_all(
        [
            Asset(workspace_id=first_workspace.id, asset_type="domain", canonical_value="example.invalid", created_by_user_id=first_user.id),
            Asset(workspace_id=second_workspace.id, asset_type="domain", canonical_value="example.invalid", created_by_user_id=second_user.id),
        ]
    )
    db_session.commit()
    db_session.add(
        Asset(workspace_id=first_workspace.id, asset_type="domain", canonical_value="example.invalid", created_by_user_id=first_user.id)
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_scope_and_evidence_constraints_reject_invalid_values(db_session):
    user, workspace = _workspace_owner(db_session, "constraints@example.invalid")
    asset = Asset(
        workspace_id=workspace.id,
        asset_type="domain",
        canonical_value="example.invalid",
        created_by_user_id=user.id,
    )
    db_session.add(asset)
    db_session.flush()
    db_session.commit()
    scope = AssetScope(workspace_id=workspace.id, asset_id=asset.id, created_by_user_id=user.id)
    db_session.add(scope)
    db_session.flush()
    db_session.add(ScopeRule(scope_id=scope.id, rule_type="domain", effect="include", canonical_value="*.invalid"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    scope = AssetScope(workspace_id=workspace.id, asset_id=asset.id, created_by_user_id=user.id)
    db_session.add(scope)
    db_session.flush()
    db_session.add_all(
        [
            AuthorizationEvidence(scope_id=scope.id, evidence_type="ticket_reference", reference_code="REF", created_by_user_id=user.id),
            AuthorizationEvidence(scope_id=scope.id, evidence_type="ticket_reference", reference_code="REF", created_by_user_id=user.id),
        ]
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_scope_cannot_reference_asset_from_another_workspace(db_session):
    first_user, first_workspace = _workspace_owner(db_session, "scope-one@example.invalid")
    _, second_workspace = _workspace_owner(db_session, "scope-two@example.invalid")
    asset = Asset(
        workspace_id=first_workspace.id,
        asset_type="ip",
        canonical_value="203.0.113.10",
        created_by_user_id=first_user.id,
    )
    db_session.add(asset)
    db_session.flush()
    db_session.add(
        AssetScope(workspace_id=second_workspace.id, asset_id=asset.id, created_by_user_id=first_user.id)
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_asset_registration_has_no_authorization_scope(db_session):
    user, workspace = _workspace_owner(db_session, "no-scope@example.invalid")
    asset = Asset(
        workspace_id=workspace.id,
        asset_type="web_app",
        canonical_value="https://example.invalid/",
        created_by_user_id=user.id,
    )
    db_session.add(asset)
    db_session.commit()
    assert asset.scopes == []
    assert workspace.asset_scopes == []


def test_active_scope_requires_expiry_and_activation_timestamp(db_session):
    user, workspace = _workspace_owner(db_session, "active-scope@example.invalid")
    db_session.add(
        AssetScope(
            workspace_id=workspace.id,
            status="active",
            created_by_user_id=user.id,
            activated_at=utc_now(),
            expires_at=None,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        AssetScope(
            workspace_id=workspace.id,
            status="active",
            created_by_user_id=user.id,
            expires_at=utc_now() + timedelta(days=1),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_scope_effective_status_expires_without_a_background_job(db_session):
    user, workspace = _workspace_owner(db_session, "expired-scope@example.invalid")
    now = utc_now()
    scope = AssetScope(
        workspace_id=workspace.id,
        status="active",
        created_by_user_id=user.id,
        activated_at=now - timedelta(days=2),
        expires_at=now - timedelta(seconds=1),
    )
    assert scope.effective_status(now=now) == "expired"
    scope.status = "revoked"
    scope.revoked_at = now
    assert scope.effective_status(now=now) == "revoked"

