from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AuthSession, LoginAttempt, User, Workspace, WorkspaceMembership
from app.models.identity import utc_now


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
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_identity_models_create_and_normalize_user_email(db_session):
    user = User(email="  User@Example.COM ", password_hash="$argon2id$test-hash")
    workspace = Workspace(name="Local workspace")
    membership = WorkspaceMembership(user=user, workspace=workspace, role="owner")
    db_session.add_all([user, workspace, membership])
    db_session.commit()

    assert user.email == "user@example.com"
    assert user.password_hash == "$argon2id$test-hash"
    assert membership in user.memberships
    assert membership in workspace.memberships


def test_normalized_email_is_unique(db_session):
    db_session.add(User(email="Analyst@Example.com", password_hash="hash-one"))
    db_session.commit()
    db_session.add(User(email=" analyst@example.COM ", password_hash="hash-two"))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_membership_is_unique_per_user_and_workspace(db_session):
    user = User(email="owner@example.com", password_hash="hash")
    workspace = Workspace(name="Team")
    db_session.add_all([user, workspace])
    db_session.flush()
    db_session.add(WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="owner"))
    db_session.commit()
    db_session.add(WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="member"))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize("missing_parent", ["user", "workspace"])
def test_membership_requires_existing_user_and_workspace(db_session, missing_parent):
    user_id = uuid4()
    workspace_id = uuid4()
    if missing_parent == "user":
        workspace = Workspace(id=workspace_id, name="Existing workspace")
        db_session.add(workspace)
        db_session.flush()
    else:
        user = User(id=user_id, email="member@example.com", password_hash="hash")
        db_session.add(user)
        db_session.flush()

    db_session.add(WorkspaceMembership(user_id=user_id, workspace_id=workspace_id, role="member"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_membership_role_is_constrained(db_session):
    user = User(email="member@example.com", password_hash="hash")
    workspace = Workspace(name="Team")
    db_session.add_all([user, workspace])
    db_session.flush()
    db_session.add(WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="admin"))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_auth_session_expiry_and_revocation_persist(db_session):
    user = User(email="session@example.com", password_hash="hash")
    db_session.add(user)
    db_session.flush()
    now = utc_now()
    auth_session = AuthSession(
        user_id=user.id,
        created_at=now,
        expires_at=now - timedelta(minutes=1),
        revoked_at=now,
    )
    db_session.add(auth_session)
    db_session.commit()

    saved = db_session.scalar(select(AuthSession).where(AuthSession.id == auth_session.id))
    assert saved is not None
    assert saved.user_id == user.id
    assert saved.expires_at is not None
    assert saved.revoked_at is not None


def test_login_attempt_hashes_and_cooldown_persist(db_session):
    cooldown = utc_now() + timedelta(minutes=10)
    attempt = LoginAttempt(
        login_identifier_hash="a" * 64,
        source_identifier_hash="b" * 64,
        failure_count=4,
        cooldown_until=cooldown,
    )
    db_session.add(attempt)
    db_session.commit()

    saved = db_session.scalar(select(LoginAttempt).where(LoginAttempt.id == attempt.id))
    assert saved is not None
    assert saved.login_identifier_hash == "a" * 64
    assert saved.source_identifier_hash == "b" * 64
    assert saved.failure_count == 4
    assert saved.cooldown_until is not None
