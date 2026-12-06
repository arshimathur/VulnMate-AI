from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import app
from app.models import AuthSession, ChatSession, LoginAttempt, User, Workspace, WorkspaceMembership
from app.models.identity import utc_now
from app.security.session_tokens import hash_session_token, keyed_identifier_hash
from app.services.auth import InvalidCredentials, LoginRateLimited, login as service_login

ORIGIN = "http://localhost:5173"
PASSWORD = "Synthetic test-only password 42"


def _database_session():
    generator = app.dependency_overrides[get_db]()
    return generator, next(generator)


def test_login_sets_http_only_cookie_and_stores_only_token_hash(client):
    response = client.post(
        "/api/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": " TEST-OWNER@example.invalid ", "password": PASSWORD},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["email"] == "test-owner@example.invalid"
    assert payload["user"]["name"] is None
    assert payload["workspaces"][0]["role"] == "owner"
    assert payload["csrf_token"]
    assert "test-session-token-that-is-never-used-outside-this-test" not in response.text

    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" not in set_cookie
    token = response.cookies.get("vulnmate_session")
    assert token and token not in response.text

    generator, db = _database_session()
    try:
        saved = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_session_token(token)))
        assert saved is not None
        assert saved.token_hash == hash_session_token(token)
        assert token != saved.token_hash
        assert db.scalar(select(AuthSession).where(AuthSession.token_hash == token)) is None
    finally:
        generator.close()


def test_login_uses_same_public_error_for_unknown_and_wrong_password(client, caplog):
    submitted_password = "wrong synthetic password"
    unknown = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "missing@example.invalid", "password": submitted_password},
    )
    wrong = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": submitted_password},
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": "Invalid email or password."}
    assert submitted_password not in caplog.text


def test_login_requires_allowed_origin(client):
    missing = client.post(
        "/api/auth/login", headers={"Origin": ""},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    )
    hostile = client.post(
        "/api/auth/login", headers={"Origin": "https://attacker.invalid"},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    )
    assert missing.status_code == 403
    assert hostile.status_code == 403


def test_login_validation_does_not_echo_password(client):
    oversized_password = "synthetic-secret-value-" + ("x" * 1100)
    response = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": oversized_password},
    )
    assert response.status_code == 422
    assert oversized_password not in response.text


def test_auth_me_returns_safe_identity_and_refreshable_csrf(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {
        "id": body["user"]["id"],
        "email": "test-owner@example.invalid",
        "name": None,
    }
    assert "password_hash" not in response.text
    assert body["csrf_token"]
    client.headers["X-CSRF-Token"] = body["csrf_token"]
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 201


def test_logout_revokes_session_and_clears_cookie(client):
    me = client.get("/api/auth/me").json()
    client.headers["X-CSRF-Token"] = me["csrf_token"]
    token = client.cookies.get("vulnmate_session")
    rejected = client.post("/api/auth/logout", headers={"Origin": ""})
    assert rejected.status_code == 403
    assert client.get("/api/auth/me").status_code == 200
    response = client.post("/api/auth/logout", headers={"Origin": ORIGIN})
    assert response.status_code == 204
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").status_code == 401

    generator, db = _database_session()
    try:
        saved = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_session_token(token)))
        assert saved is not None and saved.revoked_at is not None
    finally:
        generator.close()


def test_expired_revoked_and_tampered_session_tokens_are_rejected(client):
    generator, db = _database_session()
    try:
        user = db.scalar(select(User).where(User.email == "test-owner@example.invalid"))
        assert user is not None
        now = utc_now()
        expired_raw = "synthetic-expired-session-token"
        revoked_raw = "synthetic-revoked-session-token"
        db.add_all([
            AuthSession(
                user_id=user.id,
                token_hash=hash_session_token(expired_raw),
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            ),
            AuthSession(
                user_id=user.id,
                token_hash=hash_session_token(revoked_raw),
                created_at=now,
                expires_at=now + timedelta(hours=1),
                revoked_at=now,
            ),
        ])
        db.commit()
    finally:
        generator.close()

    for token in (expired_raw, revoked_raw, "not-a-session-token"):
        client.cookies.set("vulnmate_session", token, path="/api")
        assert client.get("/api/auth/me").status_code == 401


