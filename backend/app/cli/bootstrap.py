"""Create the first local VulnMate owner and workspace.

Run from the backend directory with ``python -m app.cli.bootstrap``.
"""

import getpass
import re
import sys
import warnings
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import SessionLocal
from app.models import ChatSession, User, Workspace, WorkspaceMembership
from app.security.passwords import hash_password

_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_MIN_PASSWORD_LENGTH = 12
_DEFAULT_WORKSPACE_NAME = "VulnMate Workspace"


class BootstrapError(Exception):
    """Expected bootstrap failure with a safe, user-facing message."""


def normalize_and_validate_email(value: str) -> str:
    email = value.strip().casefold()
    if len(email) > 320 or not _EMAIL_PATTERN.fullmatch(email):
        raise BootstrapError("Enter a valid email address.")
    local_part, domain = email.rsplit("@", 1)
    if len(local_part) > 64 or any(len(label) > 63 for label in domain.split(".")):
        raise BootstrapError("Enter a valid email address.")
    return email


def _adopt_unowned_chat_sessions(session: Session, workspace_id: UUID) -> int:
    result = session.execute(
        update(ChatSession)
        .where(ChatSession.workspace_id.is_(None))
        # Explicitly retain this field: SQLAlchemy's column onupdate hook
        # would otherwise rewrite legacy timestamps during the bulk update.
        .values(workspace_id=workspace_id, updated_at=ChatSession.updated_at)
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)


def create_initial_owner(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    password: str,
    workspace_name: str = _DEFAULT_WORKSPACE_NAME,
    adopt_legacy_sessions: bool = False,
) -> tuple[UUID, int]:
    """Create the initial owner atomically, optionally adopting legacy chats.

    All database work is inside one transaction. Any exception, including an
    interruption while adoption is underway, rolls back users, workspace,
    membership, and chat ownership together.
    """
    normalized_email = normalize_and_validate_email(email)
    if len(password) < _MIN_PASSWORD_LENGTH:
        raise BootstrapError(f"Password must contain at least {_MIN_PASSWORD_LENGTH} characters.")
    clean_workspace_name = workspace_name.strip()
    if not clean_workspace_name or len(clean_workspace_name) > 120:
        raise BootstrapError("Workspace name must be between 1 and 120 characters.")

    # Hash before opening the transaction; the plaintext is never stored or logged.
    password_hash = hash_password(password)
    adopted_count = 0
    with session_factory.begin() as session:
        existing_owner = session.scalar(
            select(func.count())
            .select_from(WorkspaceMembership)
            .where(WorkspaceMembership.role == "owner")
        )
        if existing_owner:
            raise BootstrapError("An initial owner already exists; bootstrap was not performed.")

        user = User(email=normalized_email, password_hash=password_hash, is_active=True)
        workspace = Workspace(name=clean_workspace_name)
        session.add_all([user, workspace])
        session.flush()
        session.add(WorkspaceMembership(user_id=user.id, workspace_id=workspace.id, role="owner"))
        session.flush()

        if adopt_legacy_sessions:
            adopted_count = _adopt_unowned_chat_sessions(session, workspace.id)

        workspace_id = workspace.id

    return workspace_id, adopted_count


def _prompt_password(
    get_secret: Callable[[str], str] | None = None,
) -> str:
    get_secret = get_secret or getpass.getpass
    # getpass otherwise falls back to echoed input when no controlling
    # terminal is available. Fail closed so entered secrets are never echoed.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = get_secret("Password (minimum 12 characters): ")
        confirmation = get_secret("Confirm password: ")
    if password != confirmation:
        raise BootstrapError("Passwords do not match.")
    if len(password) < _MIN_PASSWORD_LENGTH:
        raise BootstrapError(f"Password must contain at least {_MIN_PASSWORD_LENGTH} characters.")
    return password


def _prompt_adoption(read_input: Callable[[str], str] | None = None) -> bool:
    read_input = read_input or input
    answer = read_input("Adopt existing unowned chat sessions? [y/N]: ").strip().casefold()
    return answer in {"y", "yes"}


def main() -> int:
    """Prompt securely and create the first local owner."""
    try:
        email = normalize_and_validate_email(input("Owner email: "))
        password = _prompt_password()
        adoption_confirmed = _prompt_adoption()
        workspace_id, adopted_count = create_initial_owner(
            SessionLocal,
            email=email,
            password=password,
            adopt_legacy_sessions=adoption_confirmed,
        )
    except (BootstrapError, KeyboardInterrupt, EOFError, getpass.GetPassWarning) as exc:
        if isinstance(exc, (KeyboardInterrupt, EOFError)):
            print("Bootstrap cancelled; no changes were committed.", file=sys.stderr)
        elif isinstance(exc, getpass.GetPassWarning):
            print("Secure password input is unavailable in this terminal.", file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
        return 1
    except Exception:
        # Do not print exception details: database/driver errors can contain
        # implementation details and prompts/passwords must never reach output.
        print("Bootstrap failed; no changes were committed.", file=sys.stderr)
        return 1

    print("Initial owner and workspace created successfully.")
    print(f"Workspace ID: {workspace_id}")
    print(f"Legacy chat sessions adopted: {adopted_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
