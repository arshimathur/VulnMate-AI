from datetime import datetime, timezone
import getpass
import warnings
from uuid import uuid4

import pytest
from argon2 import extract_parameters
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cli import bootstrap
from app.cli.bootstrap import BootstrapError, create_initial_owner
from app.db.base import Base
from app.models import ChatMessage, ChatSession, User, Workspace, WorkspaceMembership
from app.security.passwords import hash_password, verify_password


@pytest.fixture
def bootstrap_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_password_hash_uses_argon2id_and_verifies():
    plaintext = "Correct Horse Battery Staple 42"
    password_hash = hash_password(plaintext)

    assert extract_parameters(password_hash).type.name == "ID"
    assert password_hash != plaintext
    assert verify_password(plaintext, password_hash)
    assert not verify_password("a different password", password_hash)


def test_successful_bootstrap_creates_owner_membership_and_only_hash(bootstrap_session_factory):
    plaintext = "Synthetic Secure Password 42"
    workspace_id, adopted_count = create_initial_owner(
        bootstrap_session_factory,
        email="  Owner@Example.COM ",
        password=plaintext,
    )

    with bootstrap_session_factory() as session:
        user = session.scalar(select(User))
        workspace = session.get(Workspace, workspace_id)
        membership = session.scalar(select(WorkspaceMembership))

    assert user is not None
    assert user.email == "owner@example.com"
    assert plaintext not in user.password_hash
    assert verify_password(plaintext, user.password_hash)
    assert workspace is not None
    assert workspace.name == "VulnMate Workspace"
    assert membership is not None
    assert membership.user_id == user.id
    assert membership.workspace_id == workspace.id
    assert membership.role == "owner"
    assert adopted_count == 0


def test_duplicate_bootstrap_is_refused_without_creating_records(bootstrap_session_factory):
    create_initial_owner(
        bootstrap_session_factory,
        email="owner@example.com",
        password="Synthetic Secure Password 42",
    )

    with pytest.raises(BootstrapError, match="initial owner already exists"):
        create_initial_owner(
            bootstrap_session_factory,
            email="second@example.com",
            password="Another Secure Password 42",
        )

    with bootstrap_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1
        assert session.scalar(select(func.count()).select_from(Workspace)) == 1
        assert session.scalar(select(func.count()).select_from(WorkspaceMembership)) == 1


@pytest.mark.parametrize("email", ["", "no-at-sign", "name@localhost", "bad address@example.com"])
def test_invalid_email_is_rejected_before_database_changes(bootstrap_session_factory, email):
    with pytest.raises(BootstrapError, match="valid email"):
        create_initial_owner(
            bootstrap_session_factory,
            email=email,
            password="Synthetic Secure Password 42",
        )

    with bootstrap_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_password_prompt_confirms_without_echoing_or_mutating(bootstrap_session_factory):
    calls = iter(["Synthetic Secure Password 42", "different secure password"])
    with pytest.raises(BootstrapError, match="do not match"):
        bootstrap._prompt_password(lambda _prompt: next(calls))

    calls = iter(["short", "short"])
    with pytest.raises(BootstrapError, match="at least 12"):
        bootstrap._prompt_password(lambda _prompt: next(calls))

    with bootstrap_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_password_prompt_fails_closed_if_secure_terminal_input_is_unavailable():
    def echoed_fallback(_prompt):
        warnings.warn("terminal echo may be enabled", getpass.GetPassWarning)
        return "Synthetic Secure Password 42"

    with pytest.raises(getpass.GetPassWarning):
        bootstrap._prompt_password(echoed_fallback)


def test_adoption_defaults_to_no_and_requires_explicit_confirmation():
    assert bootstrap._prompt_adoption(lambda _prompt: "") is False
    assert bootstrap._prompt_adoption(lambda _prompt: "n") is False
    assert bootstrap._prompt_adoption(lambda _prompt: "yes") is True


def test_cli_defaults_legacy_adoption_to_no(
    bootstrap_session_factory, monkeypatch, capsys
):
    with bootstrap_session_factory.begin() as session:
        legacy = ChatSession(title="Keep unowned", mode="beginner")
        session.add(legacy)
        session.flush()
        legacy_id = legacy.id

    answers = iter(["owner@example.com", ""])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(bootstrap.getpass, "getpass", lambda _prompt: "Synthetic Secure Password 42")
    monkeypatch.setattr(bootstrap, "SessionLocal", bootstrap_session_factory)

    assert bootstrap.main() == 0
    output = capsys.readouterr()
    assert "Synthetic Secure Password 42" not in output.out + output.err
    with bootstrap_session_factory() as session:
        saved = session.get(ChatSession, legacy_id)
    assert saved is not None
    assert saved.workspace_id is None