def test_csrf_is_required_and_bound_to_the_current_session(client):
    first_login = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    ).json()
    first_token = client.cookies.get("vulnmate_session", domain="testserver.local", path="/api")
    second_login = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    ).json()
    second_token = client.cookies.get("vulnmate_session", domain="testserver.local", path="/api")
    assert first_token != second_token

    client.headers["X-CSRF-Token"] = first_login["csrf_token"]
    missing_origin = client.post("/api/chat/sessions", json={"mode": "beginner"}, headers={"Origin": ""})
    assert missing_origin.status_code == 403
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 403

    client.headers["X-CSRF-Token"] = second_login["csrf_token"]
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 201


def test_auth_rate_limit_is_bounded_and_hashes_identifiers(client, monkeypatch):
    monkeypatch.setenv("AUTH_LOGIN_MAX_FAILURES", "3")
    get_settings.cache_clear()
    responses = [
        client.post(
            "/api/auth/login", headers={"Origin": ORIGIN},
            json={"email": "rate-limit@example.invalid", "password": "wrong synthetic password"},
        )
        for _ in range(3)
    ]
    assert [response.status_code for response in responses] == [401, 401, 429]
    assert responses[-1].json() == {"detail": "Too many login attempts. Try again later."}
    repeated = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "rate-limit@example.invalid", "password": "wrong synthetic password"},
    )
    assert repeated.status_code == 429

    generator, db = _database_session()
    try:
        rows = list(db.scalars(select(LoginAttempt)).all())
        assert len(rows) >= 2
        assert all("rate-limit@example.invalid" not in row.login_identifier_hash for row in rows)
        assert all("127.0.0.1" not in (row.source_identifier_hash or "") for row in rows)
        assert any(row.cooldown_until is not None for row in rows)
    finally:
        generator.close()


def test_account_rate_limit_aggregates_synthetic_sources_and_keeps_unknown_errors_generic(client):
    settings = Settings(
        _env_file=None,
        auth_secret_key="synthetic-only-test-signing-key-32-bytes",
        auth_login_max_failures=3,
        auth_login_window_seconds=900,
        auth_login_cooldown_seconds=300,
        auth_login_account_max_failures=3,
        auth_login_account_cooldown_seconds=60,
    )

    def attempt(email: str, source: str) -> str:
        generator, db = _database_session()
        try:
            try:
                service_login(
                    db, settings, email=email, password="synthetic wrong password",
                    source_identifier=source,
                )
            except LoginRateLimited:
                return "limited"
            except InvalidCredentials:
                return "invalid"
            raise AssertionError("Unexpectedly authenticated synthetic credentials.")
        finally:
            generator.close()

    sources = [f"198.51.100.{index}" for index in (10, 11, 12)]
    known_outcomes = [attempt("test-owner@example.invalid", source) for source in sources]
    unknown_outcomes = [attempt("missing-account@example.invalid", source) for source in sources]
    assert known_outcomes == unknown_outcomes == ["invalid", "invalid", "limited"]


