from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies.auth import get_current_auth, validate_request_origin
from app.core.config import get_settings
from app.db.session import get_db
from app.models.identity import WorkspaceMembership
from app.schemas.auth import AuthResponse, AuthUserResponse, AuthWorkspaceResponse, LoginRequest, RegistrationRequest
from app.security.session_tokens import (
    AuthSecretUnavailable,
    create_csrf_token,
    require_auth_secret,
    verify_csrf_token,
)
from app.services.auth import (
    AuthConfigurationError,
    AuthContext,
    DuplicateAccount,
    InvalidCredentials,
    LoginRateLimited,
    authenticate_session,
    login as perform_login,
    register_user,
    revoke_session,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
_INVALID_LOGIN_DETAIL = "Invalid email or password."


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_ttl_seconds,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/api",
    )


def _clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/api",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite=settings.auth_cookie_samesite,
    )


def _auth_response(user, memberships, csrf_token: str) -> AuthResponse:
    workspaces = []
    for membership in memberships:
        workspace = membership.workspace
        if workspace is not None:
            workspaces.append(
                AuthWorkspaceResponse(id=workspace.id, name=workspace.name, role=membership.role)
            )
    return AuthResponse(
        user=AuthUserResponse(id=user.id, email=user.email, name=user.name),
        workspaces=workspaces,
        csrf_token=csrf_token,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegistrationRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    validate_request_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        result = register_user(
            db,
            get_settings(),
            name=payload.name,
            email=payload.email,
            password=payload.password,
        )
    except DuplicateAccount as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Sign in instead.",
        ) from exc
    except (AuthConfigurationError, AuthSecretUnavailable) as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Account registration is temporarily unavailable.") from exc

    _set_session_cookie(response, result.raw_session_token)
    return _auth_response(result.user, result.memberships, result.csrf_token)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    validate_request_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        result = perform_login(
            db,
            get_settings(),
            email=payload.email,
            password=payload.password,
            source_identifier=request.client.host if request.client else None,
        )
    except InvalidCredentials as exc:
        raise HTTPException(status_code=401, detail=_INVALID_LOGIN_DETAIL) from exc
    except LoginRateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Try again later.",
            headers={
                "Retry-After": str(max(
                    get_settings().auth_login_cooldown_seconds,
                    get_settings().auth_login_account_cooldown_seconds,
                ))
            },
        ) from exc
    except (AuthConfigurationError, AuthSecretUnavailable) as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.") from exc

    _set_session_cookie(response, result.raw_session_token)
    return _auth_response(result.user, result.memberships, result.csrf_token)


@router.get("/me", response_model=AuthResponse)
def me(
    response: Response,
    context: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AuthResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        secret = require_auth_secret(get_settings())
    except AuthSecretUnavailable as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    memberships = list(
        db.scalars(
            select(WorkspaceMembership)
            .where(WorkspaceMembership.user_id == context.user.id)
            .options(selectinload(WorkspaceMembership.workspace))
            .order_by(WorkspaceMembership.created_at, WorkspaceMembership.workspace_id)
        ).all()
    )
    return _auth_response(context.user, memberships, create_csrf_token(context.auth_session, secret))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    db: Session = Depends(get_db),
) -> Response:
    validate_request_origin(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.auth_cookie_name)
    context = authenticate_session(db, raw_token)
    if context is not None:
        try:
            secret = require_auth_secret(settings)
        except AuthSecretUnavailable as exc:
            raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
        if not verify_csrf_token(csrf_token, context.auth_session, secret):
            raise HTTPException(status_code=403, detail="CSRF validation failed.")
        revoke_session(db, context.auth_session, context.user.id)
    _clear_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
