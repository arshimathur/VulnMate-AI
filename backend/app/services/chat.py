from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import ConversationMessage, ProviderDataPolicyError, ProviderError
from app.ai.privacy import contains_credential
from app.ai.factory import get_ai_provider
from app.ai.prompts import get_system_prompt
from app.core.config import get_settings
from app.models.chat import ChatMessage, ChatSession, utc_now


class SessionNotFoundError(Exception):
    pass


async def add_user_message(
    db: Session, session_id: UUID, content: str, *, external_data_confirmed: bool = False
) -> ChatSession:
    conversation = db.scalar(select(ChatSession).where(ChatSession.id == session_id))
    if conversation is None:
        raise SessionNotFoundError

    prior_messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at, ChatMessage.id)
    ).all()
    max_history = get_settings().ai_max_history_messages
    history = [ConversationMessage(role=message.role, content=message.content)
               for message in prior_messages[-max_history:] if max_history]
    history.append(ConversationMessage(role="user", content=content))
    try:
        provider = get_ai_provider()
        if not provider.metadata.simulated:
            if not external_data_confirmed:
                raise ProviderDataPolicyError(
                    "Confirm that this message and included conversation history contain no API keys, private credentials, or confidential client data before using an external AI provider."
                )
            if any(contains_credential(message.content) for message in history):
                raise ProviderDataPolicyError(
                    "Potential credentials were detected. Remove them before sending this conversation to an external AI provider."
                )
        answer = await provider.generate(
            system_prompt=get_system_prompt(conversation.mode), messages=history, mode=conversation.mode
        )
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError("The AI provider could not generate a response.") from exc

    metadata = provider.metadata
    if not prior_messages and conversation.title == "New conversation":
        conversation.title = content.strip().splitlines()[0][:117] + ("…" if len(content.strip().splitlines()[0]) > 120 else "")
    now = utc_now()
    conversation.updated_at = now
    db.add_all([
        ChatMessage(session_id=session_id, role="user", content=content, provider=metadata.provider, model=metadata.model, created_at=now),
        ChatMessage(session_id=session_id, role="assistant", content=answer, provider=metadata.provider, model=metadata.model, created_at=now),
    ])
    db.commit()
    db.refresh(conversation)
    conversation.messages = list(db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at, ChatMessage.id)
    ).all())
    return conversation