def test_account_cooldown_is_fixed_valid_login_bypasses_and_clears_only_account_buckets(client, monkeypatch):
    settings = Settings(
        _env_file=None,
        auth_secret_key="synthetic-only-test-signing-key-32-bytes",
        auth_login_max_failures=3,
        auth_login_window_seconds=900,
        auth_login_cooldown_seconds=300,
        auth_login_account_max_failures=3,
        auth_login_account_cooldown_seconds=60,
    )
    sources = [f"203.0.113.{index}" for index in (20, 21, 22)]

    def service_attempt(email: str, password: str, source: str):
        generator, db = _database_session()
        try:
            return service_login(db, settings, email=email, password=password, source_identifier=source)
        finally:
            generator.close()

    for index, source in enumerate(sources):
        if index < 2:
            with pytest.raises(InvalidCredentials):
                service_attempt("test-owner@example.invalid", "synthetic wrong password", source)
        else:
            with pytest.raises(LoginRateLimited):
                service_attempt("test-owner@example.invalid", "synthetic wrong password", source)

    secret = settings.auth_secret
    account_hash = keyed_identifier_hash(secret, "login", "test-owner@example.invalid")
    aggregate_source_hash = keyed_identifier_hash(secret, "scope", "account-aggregate")
    current_source_hash = keyed_identifier_hash(secret, "source", sources[0])
    source_bucket_hash = keyed_identifier_hash(secret, "source-bucket", sources[0])
    source_scope_hash = keyed_identifier_hash(secret, "scope", "all")

    generator, db = _database_session()
    try:
        aggregate = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == aggregate_source_hash,
        ))
        fixed_cooldown_until = aggregate.cooldown_until
        assert aggregate.failure_count == 3 and fixed_cooldown_until is not None
    finally:
        generator.close()

    # Further failures from a new IP receive a generic limit response but do
    # not slide the account cooldown deadline.
    with pytest.raises(LoginRateLimited):
        service_attempt("test-owner@example.invalid", "synthetic wrong password", "203.0.113.99")
    generator, db = _database_session()
    try:
        aggregate = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == aggregate_source_hash,
        ))
        assert aggregate.cooldown_until == fixed_cooldown_until
        account_source = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == current_source_hash,
        ))
        source_bucket = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == source_bucket_hash,
            LoginAttempt.source_identifier_hash == source_scope_hash,
        ))
        assert account_source.failure_count == 1
        assert source_bucket.failure_count == 1
    finally:
        generator.close()

    # Build an unrelated source-wide cooldown on the current source by using
    # distinct account identifiers. A later valid owner login must not clear it.
    with pytest.raises(InvalidCredentials):
        service_attempt("other-one@example.invalid", "synthetic wrong password", sources[0])
    with pytest.raises(LoginRateLimited):
        service_attempt("other-two@example.invalid", "synthetic wrong password", sources[0])

    # Correct credentials pass during the aggregate cooldown. Only the
    # account aggregate and this account/source pair reset; source-wide state
    # and other source pairs remain untouched.
    service_attempt("test-owner@example.invalid", PASSWORD, sources[0])
    generator, db = _database_session()
    try:
        aggregate = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == aggregate_source_hash,
        ))
        account_source = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == current_source_hash,
        ))
        source_bucket = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == source_bucket_hash,
            LoginAttempt.source_identifier_hash == source_scope_hash,
        ))
        other_source_pair = db.scalar(select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash == keyed_identifier_hash(settings.auth_secret, "source", sources[1]),
        ))
        assert aggregate.failure_count == 0 and aggregate.cooldown_until is None
        assert account_source.failure_count == 0 and account_source.cooldown_until is None
        assert source_bucket.failure_count == 3 and source_bucket.cooldown_until is not None
        assert other_source_pair.failure_count == 1
    finally:
        generator.close()


def test_account_cooldown_expires_without_permanent_lockout(client, monkeypatch):
    settings = Settings(
        _env_file=None,
        auth_secret_key="synthetic-only-test-signing-key-32-bytes",
        auth_login_max_failures=10,
        auth_login_account_max_failures=3,
        auth_login_account_cooldown_seconds=60,
        auth_login_cooldown_seconds=300,
    )
    import app.services.auth as auth_service

    actual_utc_now = auth_service.utc_now
    offset_seconds = 0
    monkeypatch.setattr(
        auth_service, "utc_now", lambda: actual_utc_now() + timedelta(seconds=offset_seconds)
    )
    for index in range(3):
        generator, db = _database_session()
        try:
            if index < 2:
                with pytest.raises(InvalidCredentials):
                    service_login(
                        db, settings, email="expired-cooldown@example.invalid",
                        password="synthetic wrong password", source_identifier=f"192.0.2.{index + 1}",
                    )
            else:
                with pytest.raises(LoginRateLimited):
                    service_login(
                        db, settings, email="expired-cooldown@example.invalid",
                        password="synthetic wrong password", source_identifier=f"192.0.2.{index + 1}",
                    )
        finally:
            generator.close()

    offset_seconds = 61
    # Once the fixed deadline has passed, an unknown account returns to the
    # same generic invalid-credentials result instead of remaining locked.
    generator, db = _database_session()
    try:
        with pytest.raises(InvalidCredentials):
            service_login(
                db, settings, email="expired-cooldown@example.invalid",
                password="synthetic wrong password", source_identifier="192.0.2.99",
            )
    finally:
        generator.close()


def test_login_cooldown_expires_instead_of_permanently_locking(client, monkeypatch):
    monkeypatch.setenv("AUTH_LOGIN_MAX_FAILURES", "3")
    monkeypatch.setenv("AUTH_LOGIN_COOLDOWN_SECONDS", "30")
    get_settings.cache_clear()
    for _ in range(3):
        client.post(
            "/api/auth/login", headers={"Origin": ORIGIN},
            json={"email": "test-owner@example.invalid", "password": "wrong synthetic password"},
        )

    import app.services.auth as auth_service

    actual_utc_now = auth_service.utc_now
    monkeypatch.setattr(auth_service, "utc_now", lambda: actual_utc_now() + timedelta(seconds=31))
    after_expiry = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": "synthetic wrong password"},
    )
    assert after_expiry.status_code == 401
    success = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    )
    assert success.status_code == 200


