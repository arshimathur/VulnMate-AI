from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.base import ProviderError
from app.ai.privacy import contains_credential
from app.ai.factory import get_ai_provider
from app.api.dependencies.auth import (
    get_current_workspace_access,
    require_authenticated_csrf,
    require_workspace_role,
)
from app.db.session import get_db
from app.models.chat import ChatSession
from app.services.authorization import WorkspaceAccess
from app.services.audit import record_audit_event
from app.schemas.chat import MessageCreate, SessionCreate, SessionResponse, SessionSummary
from app.services.chat import SessionNotFoundError, add_user_message

router = APIRouter(prefix="/chat/sessions", tags=["chat"])


@router.post(
    "", response_model=SessionSummary, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf)],
)
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> ChatSession:
    session = ChatSession(
        title=payload.title or "New conversation", mode=payload.mode,
        workspace_id=access.workspace.id,
    )
    db.add(session)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="chat.session.created",
        target_type="chat_session",
        target_id=session.id,
    )
    db.commit()
    db.refresh(session)
    return _safe_session_summary(session)


@router.get("", response_model=list[SessionSummary])
def list_sessions(
    db: Session = Depends(get_db), access: WorkspaceAccess = Depends(get_current_workspace_access)
) -> list[SessionSummary]:
    sessions = list(
        db.scalars(
            select(ChatSession)
            .where(ChatSession.workspace_id == access.workspace.id)
            .order_by(ChatSession.updated_at.desc())
        ).all()
    )
    return [_safe_session_summary(session) for session in sessions]


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> SessionResponse:
    session = db.scalar(
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.workspace_id == access.workspace.id)
        .options(selectinload(ChatSession.messages))
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    session.messages.sort(key=lambda message: (message.created_at, message.id))
    return _safe_session_response(session)


@router.delete(
    "/{session_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf)],
)
def delete_session(
    session_id: UUID,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(require_workspace_role("owner")),
) -> Response:
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.workspace_id == access.workspace.id
        )
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    record_audit_event(
        db,
        actor_user_id=access.user.id,
        workspace_id=access.workspace.id,
        event_type="chat.session.deleted",
        target_type="chat_session",
        target_id=session.id,
    )
    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{session_id}/messages", response_model=SessionResponse,
    dependencies=[Depends(require_authenticated_csrf)],
)
async def create_message(
    session_id: UUID,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    access: WorkspaceAccess = Depends(get_current_workspace_access),
) -> SessionResponse:
    try:
        session = await add_user_message(
            db,
            session_id,
            payload.content,
            workspace_id=access.workspace.id,
            actor_user_id=access.user.id,
            external_data_confirmed=payload.external_data_confirmed,
        )
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except ProviderError as exc:
        _delete_empty_session(db, session_id, access.workspace.id)
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        if exc.error_code == "provider_rate_limited_otpm":
            headers = {**(headers or {}), "X-AI-Error-Code": exc.error_code}
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message, headers=headers) from exc
    session.messages.sort(key=lambda message: (message.created_at, message.id))
    return _safe_session_response(session)


def _safe_session_response(session: ChatSession) -> SessionResponse:
    response = SessionResponse.model_validate(session)
    response.title = _safe_title(response.title)
    for message in response.messages:
        if contains_credential(message.content):
            message.content = "[Potential credential redacted]"
    return response


def _safe_session_summary(session: ChatSession) -> SessionSummary:
    response = SessionSummary.model_validate(session)
    response.title = _safe_title(response.title)
    return response


def _safe_title(title: str) -> str:
    return "[Potential credential redacted]" if contains_credential(title) else title


def _delete_empty_session(db: Session, session_id: UUID, workspace_id: UUID) -> None:
    """Remove a session only when a failed first message left it without history."""
    db.rollback()
    session = db.scalar(
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.workspace_id == workspace_id)
        .options(selectinload(ChatSession.messages))
    )
    if session is not None and not session.messages:
        db.delete(session)
        db.commit()
