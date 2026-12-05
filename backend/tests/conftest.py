import pytest
from fastapi.testclient import TestClient
from datetime import timedelta
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.factory import get_ai_provider
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AuthSession, ChatMessage, ChatSession, User, Workspace, WorkspaceMembership
from app.models.identity import utc_now
from app.security.passwords import hash_password
from app.security.session_tokens import create_csrf_token, hash_session_token

_TEST_PASSWORD = "Synthetic test-only password 42"
_TEST_PASSWORD_HASH = hash_password(_TEST_PASSWORD)


@pytest.fixture(autouse=True)
def isolate_provider_configuration(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_SECRET_KEY", "synthetic-only-test-signing-key-32-bytes")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    # Empty values intentionally override backend/.env so the offline suite
    # cannot discover local provider credentials or make real API calls.
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    yield
    get_settings.cache_clear()
    get_ai_provider.cache_clear()


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        now = utc_now()
        user = User(email="test-owner@example.invalid", password_hash=_TEST_PASSWORD_HASH)
        workspace = Workspace(name="Test workspace")
        seed_db = session_factory()
        seed_db.add_all([user, workspace])
        seed_db.flush()
        membership = WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="owner")
        raw_token = "test-session-token-that-is-never-used-outside-this-test"
        auth_session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        seed_db.add_all([membership, auth_session])
        seed_db.flush()
        csrf_token = create_csrf_token(auth_session, "synthetic-only-test-signing-key-32-bytes")
        workspace_id = workspace.id
        seed_db.commit()
        seed_db.close()
        test_client.cookies.clear()
        test_client.cookies.set(
            "vulnmate_session", raw_token, domain="testserver.local", path="/api"
        )
        test_client.headers.update({
            "Origin": "http://localhost:5173",
            "X-CSRF-Token": csrf_token,
            "X-Workspace-ID": str(workspace_id),
        })
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
