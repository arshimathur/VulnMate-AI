from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.base import ProviderError
from app.ai.factory import get_ai_provider
from app.db.session import get_db
from app.models.chat import ChatSession
from app.schemas.chat import MessageCreate, SessionCreate, SessionResponse, SessionSummary
from app.services.chat import SessionNotFoundError, add_user_message

router = APIRouter(prefix="/chat/sessions", tags=["chat"])


@router.post("", response_model=SessionSummary, status_code=status.HTTP_201_CREATED)
def create_session(payload: SessionCreate, db: Session = Depends(get_db)) -> ChatSession:
    session = ChatSession(title=payload.title or "New conversation", mode=payload.mode)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("", response_model=list[SessionSummary])
def list_sessions(db: Session = Depends(get_db)) -> list[ChatSession]:
    return list(db.scalars(select(ChatSession).order_by(ChatSession.updated_at.desc())).all())


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: UUID, db: Session = Depends(get_db)) -> ChatSession:
    session = db.scalar(
        select(ChatSession).where(ChatSession.id == session_id).options(selectinload(ChatSession.messages))
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    session.messages.sort(key=lambda message: (message.created_at, message.id))
    return session


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: UUID, db: Session = Depends(get_db)) -> Response:
    session = db.get(ChatSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{session_id}/messages", response_model=SessionResponse)
async def create_message(session_id: UUID, payload: MessageCreate, db: Session = Depends(get_db)) -> ChatSession:
    try:
        session = await add_user_message(
            db, session_id, payload.content, external_data_confirmed=payload.external_data_confirmed
        )
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except ProviderError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message, headers=headers) from exc
    session.messages.sort(key=lambda message: (message.created_at, message.id))
    return session