def test_chat_requires_auth_and_workspace_membership(client):
    sid = client.post("/api/chat/sessions", json={"mode": "beginner"}).json()["id"]
    generator, db = _database_session()
    try:
        other_user = User(email="other@example.invalid", password_hash="unused")
        other_workspace = Workspace(name="Other workspace")
        db.add_all([other_user, other_workspace])
        db.flush()
        db.add(WorkspaceMembership(user_id=other_user.id, workspace_id=other_workspace.id, role="owner"))
        outside_session = ChatSession(title="Private outside chat", mode="expert", workspace_id=other_workspace.id)
        unowned_session = ChatSession(title="Unowned legacy chat", mode="beginner", workspace_id=None)
        db.add_all([outside_session, unowned_session])
        db.flush()
        outside_id, unowned_id, outside_workspace_id = outside_session.id, unowned_session.id, other_workspace.id
        db.commit()
    finally:
        generator.close()

    assert client.get("/api/chat/sessions").status_code == 200
    assert all(row["id"] != str(outside_id) for row in client.get("/api/chat/sessions").json())
    assert client.get(f"/api/chat/sessions/{outside_id}").status_code == 404
    assert client.get(f"/api/chat/sessions/{unowned_id}").status_code == 404
    assert client.get("/api/chat/sessions", headers={"X-Workspace-ID": str(outside_workspace_id)}).status_code == 404

    client.cookies.clear()
    assert client.get("/api/chat/sessions").status_code == 401
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/ai/status").status_code == 200


def test_login_fails_closed_without_auth_secret(client, monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "")
    get_settings.cache_clear()
    response = client.post(
        "/api/auth/login", headers={"Origin": ORIGIN},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is not configured."}


def test_production_configuration_requires_secret_and_secure_cookie(monkeypatch):
    for key in (
        "APP_ENV", "AUTH_SECRET_KEY", "AUTH_COOKIE_SECURE", "AUTH_COOKIE_SAMESITE",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", auth_cookie_secure=True, auth_secret_key=None)
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            app_env="production",
            auth_secret_key="synthetic-test-production-key-32chars",
            auth_cookie_secure=False,
        )
    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_secret_key="synthetic-test-production-key-32chars",
        auth_cookie_secure=True,
        cors_origins="https://app.example.invalid",
    )
    assert settings.auth_cookie_secure is True


def test_production_configuration_rejects_unsafe_cors_origins():
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", auth_secret_key="synthetic-test-production-key-32chars", auth_cookie_secure=True, cors_origins="*")
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", auth_secret_key="synthetic-test-production-key-32chars", auth_cookie_secure=True, cors_origins="http://app.example.invalid")
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", auth_secret_key="synthetic-test-production-key-32chars", auth_cookie_secure=True, cors_origins="https://app.example.invalid/path")


def test_production_login_sets_secure_cookie(client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "synthetic-test-production-key-32chars")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.invalid")
    get_settings.cache_clear()
    response = client.post(
        "/api/auth/login", headers={"Origin": "https://app.example.invalid"},
        json={"email": "test-owner@example.invalid", "password": PASSWORD},
    )
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_registration_creates_owner_workspace_and_authenticated_session(client, caplog):
    from app.models import AuditEvent
    from app.security.passwords import verify_password

    password = "Example-Strong-Pass-42!"
    response = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json={
        "name": "  Jordan Example  ",
        "email": " JORDAN@Example.Invalid ",
        "password": password,
        "password_confirmation": password,
    })

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "jordan@example.invalid"
    assert body["user"]["name"] == "Jordan Example"
    assert len(body["workspaces"]) == 1
    workspace = body["workspaces"][0]
    assert workspace["name"] == "Jordan Example's workspace"
    assert workspace["role"] == "owner"
    assert body["csrf_token"]
    assert "password_hash" not in response.text and password not in response.text
    assert password not in caplog.text
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    raw_token = response.cookies.get("vulnmate_session")
    assert raw_token and raw_token not in response.text

    generator, db = _database_session()
    try:
        user = db.scalar(select(User).where(User.email == "jordan@example.invalid"))
        assert user is not None and user.name == "Jordan Example"
        assert user.password_hash != password and verify_password(password, user.password_hash)
        membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == user.id))
        assert membership is not None and membership.workspace_id.hex == workspace["id"].replace("-", "")
        assert membership.role == "owner"
        assert len(user.memberships) == 1 and len(user.auth_sessions) == 1
        assert user.auth_sessions[0].token_hash == hash_session_token(raw_token)
        assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "auth.registration.succeeded")) is not None
    finally:
        generator.close()

    client.headers["X-CSRF-Token"] = body["csrf_token"]
    client.headers["X-Workspace-ID"] = workspace["id"]
    assert client.get("/api/auth/me").json()["user"]["name"] == "Jordan Example"
    assert client.post("/api/chat/sessions", json={"mode": "beginner"}).status_code == 201


