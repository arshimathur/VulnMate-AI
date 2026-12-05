"""Login, opaque session, and bounded login-rate-limit services."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets
from uuid import UUID

from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.identity import AuthSession, LoginAttempt, User, WorkspaceMembership, utc_now
from app.services.audit import record_audit_event
from app.security.passwords import verify_password
from app.security.session_tokens import (
    AuthSecretUnavailable,
    create_csrf_token,
    hash_session_token,
    keyed_identifier_hash,
    require_auth_secret,
)

_DUMMY_PASSWORD_HASH = PasswordHasher().hash(secrets.token_urlsafe(32))


class InvalidCredentials(Exception):
    """Same public failure for unknown, inactive, or incorrectly-authenticated users."""


class LoginRateLimited(Exception):
    """A bounded account or source login cooldown is active."""


@dataclass(frozen=True)
class LoginBucket:
    login_identifier_hash: str
    source_identifier_hash: str
    max_failures: int
    cooldown_seconds: int


class AuthConfigurationError(Exception):
    """Authentication configuration is missing or invalid."""


@dataclass(frozen=True)
class LoginResult:
    user: User
    auth_session: AuthSession
    raw_session_token: str
    csrf_token: str
    memberships: list[WorkspaceMembership]


@dataclass(frozen=True)
class AuthContext:
    user: User
    auth_session: AuthSession


def _login_buckets(
    secret: str, normalized_email: str, source: str, settings: Settings
) -> tuple[LoginBucket, LoginBucket, LoginBucket]:
    account_hash = keyed_identifier_hash(secret, "login", normalized_email)
    source_hash = keyed_identifier_hash(secret, "source", source)
    account_source_bucket = LoginBucket(
        account_hash,
        source_hash,
        settings.auth_login_max_failures,
        settings.auth_login_cooldown_seconds,
    )
    account_scope_hash = keyed_identifier_hash(secret, "scope", "account-aggregate")
    account_bucket = LoginBucket(
        account_hash,
        account_scope_hash,
        settings.auth_login_account_max_failures,
        settings.auth_login_account_cooldown_seconds,
    )
    source_bucket = LoginBucket(
        keyed_identifier_hash(secret, "source-bucket", source),
        keyed_identifier_hash(secret, "scope", "all"),
        settings.auth_login_max_failures,
        settings.auth_login_cooldown_seconds,
    )
    return account_source_bucket, account_bucket, source_bucket


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _active_cooldown(db: Session, buckets: tuple[LoginBucket, ...], now: datetime) -> bool:
    for bucket in buckets:
        row = db.scalar(
            select(LoginAttempt).where(
                LoginAttempt.login_identifier_hash == bucket.login_identifier_hash,
                LoginAttempt.source_identifier_hash == bucket.source_identifier_hash,
            )
        )
        if row and row.cooldown_until and _as_utc(row.cooldown_until) > now:
            return True
    return False


def _record_failure(
    db: Session,
    buckets: tuple[LoginBucket, ...],
    settings: Settings,
    now: datetime,
) -> bool:
    locked = False
    for bucket in buckets:
        row = db.scalar(
            select(LoginAttempt).where(
                LoginAttempt.login_identifier_hash == bucket.login_identifier_hash,
                LoginAttempt.source_identifier_hash == bucket.source_identifier_hash,
            )
        )
        if row is None:
            row = LoginAttempt(
                login_identifier_hash=bucket.login_identifier_hash,
                source_identifier_hash=bucket.source_identifier_hash,
                failure_count=0,
                window_started_at=now,
                last_attempt_at=now,
            )
            db.add(row)
            db.flush()
        cooldown = _as_utc(row.cooldown_until) if row.cooldown_until else None
        window_start = _as_utc(row.window_started_at)
        if cooldown and cooldown > now:
            locked = True
            continue
        if cooldown or now - window_start >= timedelta(seconds=settings.auth_login_window_seconds):
            row.failure_count = 0
            row.window_started_at = now
            row.cooldown_until = None
        row.failure_count += 1
        row.last_attempt_at = now
        if row.failure_count >= bucket.max_failures:
            # Set the cooldown once. Calls during it are rejected before this
            # function runs, so repeated traffic cannot slide the deadline.
            row.cooldown_until = now + timedelta(seconds=bucket.cooldown_seconds)
            locked = True
    return locked


def _clear_account_failures(
    db: Session, account_hash: str, account_source_hash: str, account_scope_hash: str, now: datetime
) -> None:
    rows = db.scalars(
        select(LoginAttempt).where(
            LoginAttempt.login_identifier_hash == account_hash,
            LoginAttempt.source_identifier_hash.in_((account_source_hash, account_scope_hash)),
        )
    ).all()
    for row in rows:
        row.failure_count = 0
        row.window_started_at = now
        row.last_attempt_at = now
        row.cooldown_until = None


def login(
    db: Session,
    settings: Settings,
    *,
    email: str,
    password: str,
    source_identifier: str | None,
) -> LoginResult:
    try:
        secret = require_auth_secret(settings)
    except AuthSecretUnavailable as exc:
        raise AuthConfigurationError from exc

    # SQLite's deferred transactions can lose concurrent counter updates.
    # Acquire its write reservation before checking/updating the rate buckets
    # so multiple local workers serialize these short login transactions.
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")

    normalized_email = email.strip().casefold()
    # Do not trust X-Forwarded-For here. Only the direct peer address is used.
    source = source_identifier or "unknown-source"
    buckets = _login_buckets(secret, normalized_email, source, settings)
    now = utc_now()

    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        valid = False
    else:
        password_valid = verify_password(password, user.password_hash)
        valid = password_valid and user.is_active

    if not valid:
        if _active_cooldown(db, buckets, now):
            db.rollback()
            raise LoginRateLimited
        limited = _record_failure(db, buckets, settings, now)
        db.commit()
        if limited:
            raise LoginRateLimited
        raise InvalidCredentials

    _clear_account_failures(
        db,
        buckets[0].login_identifier_hash,
        buckets[0].source_identifier_hash,
        buckets[1].source_identifier_hash,
        now,
    )
    raw_token = secrets.token_urlsafe(32)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        created_at=now,
        expires_at=now + timedelta(seconds=settings.auth_session_ttl_seconds),
        revoked_at=None,
    )
    db.add(auth_session)
    db.flush()
    csrf_token = create_csrf_token(auth_session, secret)
    memberships = list(
        db.scalars(
            select(WorkspaceMembership)
            .where(WorkspaceMembership.user_id == user.id)
            .order_by(WorkspaceMembership.created_at, WorkspaceMembership.workspace_id)
        ).all()
    )
    record_audit_event(
        db,
        actor_user_id=user.id,
        event_type="auth.login.succeeded",
        target_type="auth_session",
        target_id=auth_session.id,
    )
    db.commit()
    return LoginResult(user, auth_session, raw_token, csrf_token, memberships)


def authenticate_session(db: Session, raw_token: str | None) -> AuthContext | None:
    if not raw_token or len(raw_token) > 256:
        return None
    try:
        token_hash = hash_session_token(raw_token)
    except (UnicodeEncodeError, ValueError):
        return None
    auth_session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if auth_session is None or auth_session.revoked_at is not None:
        return None
    if _as_utc(auth_session.expires_at) <= utc_now():
        return None
    user = db.get(User, auth_session.user_id)
    if user is None or not user.is_active:
        return None
    return AuthContext(user=user, auth_session=auth_session)


def revoke_session(db: Session, auth_session: AuthSession, actor_user_id: UUID) -> None:
    if auth_session.revoked_at is None:
        auth_session.revoked_at = utc_now()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="auth.logout.succeeded",
            target_type="auth_session",
            target_id=auth_session.id,
        )
        db.commit()
