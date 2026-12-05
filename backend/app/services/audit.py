"""Allowlisted audit event creation helpers."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.identity import AuditEvent


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_user_id: UUID | None = None,
    workspace_id: UUID | None = None,
    target_type: str | None = None,
    target_id: UUID | str | None = None,
) -> AuditEvent:
    """Queue a metadata-only event in the caller's current transaction."""
    event = AuditEvent(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        event_type=event_type,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
    )
    db.add(event)
    return event