@pytest.mark.parametrize(("field", "value"), [
    ("name", "  "),
    ("email", "not-an-email"),
    ("password", "weak"),
    ("password", "lowercase-only-password"),
])
def test_registration_rejects_invalid_fields_without_echo_or_partial_records(client, field, value):
    payload = {
        "name": "Synthetic User",
        "email": "new-user@example.invalid",
        "password": "Example-Strong-Pass-42!",
        "password_confirmation": "Example-Strong-Pass-42!",
    }
    payload[field] = value
    response = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json=payload)
    assert response.status_code == 422
    assert value not in response.text
    assert "Example-Strong-Pass-42!" not in response.text
    generator, db = _database_session()
    try:
        assert db.scalar(select(User).where(User.email == "new-user@example.invalid")) is None
    finally:
        generator.close()


def test_registration_rejects_password_confirmation_and_client_supplied_roles(client):
    payload = {
        "name": "Synthetic User", "email": "new-user@example.invalid",
        "password": "Example-Strong-Pass-42!", "password_confirmation": "Different-Strong-Pass-51!",
    }
    mismatch = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json=payload)
    assert mismatch.status_code == 422
    assert "Example-Strong-Pass-42!" not in mismatch.text
    assert "Different-Strong-Pass-51!" not in mismatch.text

    payload["password_confirmation"] = payload["password"]
    payload["role"] = "owner"
    role = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json=payload)
    assert role.status_code == 422
    assert "owner" not in role.text


def test_registration_duplicate_email_is_case_insensitive_and_clear(client):
    password = "Example-Strong-Pass-42!"
    first = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json={
        "name": "Jordan", "email": "jordan@example.invalid", "password": password,
        "password_confirmation": password,
    })
    duplicate = client.post("/api/auth/register", headers={"Origin": ORIGIN}, json={
        "name": "Another Jordan", "email": " JORDAN@EXAMPLE.INVALID ", "password": password,
        "password_confirmation": password,
    })
    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "An account with this email already exists. Sign in instead."}
    assert password not in duplicate.text

    generator, db = _database_session()
    try:
        assert db.query(User).filter(User.email == "jordan@example.invalid").count() == 1
        assert db.query(Workspace).filter(Workspace.name == "Jordan's workspace").count() == 1
    finally:
        generator.close()


def test_registration_requires_allowed_origin(client):
    password = "Example-Strong-Pass-42!"
    response = client.post("/api/auth/register", headers={"Origin": "https://attacker.invalid"}, json={
        "name": "Synthetic User", "email": "new-user@example.invalid", "password": password,
        "password_confirmation": password,
    })
    assert response.status_code == 403
    generator, db = _database_session()
    try:
        assert db.scalar(select(User).where(User.email == "new-user@example.invalid")) is None
    finally:
        generator.close()


def test_concurrent_duplicate_registration_creates_only_one_account(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.base import Base
    from app.services.auth import DuplicateAccount, register_user

    database_path = tmp_path / "concurrent-registration.sqlite"
    engine = create_engine(f"sqlite:///{database_path}", connect_args={"timeout": 10})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    password = "Example-Strong-Pass-42!"
    settings = get_settings()

    def create_account():
        with session_factory() as db:
            try:
                register_user(
                    db, settings, name="Concurrent User", email="concurrent@example.invalid", password=password,
                )
                return "created"
            except DuplicateAccount:
                return "duplicate"

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: create_account(), range(2)))
        assert sorted(results) == ["created", "duplicate"]
        with session_factory() as db:
            assert db.query(User).filter(User.email == "concurrent@example.invalid").count() == 1
            assert db.query(Workspace).filter(Workspace.name == "Concurrent User's workspace").count() == 1
            user = db.scalar(select(User).where(User.email == "concurrent@example.invalid"))
            assert user is not None and len(user.memberships) == 1 and user.memberships[0].role == "owner"
            assert len(user.auth_sessions) == 1
    finally:
        engine.dispose()
