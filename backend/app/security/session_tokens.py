"""Opaque session and session-bound CSRF token helpers."""

import base64
import hashlib
import hmac
import secrets
from uuid import UUID

from app.core.config import Settings
from app.models.identity import AuthSession


class AuthSecretUnavailable(Exception):
    """Raised when authentication cannot safely run without its signing key."""


def require_auth_secret(settings: Settings) -> str:
    secret = settings.auth_secret
    if secret is None or len(secret.encode("utf-8")) < 32:
        raise AuthSecretUnavailable
    return secret


def new_session_token() -> str:
    """Return a URL-safe token with 256 bits of cryptographic entropy."""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def keyed_identifier_hash(secret: str, purpose: str, value: str) -> str:
    message = f"vulnmate-auth:{purpose}:{value}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def create_csrf_token(auth_session: AuthSession, secret: str) -> str:
    nonce = secrets.token_urlsafe(18)
    payload = f"v1:{auth_session.id}:{auth_session.token_hash}:{nonce}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    return f"{auth_session.id}.{nonce}.{encoded_signature}"


def verify_csrf_token(token: str | None, auth_session: AuthSession, secret: str) -> bool:
    if not token or not auth_session.token_hash:
        return False
    try:
        session_id, nonce, supplied_signature = token.split(".", 2)
        if UUID(session_id) != auth_session.id or not nonce or not supplied_signature:
            return False
        payload = f"v1:{auth_session.id}:{auth_session.token_hash}:{nonce}".encode("ascii")
        expected = base64.urlsafe_b64encode(
            hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
        ).rstrip(b"=").decode("ascii")
        return hmac.compare_digest(expected, supplied_signature)
    except (ValueError, UnicodeEncodeError):
        return False
