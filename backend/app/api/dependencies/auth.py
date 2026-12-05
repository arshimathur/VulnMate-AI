from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.identity import User, Workspace
from app.security.session_tokens import (
    AuthSecretUnavailable,
    require_auth_secret,
    verify_csrf_token,
)
from app.services.auth import AuthContext, authenticate_session
from app.services.authorization import (
    NoWorkspaceMembership,
    WorkspaceAccess,
    WorkspaceNotAccessible,
    WorkspaceRoleDenied,
    WorkspaceSelectionRequired,
    require_role,
    resolve_workspace_access,
)


def validate_request_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin or origin not in get_settings().cors_origin_list:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Request origin is not allowed.")


def get_current_auth(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    settings = get_settings()
    try:
        require_auth_secret(settings)
    except AuthSecretUnavailable as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    context = authenticate_session(db, request.cookies.get(settings.auth_cookie_name))
    if context is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return context


def get_current_user(context: AuthContext = Depends(get_current_auth)) -> User:
    """Reusable dependency for routes that need the authenticated user."""
    return context.user


def require_authenticated_csrf(
    request: Request,
    context: AuthContext = Depends(get_current_auth),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> None:
    validate_request_origin(request)
    try:
        secret = require_auth_secret(get_settings())
    except AuthSecretUnavailable as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    if not verify_csrf_token(csrf_token, context.auth_session, secret):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")


def get_current_workspace_access(
    context: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
    requested_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
) -> WorkspaceAccess:
    parsed_id = None
    if requested_workspace_id is not None:
        try:
            parsed_id = UUID(requested_workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Workspace not found.") from exc
    try:
        return resolve_workspace_access(db, context.user, parsed_id)
    except NoWorkspaceMembership as exc:
        raise HTTPException(status_code=404, detail="Workspace not found.") from exc
    except WorkspaceSelectionRequired as exc:
        raise HTTPException(status_code=400, detail="Select a workspace for this request.") from exc
    except WorkspaceNotAccessible as exc:
        raise HTTPException(status_code=404, detail="Workspace not found.") from exc
    except WorkspaceRoleDenied as exc:
        raise HTTPException(status_code=403, detail="Workspace role is not authorized.") from exc


def get_current_workspace(
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> Workspace:
    """Compatibility dependency for routes needing only the resolved workspace."""
    return access.workspace


def require_workspace_role(*allowed_roles: str):
    def dependency(
        access: WorkspaceAccess = Depends(get_current_workspace_access),
    ) -> WorkspaceAccess:
        try:
            return require_role(access, *allowed_roles)
        except WorkspaceRoleDenied as exc:
            raise HTTPException(status_code=403, detail="Workspace action is not authorized.") from exc

    return dependency