def test_adoption_preserves_legacy_messages_and_linked_chat(bootstrap_session_factory):
    created = datetime(2025, 3, 4, 5, 6, 7, tzinfo=timezone.utc)
    updated = datetime(2025, 3, 5, 6, 7, 8, tzinfo=timezone.utc)
    message_created = datetime(2025, 3, 4, 5, 7, 9, tzinfo=timezone.utc)
    with bootstrap_session_factory.begin() as session:
        existing_workspace = Workspace(name="Existing workspace")
        unowned = ChatSession(
            id=uuid4(), title="Legacy chat", mode="expert", created_at=created, updated_at=updated
        )
        linked = ChatSession(
            id=uuid4(),
            title="Already linked",
            mode="beginner",
            workspace=existing_workspace,
            created_at=created,
            updated_at=updated,
        )
        message = ChatMessage(
            session=unowned,
            role="user",
            content="Synthetic preserved content",
            provider="mock",
            model="mock-v1",
            created_at=message_created,
        )
        session.add_all([existing_workspace, unowned, linked, message])
        session.flush()
        legacy_id, linked_id, message_id = unowned.id, linked.id, message.id

    workspace_id, adopted_count = create_initial_owner(
        bootstrap_session_factory,
        email="owner@example.com",
        password="Synthetic Secure Password 42",
        adopt_legacy_sessions=True,
    )

    with bootstrap_session_factory() as session:
        saved_legacy = session.get(ChatSession, legacy_id)
        saved_linked = session.get(ChatSession, linked_id)
        saved_message = session.get(ChatMessage, message_id)

    assert adopted_count == 1
    assert saved_legacy is not None
    assert saved_legacy.workspace_id == workspace_id
    assert saved_legacy.id == legacy_id
    assert saved_legacy.title == "Legacy chat"
    assert saved_legacy.created_at == created.replace(tzinfo=None)
    assert saved_legacy.updated_at == updated.replace(tzinfo=None)
    assert saved_message is not None
    assert saved_message.id == message_id
    assert saved_message.content == "Synthetic preserved content"
    assert saved_message.created_at == message_created.replace(tzinfo=None)
    assert saved_linked is not None
    assert saved_linked.workspace_id != workspace_id


def test_default_no_does_not_adopt_legacy_sessions(bootstrap_session_factory):
    with bootstrap_session_factory.begin() as session:
        legacy = ChatSession(title="Remain unowned", mode="beginner")
        session.add(legacy)
        session.flush()
        legacy_id = legacy.id

    _, adopted_count = create_initial_owner(
        bootstrap_session_factory,
        email="owner@example.com",
        password="Synthetic Secure Password 42",
        adopt_legacy_sessions=False,
    )

    with bootstrap_session_factory() as session:
        saved = session.get(ChatSession, legacy_id)
    assert adopted_count == 0
    assert saved is not None
    assert saved.workspace_id is None


def test_adoption_failure_rolls_back_owner_workspace_membership_and_chat(
    bootstrap_session_factory, monkeypatch
):
    with bootstrap_session_factory.begin() as session:
        legacy = ChatSession(title="Legacy", mode="beginner")
        session.add(legacy)
        session.flush()
        legacy_id = legacy.id

    original_adoption = bootstrap._adopt_unowned_chat_sessions

    def fail_after_adoption(session, workspace_id):
        original_adoption(session, workspace_id)
        raise SQLAlchemyError("synthetic failure")

    monkeypatch.setattr(bootstrap, "_adopt_unowned_chat_sessions", fail_after_adoption)
    with pytest.raises(SQLAlchemyError):
        create_initial_owner(
            bootstrap_session_factory,
            email="owner@example.com",
            password="Synthetic Secure Password 42",
            adopt_legacy_sessions=True,
        )

    with bootstrap_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
        assert session.scalar(select(func.count()).select_from(Workspace)) == 0
        assert session.scalar(select(func.count()).select_from(WorkspaceMembership)) == 0
        assert session.get(ChatSession, legacy_id).workspace_id is None
